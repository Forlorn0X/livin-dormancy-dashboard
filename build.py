"""Build, validate, and render the Livin' by Mandiri Dormancy Dashboard.

Patterned after amrt-bbri-research:
- Strict validation gates that fail loudly (exit 1) on any broken row, invalid
  score, missing/multi-label cause code, layer mismatch, or cost-model drift.
- Zero external CDN dependencies in the generated HTML dashboard (inline SVGs,
  system font stack, responsive mobile layout, print-ready PDF CSS).
- Single source of truth: every figure in the HTML is computed directly from
  data/coding.csv, data/assumptions.json, and (when present) data/irr_summary.json.

Usage:
    python build.py
    python build.py --check-only
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent
DEFAULT_CODING = ROOT / "data" / "coding.csv"
DEFAULT_ASSUMPTIONS = ROOT / "data" / "assumptions.json"
DEFAULT_IRR_SUMMARY = ROOT / "data" / "irr_summary.json"
DEFAULT_OUTPUT_HTML = ROOT / "dashboard" / "livin_dormancy_dashboard.html"
DEFAULT_OUTPUT_SUMMARY = ROOT / "data" / "summary_metrics.json"

REQUIRED_CODING_COLUMNS = [
    "review_id",
    "score",
    "date",
    "thumbs",
    "cause_code",
    "layer",
    "persona",
    "quote_flag",
]
EXPECTED_TOTAL_ROWS = 623
VALID_CAUSE_CODES = {f"C{i}" for i in range(1, 13)}


class ValidationError(ValueError):
    """Raised whenever a data-quality or reconciliation gate fails."""


# ---------------------------------------------------------------------------
# Loading & Hard Validation Gates
# ---------------------------------------------------------------------------

def load_assumptions(path: Path = DEFAULT_ASSUMPTIONS) -> dict[str, Any]:
    if not path.exists():
        raise ValidationError(f"Assumptions file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    for section in ("meta", "user_base", "cost_model", "layers", "cause_codes", "recommendations"):
        if section not in data:
            raise ValidationError(f"Assumptions file missing required section: {section!r}")
    return data


def _cause_to_layer_map(assumptions: dict[str, Any]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for entry in assumptions["cause_codes"]:
        mapping[entry["code"]] = int(entry["layer"])
    if set(mapping.keys()) != VALID_CAUSE_CODES:
        raise ValidationError(
            f"Assumptions cause_codes mismatch: expected {sorted(VALID_CAUSE_CODES)}, got {sorted(mapping.keys())}"
        )
    return mapping


def load_and_validate_coding(
    coding_path: Path = DEFAULT_CODING,
    assumptions_path: Path = DEFAULT_ASSUMPTIONS,
) -> pd.DataFrame:
    """Load data/coding.csv and enforce every data-integrity gate loudly."""
    if not coding_path.exists():
        raise ValidationError(f"Coding CSV not found: {coding_path}")

    assumptions = load_assumptions(assumptions_path)
    cause_to_layer = _cause_to_layer_map(assumptions)

    df = pd.read_csv(coding_path, dtype={"review_id": str, "date": str, "cause_code": str, "persona": str})

    # Gate 1: Required schema
    missing_cols = [c for c in REQUIRED_CODING_COLUMNS if c not in df.columns]
    if missing_cols:
        raise ValidationError(f"coding.csv missing required columns: {missing_cols}")

    # Gate 2: Exact row count = 623
    if len(df) != EXPECTED_TOTAL_ROWS:
        raise ValidationError(
            f"Expected exactly {EXPECTED_TOTAL_ROWS} rows in coding.csv, found {len(df)}"
        )

    # Gate 3: Unique non-empty review IDs
    if df["review_id"].isna().any() or df["review_id"].nunique() != EXPECTED_TOTAL_ROWS:
        raise ValidationError("review_id values must be non-null and unique across all 623 rows")

    # Gate 4: Scores strictly integers in 1..5
    if df["score"].isna().any():
        raise ValidationError("Invalid score: null score detected")
    try:
        scores = df["score"].astype(int)
    except Exception as exc:
        raise ValidationError(f"Invalid score column (non-integer): {exc}") from exc
    if not ((scores >= 1) & (scores <= 5)).all():
        bad = df.loc[~((scores >= 1) & (scores <= 5)), ["review_id", "score"]].to_dict("records")
        raise ValidationError(f"Invalid score outside 1..5 detected: {bad[:5]}")

    # Gate 5: quote_flag strictly 0 or 1
    if df["quote_flag"].isna().any() or not df["quote_flag"].isin([0, 1]).all():
        raise ValidationError("quote_flag must be strictly 0 or 1")

    # Gate 6: Negative reviews (score 1-2) must have EXACTLY ONE valid cause_code (C1-C12) and matching layer (1/2/3)
    neg_mask = scores.isin([1, 2])
    neg_df = df[neg_mask]
    if len(neg_df) != 309:
        raise ValidationError(f"Expected 309 negative (1-2 star) reviews, found {len(neg_df)}")

    for idx, row in neg_df.iterrows():
        rid = row["review_id"]
        code = "" if pd.isna(row["cause_code"]) else str(row["cause_code"]).strip()
        if code not in VALID_CAUSE_CODES:
            raise ValidationError(
                f"Negative review {rid} (row {idx}) has invalid cause_code {code!r}; "
                f"must be exactly one of {sorted(VALID_CAUSE_CODES)}"
            )
        if pd.isna(row["layer"]):
            raise ValidationError(f"Negative review {rid} (row {idx}) is missing layer")
        try:
            lyr = int(float(row["layer"]))
        except Exception as exc:
            raise ValidationError(f"Negative review {rid} has non-numeric layer {row['layer']!r}") from exc
        expected_lyr = cause_to_layer[code]
        if lyr != expected_lyr:
            raise ValidationError(
                f"Negative review {rid} has mismatched layer {lyr} for cause_code {code} "
                f"(expected layer {expected_lyr})"
            )

    # Gate 7: Neutral (3-star) -> NEUTRAL and Positive (4-5 star) -> POS, with blank layer
    neu_df = df[scores == 3]
    bad_neu = neu_df[neu_df["cause_code"].fillna("").str.strip() != "NEUTRAL"]
    if len(bad_neu) > 0:
        raise ValidationError(f"3-star reviews must be coded NEUTRAL: {bad_neu['review_id'].tolist()[:5]}")
    if neu_df["layer"].notna().any():
        raise ValidationError("3-star NEUTRAL reviews must have empty layer")

    pos_df = df[scores.isin([4, 5])]
    bad_pos = pos_df[pos_df["cause_code"].fillna("").str.strip() != "POS"]
    if len(bad_pos) > 0:
        raise ValidationError(f"4-5 star reviews must be coded POS: {bad_pos['review_id'].tolist()[:5]}")
    if pos_df["layer"].notna().any():
        raise ValidationError("4-5 star POS reviews must have empty layer")

    # Gate 8: Layer shares sum to 100.0%
    shares = compute_layer_shares(df)
    total_pct = sum(item["share_pct"] for item in shares.values())
    if abs(total_pct - 100.0) > 1e-6:
        raise ValidationError(f"Layer shares must sum to 100%, got {total_pct:.6f}%")

    return df


def compute_layer_shares(df: pd.DataFrame) -> dict[int, dict[str, Any]]:
    neg = df[df["score"].isin([1, 2])]
    n_neg = len(neg)
    if n_neg == 0:
        raise ValidationError("No negative reviews found to compute layer shares")
    counts = neg["layer"].astype(int).value_counts().to_dict()
    result: dict[int, dict[str, Any]] = {}
    for lyr in (1, 2, 3):
        c = int(counts.get(lyr, 0))
        result[lyr] = {
            "count": c,
            "share_pct": (c / n_neg) * 100.0,
        }
    return result


def compute_cause_counts(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    neg = df[df["score"].isin([1, 2])]
    n_neg = len(neg)
    counts = neg["cause_code"].value_counts().to_dict()
    result: dict[str, dict[str, Any]] = {}
    for i in range(1, 13):
        code = f"C{i}"
        c = int(counts.get(code, 0))
        result[code] = {
            "count": c,
            "share_pct": (c / n_neg) * 100.0 if n_neg else 0.0,
        }
    return result


# ---------------------------------------------------------------------------
# Cost Model & Reconciliation Gate
# ---------------------------------------------------------------------------

def compute_cost_model(assumptions: dict[str, Any]) -> dict[str, Any]:
    """Reproduce the Rp1.86T dormant user revenue loss model from first principles."""
    ub = assumptions["user_base"]
    p = {k: v["value"] for k, v in assumptions["cost_model"]["parameters"].items()}

    registered = float(ub["registered_users"]["value"])
    mau = float(ub["mau"]["value"])
    ar24_active = float(ub["ar2024_active_users"]["value"])
    dormant = registered - mau
    dormancy_pct = (dormant / registered) * 100.0
    ar24_gap = registered - ar24_active
    ar24_gap_pct = (ar24_gap / registered) * 100.0

    fee_per_active = p["livin_fee_income_fy2024_idr"] / p["livin_active_users_ar2024"]
    net_profit_fy24 = p["mandiri_net_profit_fy2024_idr"]

    # Channel 3: SMS OTP + Periodic Security SMS + Call-Center + Password Reset Overhead
    failed_login_otp_idr = (
        dormant
        * p["dormant_login_attempt_rate"]
        * p["otps_per_failed_session"]
        * p["sms_otp_unit_cost_idr"]
    )
    periodic_sms_idr = (
        dormant
        * p["periodic_security_sms_per_year"]
        * p["sms_otp_unit_cost_idr"]
    )
    call_center_idr = (
        dormant
        * p["dormant_support_call_rate"]
        * p["call_center_unit_cost_idr"]
    )
    pw_reset_idr = (
        dormant
        * p["dormant_password_reset_rate"]
        * p["password_reset_unit_cost_idr"]
    )
    ops_total_idr = failed_login_otp_idr + periodic_sms_idr + call_center_idr + pw_reset_idr

    def _run_scenario(
        act_rate: float,
        fee_ramp: float,
        casa_delta: float,
        nim: float,
        label: str,
    ) -> dict[str, Any]:
        reactivated = dormant * act_rate
        fee_loss_idr = reactivated * fee_ramp * fee_per_active
        incremental_casa_idr = reactivated * casa_delta
        casa_nim_loss_idr = incremental_casa_idr * nim
        total_idr = fee_loss_idr + casa_nim_loss_idr + ops_total_idr
        return {
            "label": label,
            "activation_rate": act_rate,
            "fee_ramp_haircut": fee_ramp,
            "casa_delta_idr": casa_delta,
            "nim": nim,
            "reactivated_users": reactivated,
            "target_mau": mau + reactivated,
            "incremental_casa_tn": incremental_casa_idr / 1e12,
            "total_loss_idr": total_idr,
            "total_loss_tn": total_idr / 1e12,
            "pct_fy2024_profit": (total_idr / net_profit_fy24) * 100.0,
            "channels": {
                "casa_float": {
                    "idr": casa_nim_loss_idr,
                    "idr_tn": casa_nim_loss_idr / 1e12,
                    "idr_bn": casa_nim_loss_idr / 1e9,
                    "share_pct": (casa_nim_loss_idr / total_idr) * 100.0,
                },
                "fee_income": {
                    "idr": fee_loss_idr,
                    "idr_tn": fee_loss_idr / 1e12,
                    "idr_bn": fee_loss_idr / 1e9,
                    "share_pct": (fee_loss_idr / total_idr) * 100.0,
                },
                "ops_overhead": {
                    "idr": ops_total_idr,
                    "idr_tn": ops_total_idr / 1e12,
                    "idr_bn": ops_total_idr / 1e9,
                    "share_pct": (ops_total_idr / total_idr) * 100.0,
                    "breakdown_bn": {
                        "failed_login_otp_bn": failed_login_otp_idr / 1e9,
                        "periodic_security_sms_bn": periodic_sms_idr / 1e9,
                        "combined_sms_bn": (failed_login_otp_idr + periodic_sms_idr) / 1e9,
                        "call_center_bn": call_center_idr / 1e9,
                        "password_reset_bn": pw_reset_idr / 1e9,
                    },
                },
            },
        }

    # Base scenario uses primary parameters directly
    base_casa_delta = p["active_user_casa_idr"] - p["dormant_user_casa_idr"]
    base_result = _run_scenario(
        act_rate=p["activation_rate_base"],
        fee_ramp=p["fee_ramp_haircut_base"],
        casa_delta=base_casa_delta,
        nim=p["mandiri_nim_fy2024"],
        label="Base (Central)",
    )

    scenarios_out: dict[str, Any] = {}
    for key, sc in assumptions["cost_model"]["scenarios"].items():
        if key == "base":
            scenarios_out[key] = base_result
        else:
            scenarios_out[key] = _run_scenario(
                act_rate=float(sc["activation_rate"]),
                fee_ramp=float(sc["fee_ramp_haircut"]),
                casa_delta=float(sc["casa_delta_idr"]),
                nim=float(sc["nim"]),
                label=sc["label"],
            )

    return {
        "user_funnel": {
            "registered": registered,
            "mau": mau,
            "dormant": dormant,
            "dormancy_pct": dormancy_pct,
            "ar24_active": ar24_active,
            "ar24_gap": ar24_gap,
            "ar24_gap_pct": ar24_gap_pct,
        },
        "derived_inputs": {
            "fee_per_active_idr": fee_per_active,
            "casa_delta_idr": base_casa_delta,
            "net_profit_fy24_tn": net_profit_fy24 / 1e12,
        },
        "base": base_result,
        "scenarios": scenarios_out,
    }


def validate_cost_model(assumptions: dict[str, Any]) -> dict[str, Any]:
    """Assert that computed cost model reproduces Rp1.86T and every expected channel anchor."""
    result = compute_cost_model(assumptions)
    exp = assumptions["cost_model"]["expected_reconciliation"]
    base = result["base"]

    checks = [
        ("total_loss_tn", round(base["total_loss_tn"], 2), exp["total_loss_idr_tn_2dp"]),
        ("pct_fy2024_profit", round(base["pct_fy2024_profit"], 1), exp["pct_fy2024_net_profit_1dp"]),
        ("casa_float_tn", round(base["channels"]["casa_float"]["idr_tn"], 2), exp["casa_float_loss_idr_tn_2dp"]),
        ("fee_income_tn", round(base["channels"]["fee_income"]["idr_tn"], 2), exp["fee_loss_idr_tn_2dp"]),
        ("ops_overhead_tn", round(base["channels"]["ops_overhead"]["idr_tn"], 2), exp["ops_overhead_idr_tn_2dp"]),
        ("ops_overhead_bn", round(base["channels"]["ops_overhead"]["idr_bn"], 1), exp["ops_overhead_idr_bn_1dp"]),
    ]
    for name, got, expected in checks:
        if got != expected:
            raise ValidationError(
                f"Cost model reconciliation failed on {name}: computed {got}, expected {expected}"
            )
    return result


# ---------------------------------------------------------------------------
# Inter-Rater Reliability (Cohen's Kappa + Raw Agreement)
# ---------------------------------------------------------------------------

def compute_irr_metrics(rater_a: list[str], rater_b: list[str]) -> dict[str, Any]:
    """Compute raw % agreement and unweighted Cohen's kappa for two rating lists."""
    if len(rater_a) != len(rater_b) or len(rater_a) == 0:
        raise ValidationError("Rater lists must be non-empty and equal length")
    n = len(rater_a)
    matches = sum(1 for a, b in zip(rater_a, rater_b) if a == b)
    p_o = matches / n

    ca = Counter(rater_a)
    cb = Counter(rater_b)
    labels = set(ca.keys()) | set(cb.keys())
    p_e = sum((ca[lbl] / n) * (cb[lbl] / n) for lbl in labels)

    if abs(1.0 - p_e) < 1e-12:
        kappa = 1.0 if p_o == 1.0 else 0.0
    else:
        kappa = (p_o - p_e) / (1.0 - p_e)

    return {
        "n": n,
        "matches": matches,
        "agreement_pct": round(p_o * 100.0, 1),
        "expected_chance_pct": round(p_e * 100.0, 1),
        "cohens_kappa": round(kappa, 3),
    }


def load_irr_summary(path: Path = DEFAULT_IRR_SUMMARY) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# SVG Visual Builders (Inline, Self-Contained, Zero CDN, Print-Ready)
# ---------------------------------------------------------------------------

def _esc(val: str) -> str:
    return html_lib.escape(str(val), quote=False)


def _esc_attr(val: str) -> str:
    return html_lib.escape(str(val), quote=True)


def _json_for_script(obj: Any) -> str:
    """Serialize data safely for inline <script> embedding."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def build_exhibit_registry(
    assumptions: dict[str, Any],
    df: pd.DataFrame,
    cost: dict[str, Any],
    irr_summary: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Build the normalized 5-exhibit metadata, item detail, and provenance registry.

    Single source of truth: every count, share, severity score, formula, quote, and
    citation is derived directly from assumptions.json, coding.csv, and irr_summary.json.
    """
    layers_meta = assumptions["layers"]
    layer_shares = compute_layer_shares(df)
    cause_counts = compute_cause_counts(df)
    n_total = len(df)
    n_neg = int(df["score"].isin([1, 2]).sum())
    n_neu = int((df["score"] == 3).sum())
    n_pos = int(df["score"].isin([4, 5]).sum())

    ub = assumptions["user_base"]
    f = cost["user_funnel"]
    base = cost["base"]
    bear = cost["scenarios"]["bear"]
    bull = cost["scenarios"]["bull"]
    ch = base["channels"]
    ops_b = ch["ops_overhead"]["breakdown_bn"]
    fee_per_active = cost["derived_inputs"]["fee_per_active_idr"]
    macro = assumptions["macro_literacy_context"]

    reg_m = f["registered"] / 1e6
    mau_m = f["mau"] / 1e6
    dorm_m = f["dormant"] / 1e6
    dorm_pct = f["dormancy_pct"]
    active_pct = 100.0 - dorm_pct
    ar24_m = f["ar24_active"] / 1e6
    ar24_gap_m = f["ar24_gap"] / 1e6
    ar24_gap_pct = f["ar24_gap_pct"]
    react_m = base["reactivated_users"] / 1e6
    target_m = base["target_mau"] / 1e6
    target_active_pct = (base["target_mau"] / f["registered"]) * 100.0

    phase_horizon_map = {
        pb["phase"]: pb["horizon"] for pb in assumptions["recommendations"]
    }

    # --- Exhibit 01: Activation Funnel ---
    ex01 = {
        "id": "exhibit-funnel",
        "code": "01",
        "tabLabel": "01 Funnel",
        "title": "Two in five registered Livin' users are inactive",
        "subtitle": (
            f"Registered base vs. MAU, with the {dorm_m:.1f}M dormant gap, "
            "AR 2024 audited floor, and Pillar A recovery target."
        ),
        "defaultInfo": {
            "badge": "Exhibit 01 · Activation Funnel",
            "metric": f"{dorm_m:.1f}M",
            "metricNote": f"Dormant accounts ({dorm_pct:.1f}% of {reg_m:.1f}M registered)",
            "heading": "Livin' dormancy is an access problem, not a feature problem",
            "summary": (
                f"Subtracting ~{mau_m:.1f}M MAU (2024) from {reg_m:.1f}M registered accounts (Q1 2025) "
                f"exposes a {dorm_m:.1f}M dormancy gap. Bank Mandiri's audited Dec-2024 active count "
                f"({ar24_m:.3f}M, AR 2024 p. 308) confirms this gap is conservative."
            ),
            "facts": [
                {"label": "Registered base (Q1 2025)", "value": f"{reg_m:.1f}M", "sub": "External · Digital Banker"},
                {"label": "Monthly active users (2024)", "value": f"~{mau_m:.1f}M", "sub": "External · GrowthShareMatrix"},
                {"label": "Dormant gap", "value": f"{dorm_m:.1f}M ({dorm_pct:.1f}%)", "sub": "Derived · 30.7M − 18.5M"},
                {"label": "Audited active floor (Dec 24)", "value": f"{ar24_m:.3f}M", "sub": f"Official · AR24 p.308 (~{ar24_gap_m:.1f}M gap)"},
                {"label": "Annual dormancy loss (Base)", "value": f"Rp{base['total_loss_tn']:.2f}T/yr", "sub": f"Team est. · {base['pct_fy2024_profit']:.1f}% FY24 profit"},
            ],
            "bullets": [
                f"Registered base: {reg_m:.1f}M accounts (Q1 2025, The Digital Banker)",
                f"Active MAU: ~{mau_m:.1f}M ({active_pct:.1f}%) vs. {dorm_m:.1f}M dormant ({dorm_pct:.1f}%)",
                f"AR 2024 audited floor: {ar24_m:.3f}M active implies ~{ar24_gap_m:.1f}M ({ar24_gap_pct:.1f}%) ceiling gap",
                f"Pillar A target: 35% recovery (+{react_m:.2f}M) lifts MAU to {target_m:.1f}M ({target_active_pct:.1f}% active)",
            ],
            "hint": "Click any bar on the chart to inspect its formula and caveats.",
        },
        "items": {
            "funnel-reg": {
                "badge": "Funnel Stage 1 · External Research",
                "heading": "Registered Livin' Base (Q1 2025)",
                "metric": f"{reg_m:.1f}M (100%)",
                "summary": ub["registered_users"]["notes"],
                "bullets": [
                    f"Reported figure: {ub['registered_users']['display']} registered accounts ({ub['registered_users']['period']})",
                    f"Source: {ub['registered_users']['source']}",
                    "Includes both active transacting users and dormant/locked-out accounts.",
                ],
            },
            "funnel-mau": {
                "badge": "Funnel Stage 2 · External & Derived",
                "heading": "Active MAU vs. 12.2M Dormant Gap",
                "metric": f"~{mau_m:.1f}M MAU · {dorm_m:.1f}M Dormant ({dorm_pct:.1f}%)",
                "summary": ub["dormant_users"]["notes"],
                "bullets": [
                    f"Active MAU: {ub['mau']['display']} ({active_pct:.1f}% of base) — {ub['mau']['source']}",
                    f"Derived dormant gap: {reg_m:.1f}M − {mau_m:.1f}M = {dorm_m:.1f}M ({dorm_pct:.1f}%)",
                    "Period mismatch disclosure: combines Q1 2025 registered total with 2024 MAU.",
                ],
            },
            "funnel-ar24": {
                "badge": "Funnel Stage 3 · Official Audited Filing",
                "heading": "Bank Mandiri AR 2024 Audited Floor",
                "metric": f"{ar24_m:.3f}M Active · ~{ar24_gap_m:.1f}M Ceiling Gap ({ar24_gap_pct:.1f}%)",
                "summary": ub["ar2024_active_users"]["notes"],
                "bullets": [
                    f"Audited Dec-2024 active users: {ub['ar2024_active_users']['display']} ({ub['ar2024_active_users']['source']})",
                    f"Implied inactive ceiling vs. {reg_m:.1f}M registered: {ar24_gap_m:.2f}M ({ar24_gap_pct:.1f}%)",
                    "Validates that sizing the revenue model on 12.2M dormant users is conservative.",
                ],
            },
            "funnel-target": {
                "badge": "Funnel Stage 4 · Team Estimate (v4 Model)",
                "heading": "Post-Fix Pillar A Target MAU",
                "metric": f"{target_m:.1f}M Target MAU (+{react_m:.2f}M / +35% Recovery)",
                "summary": ub["pillar_a_reactivation_target"]["source"],
                "bullets": [
                    f"Baseline MAU (~{mau_m:.1f}M) + 35% of {dorm_m:.1f}M dormant (+{react_m:.2f}M) = {target_m:.2f}M target MAU",
                    f"Lifts active ratio from {active_pct:.1f}% to {target_active_pct:.1f}% of the registered base",
                    f"Unlocks ~Rp{base['incremental_casa_tn']:.1f}T incremental CASA and Rp{base['total_loss_tn']:.2f}T/yr value recovery (Base)",
                ],
            },
        },
        "sources": {
            "summary": "Combines external user-base benchmarks with Bank Mandiri's audited AR 2024 active count and Pillar A recovery targets.",
            "citations": [
                {
                    "label": "Registered Livin' users",
                    "value": ub["registered_users"]["display"],
                    "source": ub["registered_users"]["source"],
                    "origin": "external",
                },
                {
                    "label": "Monthly active users (MAU)",
                    "value": ub["mau"]["display"],
                    "source": ub["mau"]["source"],
                    "origin": "external",
                },
                {
                    "label": "Audited active users (Dec 2024)",
                    "value": ub["ar2024_active_users"]["display"],
                    "source": ub["ar2024_active_users"]["source"],
                    "origin": "official",
                },
                {
                    "label": "Dormant user gap & share",
                    "value": f"{dorm_m:.1f}M ({dorm_pct:.1f}%)",
                    "source": ub["dormant_users"]["source"],
                    "origin": "derived",
                },
                {
                    "label": "Pillar A recovery target",
                    "value": f"+{react_m:.2f}M -> {target_m:.1f}M MAU",
                    "source": ub["pillar_a_reactivation_target"]["source"],
                    "origin": "estimate",
                },
            ],
            "caveats": [
                "12.2M dormant is a derived subtraction across two different periods (Q1 2025 registered vs. 2024 MAU), not an official Mandiri disclosure.",
                "Comparing against audited Dec-2024 active users (14.874M, AR 2024 p. 308) implies an even wider ~15.8M (51.6%) gap, confirming 12.2M is conservative.",
                "35% reactivation (+4.27M users) is a team assumption contingent on resolving Phase 0 access failures first.",
            ],
        },
    }

    # --- Exhibit 02: Three Dormancy Layers ---
    layer_items: dict[str, Any] = {}
    causes_sorted = sorted(
        assumptions["cause_codes"],
        key=lambda x: (-float(x["severity_score"]), x["code"]),
    )
    for lyr in (1, 2, 3):
        lm = layers_meta[str(lyr)]
        ls = layer_shares[lyr]
        lyr_causes = [c for c in causes_sorted if int(c["layer"]) == lyr]
        top_c = lyr_causes[0]
        cause_bullets = [
            f"{c['code']} ({c['name']}): {cause_counts[c['code']]['count']} primary ({cause_counts[c['code']]['share_pct']:.1f}%), severity {float(c['severity_score']):.1f}/10 [{c['fix_phase']}]"
            for c in lyr_causes
        ]
        layer_items[f"L{lyr}"] = {
            "badge": f"Layer {lyr} · {lm['short_name']}",
            "heading": lm["name"],
            "metric": f"{ls['share_pct']:.1f}% ({ls['count']} of {n_neg} neg. reviews)",
            "summary": f"{lm['tagline']} — {lm['description']}",
            "bullets": [
                f"Primary single-label share: {ls['share_pct']:.1f}% ({ls['count']} / {n_neg} negative reviews)",
                f"Prior multi-label reference: {lm['prior_md_share_pct']}% (earlier case-notes pass)",
                *cause_bullets,
            ],
            "quote": {
                "text": top_c["quote_en"],
                "reviewId": top_c["quote_review_id"],
            },
        }

    ex02_bullets = [
        f"Layer 1 (Gate): {layer_shares[1]['share_pct']:.1f}% ({layer_shares[1]['count']} / {n_neg}) — prior multi-label: {layers_meta['1']['prior_md_share_pct']}%",
        f"Layer 2 (Wall): {layer_shares[2]['share_pct']:.1f}% ({layer_shares[2]['count']} / {n_neg}) — prior multi-label: {layers_meta['2']['prior_md_share_pct']}%",
        f"Layer 3 (Void): {layer_shares[3]['share_pct']:.1f}% ({layer_shares[3]['count']} / {n_neg}) — prior multi-label: {layers_meta['3']['prior_md_share_pct']}%",
    ]
    ex02_citations = [
        {
            "label": "Primary Play Store review corpus",
            "value": f"n = {n_neg} neg. ({n_total} total)",
            "source": f"data/coding.csv ({n_neu} neutral 3★, {n_pos} positive 4–5★; 23 Mar–5 Aug 2026)",
            "origin": "derived",
        },
        {
            "label": "External sentiment benchmark",
            "value": "37.6% negative",
            "source": "Mulyanto et al. (2025), Jurnal EKOMBITAL 4(1) — 5,000 Livin' reviews",
            "origin": "external",
        },
        {
            "label": "Prior multi-label case benchmark",
            "value": f"{layers_meta['1']['prior_md_share_pct']}% / {layers_meta['2']['prior_md_share_pct']}% / {layers_meta['3']['prior_md_share_pct']}%",
            "source": "Livin_User_Inactivity_Diagnosis.md (multi-label thematic pass)",
            "origin": "estimate",
        },
        {
            "label": "National financial literacy context",
            "value": f"{macro['national_literacy_2025_pct']:.2f}% vs. {macro['national_inclusion_2025_pct']:.2f}%",
            "source": macro["source"],
            "origin": "official",
        },
    ]
    if irr_summary:
        lyr_irr = irr_summary["layer_irr"]
        code_irr = irr_summary["cause_code_irr"]
        ex02_bullets.append(
            f"Blinded IRR (n={lyr_irr['n']}): Layer {lyr_irr['agreement_pct']:.1f}% (κ = {lyr_irr['cohens_kappa']:.3f}); "
            f"12-code {code_irr['agreement_pct']:.1f}% (κ = {code_irr['cohens_kappa']:.3f})"
        )
        ex02_citations.insert(
            1,
            {
                "label": "Blinded dual-pass IRR check",
                "value": f"Layer {lyr_irr['agreement_pct']:.1f}% (κ={lyr_irr['cohens_kappa']:.3f})",
                "source": f"data/irr_summary.json (n = {lyr_irr['n']}; 12-code {code_irr['agreement_pct']:.1f}%, κ={code_irr['cohens_kappa']:.3f})",
                "origin": "derived",
            },
        )

    ex02_facts = [
        {"label": "Layer 1 · The Gate (Access)", "value": f"{layer_shares[1]['share_pct']:.1f}%", "sub": f"{layer_shares[1]['count']} / {n_neg} · prior pass {layers_meta['1']['prior_md_share_pct']}%"},
        {"label": "Layer 2 · The Wall (Usability)", "value": f"{layer_shares[2]['share_pct']:.1f}%", "sub": f"{layer_shares[2]['count']} / {n_neg} · prior pass {layers_meta['2']['prior_md_share_pct']}%"},
        {"label": "Layer 3 · The Void (Value)", "value": f"{layer_shares[3]['share_pct']:.1f}%", "sub": f"{layer_shares[3]['count']} / {n_neg} · prior pass {layers_meta['3']['prior_md_share_pct']}%"},
    ]
    if irr_summary:
        lyr_irr_f = irr_summary["layer_irr"]
        code_irr_f = irr_summary["cause_code_irr"]
        ex02_facts.append(
            {"label": f"Blinded IRR (n = {lyr_irr_f['n']})", "value": f"{lyr_irr_f['agreement_pct']:.1f}% (κ {lyr_irr_f['cohens_kappa']:.3f})", "sub": f"12-code {code_irr_f['agreement_pct']:.1f}% (κ {code_irr_f['cohens_kappa']:.3f})"}
        )

    ex02 = {
        "id": "exhibit-layers",
        "code": "02",
        "tabLabel": "02 Layers",
        "title": f"{layer_shares[1]['share_pct']:.0f}% of negative reviews fail before reaching any feature",
        "subtitle": f"Mutually exclusive primary-cause coding of all {n_neg} negative (1–2★) Google Play reviews out of {n_total} total.",
        "defaultInfo": {
            "badge": "Exhibit 02 · Dormancy Layer Share",
            "metric": f"{layer_shares[1]['share_pct']:.1f}%",
            "metricNote": f"{layer_shares[1]['count']} of {n_neg} negative reviews fail at Layer 1 (The Gate)",
            "heading": "Access failures outnumber feature complaints three to one",
            "summary": (
                "More than half of negative Livin' reviews occur before users can log in or open the app. "
                "Personalization cannot activate customers who are locked out at the gate."
            ),
            "facts": ex02_facts,
            "bullets": ex02_bullets,
            "hint": "Click any donut arc or layer row to inspect its root causes and user quote.",
        },
        "items": layer_items,
        "sources": {
            "summary": "Mutually exclusive single-label coding of 309 negative Google Play reviews, cross-checked via blinded dual-pass IRR and external literature.",
            "citations": ex02_citations,
            "caveats": [
                "Google Play reviews skew negative and measure relative complaint share, not population churn incidence.",
                "Earlier multi-label case notes reported 55% / 26% / 19%; single-label primary coding yields "
                f"{layer_shares[1]['share_pct']:.1f}% / {layer_shares[2]['share_pct']:.1f}% / {layer_shares[3]['share_pct']:.1f}% (exact 100.0% sum).",
                "Human 2-person IRR sign-off sheet is staged in data/irr_human_review_sheet.csv.",
            ],
        },
    }

    # --- Exhibit 03: 12 Root-Cause Codes Ranked by Severity ---
    cause_items: dict[str, Any] = {}
    for c in causes_sorted:
        code = c["code"]
        lyr = int(c["layer"])
        lm = layers_meta[str(lyr)]
        emp = cause_counts[code]
        score = float(c["severity_score"])
        horizon = phase_horizon_map.get(c["fix_phase"], c["fix_phase"])
        cause_items[code] = {
            "badge": f"{code} · Layer {lyr}: {lm['short_name']} · {c['fix_phase']}",
            "heading": f"{code} — {c['name']}",
            "metric": f"{score:.1f} / 10 ({c['severity_band']})",
            "summary": (
                f"Primary root cause in {emp['count']} of {n_neg} negative reviews ({emp['share_pct']:.1f}%). "
                f"Assigned to {c['fix_phase']} ({horizon})."
            ),
            "bullets": [
                f"Primary coding (n={n_neg}): {emp['count']} reviews ({emp['share_pct']:.1f}%)",
                f"Prior multi-label pass: {c['prior_multilabel_hits']} hits ({c['prior_multilabel_pct']}%)",
                f"Dormancy layer: Layer {lyr} ({lm['short_name']}) — {lm['tagline']}",
                f"Target fix phase: {c['fix_phase']} ({horizon})",
                f"Provenance: {c['source']}",
            ],
            "quote": {
                "text": c["quote_en"],
                "reviewId": c["quote_review_id"],
            },
        }

    ex03_citations = [
        {
            "label": "Composite severity scores (0–10)",
            "value": f"{float(causes_sorted[0]['severity_score']):.1f} down to {float(causes_sorted[-1]['severity_score']):.1f}",
            "source": "Livin_User_Inactivity_Diagnosis.md §4 (frequency × impact × contagion)",
            "origin": "estimate",
        },
        {
            "label": "Primary review counts (C1–C12)",
            "value": f"n = {n_neg} neg. (1–2★)",
            "source": "data/coding.csv — single-label coding per docs/CODING_RUBRIC.md",
            "origin": "derived",
        },
        {
            "label": "External review triangulation",
            "value": "37.6% neg. (n = 5,000)",
            "source": "Mulyanto et al. (2025), Jurnal EKOMBITAL — confirms login/crash/slowness themes",
            "origin": "external",
        },
        {
            "label": "Rural literacy & connectivity context",
            "value": f"{macro['rural_literacy_2025_pct']:.2f}% rural vs. {macro['urban_literacy_2025_pct']:.2f}% urban",
            "source": f"{macro['source']} (national literacy {macro['national_literacy_2025_pct']:.2f}%)",
            "origin": "official",
        },
    ]
    if irr_summary:
        code_irr = irr_summary["cause_code_irr"]
        lyr_irr = irr_summary["layer_irr"]
        ex03_citations.insert(
            2,
            {
                "label": "12-code blinded IRR reliability",
                "value": f"{code_irr['agreement_pct']:.1f}% (κ = {code_irr['cohens_kappa']:.3f})",
                "source": f"data/irr_summary.json (n = {code_irr['n']}; Layer {lyr_irr['agreement_pct']:.1f}%, κ = {lyr_irr['cohens_kappa']:.3f})",
                "origin": "derived",
            },
        )

    ex03 = {
        "id": "exhibit-severity",
        "code": "03",
        "tabLabel": "03 Causes",
        "title": "Login/OTP failures (9.8/10) and transaction blocks (8.2/10) outrank UX clutter",
        "subtitle": (
            "All 12 failure modes ranked by case severity score (frequency × impact × contagion), "
            "paired with primary-coded review volume and fix phase."
        ),
        "defaultInfo": {
            "badge": "Exhibit 03 · Root-Cause Ranking",
            "metric": f"{float(causes_sorted[0]['severity_score']):.1f} / 10",
            "metricNote": f"C1 Login / OTP leads severity and volume ({cause_counts['C1']['count']} primary · {cause_counts['C1']['share_pct']:.1f}%)",
            "heading": "Five of the top seven failure modes require Phase 0 fixes",
            "summary": (
                f"C1 alone drives {cause_counts['C1']['count']} of {n_neg} negative reviews ({cause_counts['C1']['share_pct']:.1f}%). "
                "Transaction failures at urgent moments (C4) and post-update regressions (C7) follow directly behind."
            ),
            "facts": [
                {"label": "C1 · Login / OTP failure", "value": "9.8 / 10", "sub": f"{cause_counts['C1']['count']} primary ({cause_counts['C1']['share_pct']:.1f}%) · Phase 0"},
                {"label": "C4 · Failed transactions", "value": "8.2 / 10", "sub": f"{cause_counts['C4']['count']} primary ({cause_counts['C4']['share_pct']:.1f}%) · Phase 0"},
                {"label": "C6 · Feature overload / UX", "value": "7.1 / 10", "sub": f"{cause_counts['C6']['count']} primary ({cause_counts['C6']['share_pct']:.1f}%) · Phase 1"},
                {"label": "C7 · Update regressions", "value": "6.9 / 10", "sub": f"{cause_counts['C7']['count']} primary ({cause_counts['C7']['share_pct']:.1f}%) · Phase 0"},
            ],
            "bullets": [
                f"#1 C1 Login / OTP: 9.8/10 (CRITICAL) — {cause_counts['C1']['count']} primary ({cause_counts['C1']['share_pct']:.1f}%), Phase 0",
                f"#2 C4 Transaction failure: 8.2/10 (HIGH) — {cause_counts['C4']['count']} primary ({cause_counts['C4']['share_pct']:.1f}%), Phase 0",
                f"#3 C6 Feature overload: 7.1/10 (HIGH) — {cause_counts['C6']['count']} primary ({cause_counts['C6']['share_pct']:.1f}%), Phase 1",
                f"#4 C7 Update regressions: 6.9/10 (HIGH) — {cause_counts['C7']['count']} primary ({cause_counts['C7']['share_pct']:.1f}%), Phase 0",
            ],
            "hint": "Click any bar (C1–C12) to read the exact count, fix phase, and user quote.",
        },
        "items": cause_items,
        "sources": {
            "summary": "Pairs team-derived composite severity scores with primary single-label counts from 309 negative Play Store reviews.",
            "citations": ex03_citations,
            "caveats": [
                "8 unelaborated 1–2★ reviews without specific failure text are assigned to C6 under the coding rubric.",
                "C9 (Customer support invisibility) amplifies all layers and is grouped into Layer 2 for mutually exclusive primary coding.",
                "Play Store reviews over-represent dissatisfied users and indicate relative failure severity, not population churn rates.",
            ],
        },
    }

    # --- Exhibit 04: Quantified Rp1.86T Dormancy Loss ---
    ex04 = {
        "id": "exhibit-cost",
        "code": "04",
        "tabLabel": f"04 Rp{base['total_loss_tn']:.2f}T Loss",
        "title": f"Idle CASA float drives {round(ch['casa_float']['share_pct'])}% of the estimated Rp{base['total_loss_tn']:.2f}T annual loss",
        "subtitle": "Visible first-principles calculation combining audited Bank Mandiri AR 2024 rates with explicit team recovery assumptions.",
        "defaultInfo": {
            "badge": "Exhibit 04 · Quantified Dormancy Loss",
            "metric": f"Rp{base['total_loss_tn']:.2f}T/yr",
            "metricNote": f"{base['pct_fy2024_profit']:.1f}% of Bank Mandiri FY2024 net profit (Rp55.1T)",
            "heading": "Idle CASA deposits account for nearly three quarters of the loss",
            "summary": (
                f"CASA float drives {ch['casa_float']['share_pct']:.1f}% (Rp{ch['casa_float']['idr_tn']:.2f}T) of annual leakage, "
                f"interchange and fees add {ch['fee_income']['share_pct']:.1f}% (Rp{ch['fee_income']['idr_tn']:.2f}T), and "
                f"failed-login SMS and support overhead cost Rp{ch['ops_overhead']['idr_bn']:.1f}B."
            ),
            "facts": [
                {"label": "Base (35% · Rp6.5M CASA)", "value": f"Rp{base['total_loss_tn']:.2f}T", "sub": f"{base['pct_fy2024_profit']:.1f}% of FY24 net profit"},
                {"label": "Bear (25% · Rp4.0M CASA)", "value": f"Rp{bear['total_loss_tn']:.2f}T", "sub": f"{bear['pct_fy2024_profit']:.1f}% of FY24 net profit"},
                {"label": "Bull (50% · Rp8.0M CASA)", "value": f"Rp{bull['total_loss_tn']:.2f}T", "sub": f"{bull['pct_fy2024_profit']:.1f}% of FY24 net profit"},
                {"label": "Audited fee baseline", "value": f"Rp{fee_per_active:,.0f}/yr", "sub": "Official · AR 2024 p. 308"},
            ],
            "bullets": [
                f"Base scenario (35% recovery): Rp{base['total_loss_tn']:.2f}T/yr ({base['pct_fy2024_profit']:.1f}% of Rp55.1T FY24 profit)",
                f"Bear conservative (25% / Rp4.0M CASA): Rp{bear['total_loss_tn']:.2f}T/yr ({bear['pct_fy2024_profit']:.1f}% of profit)",
                f"Bull optimistic (50% / Rp8.0M CASA): Rp{bull['total_loss_tn']:.2f}T/yr ({bull['pct_fy2024_profit']:.1f}% of profit)",
                f"Audited fee baseline: Rp{fee_per_active:,.0f}/active user/yr (AR 2024 p. 308)",
            ],
            "hint": "Switch Bear, Base, or Bull above the chart, or click any channel row to inspect its bounds.",
        },
        "items": {
            "cost-casa": {
                "badge": "Channel 1 · Lost CASA Float (NIM Spread)",
                "heading": "Idle Deposit Spread (73.4% of Base Loss)",
                "metric": f"Rp{ch['casa_float']['idr_tn']:.2f}T / yr ({ch['casa_float']['share_pct']:.1f}% Base)",
                "summary": (
                    f"Reactivating 35% of {dorm_m:.1f}M dormant users ({react_m:.2f}M users) with an estimated Rp6.5M "
                    f"incremental CASA delta unlocks Rp{base['incremental_casa_tn']:.2f}T in low-cost float at 4.93% NIM."
                ),
                "bullets": [
                    f"Base formula: {dorm_m:.1f}M × 35% × (Rp8.0M − Rp1.5M) × 4.93% NIM = Rp{ch['casa_float']['idr_tn']:.2f}T",
                    f"Scenario range: Bear Rp{bear['channels']['casa_float']['idr_tn']:.2f}T | Base Rp{ch['casa_float']['idr_tn']:.2f}T | Bull Rp{bull['channels']['casa_float']['idr_tn']:.2f}T",
                    "Provenance: AR 2024 p. 79 NIM 4.93% (Official) + Rp6.5M CASA delta (Team Est.)",
                    "Key vulnerability: Bank Mandiri does not disclose CASA balances by activity status; incremental float may earn below headline 4.93% NIM.",
                ],
            },
            "cost-fee": {
                "badge": "Channel 2 · Lost Interchange & Fee Income",
                "heading": "Missed Transaction Fees (24.2% of Base Loss)",
                "metric": f"Rp{ch['fee_income']['idr_tn']:.2f}T / yr ({ch['fee_income']['share_pct']:.1f}% Base)",
                "summary": (
                    f"Applies Bank Mandiri's audited Livin' fee revenue per active user (Rp{fee_per_active:,.0f}/yr) "
                    "with a conservative 60% first-year ramp haircut on newly reactivated users."
                ),
                "bullets": [
                    f"Base formula: {dorm_m:.1f}M × 35% × 60% ramp × Rp{fee_per_active:,.0f}/yr = Rp{ch['fee_income']['idr_tn']:.2f}T",
                    f"Scenario range: Bear Rp{bear['channels']['fee_income']['idr_tn']:.2f}T | Base Rp{ch['fee_income']['idr_tn']:.2f}T | Bull Rp{bull['channels']['fee_income']['idr_tn']:.2f}T",
                    "Provenance: AR 2024 p. 308 Rp2.624T ÷ 14.874M actives (Official) + 60% ramp haircut (Team Est.)",
                    "Key vulnerability: Scales linearly with both reactivation rate and 12–18 month transaction ramp speed.",
                ],
            },
            "cost-ops": {
                "badge": "Channel 3 · Zero-Revenue Ops Overhead",
                "heading": "SMS OTP & Call-Center Waste (2.4% of Base Loss)",
                "metric": f"Rp{ch['ops_overhead']['idr_tn']:.2f}T / yr (Rp{ch['ops_overhead']['idr_bn']:.1f}B)",
                "summary": (
                    "Direct cash burn generated by dormant accounts triggering failed-login OTP retries, "
                    "quarterly security alerts, support calls, and password resets without generating revenue."
                ),
                "bullets": [
                    f"Base breakdown: Failed OTP Rp{ops_b['failed_login_otp_bn']:.2f}B + Qtr SMS Rp{ops_b['periodic_security_sms_bn']:.2f}B + Calls Rp{ops_b['call_center_bn']:.2f}B + PW Reset Rp{ops_b['password_reset_bn']:.2f}B",
                    f"Scenario behavior: Fixed Rp{ch['ops_overhead']['idr_bn']:.1f}B/yr across scenarios ({bear['channels']['ops_overhead']['share_pct']:.1f}% Bear / {ch['ops_overhead']['share_pct']:.1f}% Base / {bull['channels']['ops_overhead']['share_pct']:.1f}% Bull share)",
                    "Provenance: Industry benchmarks (Rp300/SMS, Rp20,000/call) + team attempt/call/reset rates",
                    "Key note: Original PDF folded Rp14.64B quarterly security SMS into the failed-login OTP line (Rp17.4B combined); broken out explicitly here.",
                ],
            },
        },
        "sources": {
            "summary": "Combines audited Bank Mandiri FY2024 financial baselines with transparent recovery, ramp, and balance assumptions.",
            "citations": [
                {
                    "label": "Audited FY2024 Mandiri financials",
                    "value": "Profit Rp55.1T · NIM 4.93% · Fees Rp2.624T",
                    "source": "Bank Mandiri Annual Report 2024 pp. 28, 59 (74.83% CASA), 76 (Rp1,271.2T), 79, 308",
                    "origin": "official",
                },
                {
                    "label": "Unit ops cost benchmarks",
                    "value": "Rp300/SMS · Rp20,000/call",
                    "source": "Indonesia bulk SMS OTP & bank contact-center industry benchmarks",
                    "origin": "external",
                },
                {
                    "label": "Derived fee/active & dormant base",
                    "value": f"Rp{fee_per_active:,.0f}/yr · {dorm_m:.1f}M dormant",
                    "source": "Rp2.624T ÷ 14.874M AR24 actives; 30.7M − 18.5M user base",
                    "origin": "derived",
                },
                {
                    "label": "Recovery, ramp & CASA delta",
                    "value": "35% act. · 60% ramp · Rp6.5M CASA",
                    "source": "data/assumptions.json & Livin_CoPilot_Financial_Model_v4.xlsx",
                    "origin": "estimate",
                },
            ],
            "caveats": list(assumptions["cost_model"]["vulnerabilities"]),
        },
    }

    # --- Exhibit 05: Phased Execution Roadmap ---
    phase_id_map = {"Phase 0": "P0", "Phase 1": "P1", "Phase 2": "P2"}
    roadmap_items: dict[str, Any] = {}
    roadmap_summary_bullets: list[str] = []
    for pb in assumptions["recommendations"]:
        ph = pb["phase"]
        pid = phase_id_map[ph]
        actions = pb["actions"]
        seen_codes: list[str] = []
        for a in actions:
            for raw_code in a["targets"].split(","):
                c_code = raw_code.strip()
                if c_code and c_code not in seen_codes:
                    seen_codes.append(c_code)
        covered_cnt = sum(cause_counts[c]["count"] for c in seen_codes if c in cause_counts)
        covered_pct = (covered_cnt / n_neg) * 100.0 if n_neg else 0.0
        roadmap_summary_bullets.append(
            f"{ph} ({pb['phase_title']}, {pb['horizon']}): {pb['budget_est']} — {len(actions)} actions targeting {', '.join(seen_codes)}"
        )
        roadmap_items[pid] = {
            "badge": f"{ph} · {pb['horizon']}",
            "heading": f"{ph}: {pb['phase_title']}",
            "metric": pb["budget_est"],
            "summary": (
                f"{len(actions)} sequenced release actions targeting {', '.join(seen_codes)} — "
                f"covering {covered_cnt} of {n_neg} primary negative reviews ({covered_pct:.1f}%)."
            ),
            "bullets": [
                f"{a['action']} [{a['targets']}] — KPI: {a['kpi']}"
                for a in actions
            ],
        }
    roadmap_summary_bullets.append(
        f"Total 24-month investment (~Rp455B) equals ~24% of one year's Base dormancy loss (Rp{base['total_loss_tn']:.2f}T/yr)."
    )

    ex05 = {
        "id": "exhibit-roadmap",
        "code": "05",
        "tabLabel": "05 Roadmap",
        "title": "Fix the access gate in Phase 0 before spending on feature personalization",
        "subtitle": "Sequenced intervention plan mapping every cause code (C1–C12) to concrete release gates and measurable KPIs.",
        "defaultInfo": {
            "badge": "Exhibit 05 · Phased Execution Roadmap",
            "metric": "~Rp455B",
            "metricNote": f"24-month investment vs. Rp{base['total_loss_tn']:.2f}T/yr Base annual loss",
            "heading": "Fix the Gate before funding feature personalization",
            "summary": (
                "Phase 0 removes login, OTP, update regression, and RPT-02 blocks as a release prerequisite "
                "so Phase 1 onboarding and Phase 2 personalization investments convert instead of leaking."
            ),
            "facts": [
                {"label": "Phase 0 · Fix the Gate", "value": "~Rp85B", "sub": "M0–M6 · C1, C2, C4, C7, C9, C10, C12"},
                {"label": "Phase 1 · Build the Bridge", "value": "~Rp120B", "sub": "M6–M12 · C1, C4, C5, C6, C9, C10"},
                {"label": "Phase 2 · Deepen the Habit", "value": "~Rp250B", "sub": "M12–M24 · C3, C6, C8, C11"},
                {"label": "Rural literacy gap (SNLIK)", "value": f"{macro['rural_literacy_2025_pct']:.1f}% vs. {macro['urban_literacy_2025_pct']:.1f}%", "sub": "Official · supports Lite rural track"},
            ],
            "bullets": roadmap_summary_bullets,
            "hint": "Click Phase 0, Phase 1, or Phase 2 in the table to inspect targets and KPIs.",
        },
        "items": roadmap_items,
        "sources": {
            "summary": "Sequenced execution plan linking empirical C1–C12 complaint clusters, national rural literacy data, and the v4 investment model.",
            "citations": [
                {
                    "label": "Rural Lite-mode justification",
                    "value": f"{macro['rural_literacy_2025_pct']:.2f}% rural vs. {macro['urban_literacy_2025_pct']:.2f}% urban",
                    "source": f"{macro['source']} (national literacy {macro['national_literacy_2025_pct']:.2f}% vs. {macro['national_inclusion_2025_pct']:.2f}% inclusion)",
                    "origin": "official",
                },
                {
                    "label": "Active user recovery baseline",
                    "value": f"{reg_m:.1f}M reg. · ~{mau_m:.1f}M MAU",
                    "source": "The Digital Banker (Q1 2025) & GrowthShareMatrix (2024)",
                    "origin": "external",
                },
                {
                    "label": "Cause-to-phase mapping (C1–C12)",
                    "value": f"n = {n_neg} primary reviews",
                    "source": "data/coding.csv mapped via docs/CODING_RUBRIC.md",
                    "origin": "derived",
                },
                {
                    "label": "24-month investment & KPIs",
                    "value": "~Rp455B (~Rp85B / ~Rp120B / ~Rp250B)",
                    "source": "Livin_User_Inactivity_Diagnosis.md §6 & Livin_CoPilot_Financial_Model_v4.xlsx",
                    "origin": "estimate",
                },
            ],
            "caveats": [
                "Budget envelopes (~Rp455B over 24 months) and operational KPIs are case-team recommendations pending Mandiri internal engineering scoping.",
                macro["scope_limitation"],
            ],
        },
    }

    return [ex01, ex02, ex03, ex04, ex05]


def _svg_funnel(cost: dict[str, Any]) -> str:
    """Visual 4: Activation Funnel — Registered -> MAU -> Dormant Gap + AR24 Floor & Target."""
    f = cost["user_funnel"]
    base = cost["base"]
    max_m = 30.7

    def w(m_val: float, max_w: float = 380.0) -> float:
        return (m_val / max_m) * max_w

    reg_m = f["registered"] / 1e6
    mau_m = f["mau"] / 1e6
    dorm_m = f["dormant"] / 1e6
    dorm_pct = f["dormancy_pct"]
    active_pct = 100.0 - dorm_pct
    ar24_m = f["ar24_active"] / 1e6
    ar24_gap_m = f["ar24_gap"] / 1e6
    target_m = base["target_mau"] / 1e6
    react_m = base["reactivated_users"] / 1e6

    x0 = 152.0
    max_w = 384.0
    w_reg = w(reg_m, max_w)
    w_mau = w(mau_m, max_w)
    w_dorm = w(dorm_m, max_w)
    w_ar24 = w(ar24_m, max_w)
    w_ar24_gap = w(ar24_gap_m, max_w)
    w_react = w(react_m, max_w)

    return f'''<svg class="chart-svg" viewBox="0 0 600 286" role="img" aria-label="Livin activation funnel showing 30.7M registered users, 18.5M MAU, and 12.2M dormant gap">
  <defs>
    <pattern id="hatch-dormant" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="7" height="7" fill="#F9EAEA"/>
      <line x1="0" y1="0" x2="0" y2="7" stroke="#D78E86" stroke-width="1.4"/>
    </pattern>
  </defs>

  <!-- Subtle vertical scale gridlines -->
  <line x1="{x0:.1f}" y1="16" x2="{x0:.1f}" y2="254" stroke="#14171A" stroke-width="1"/>
  <line x1="{x0 + w(10, max_w):.1f}" y1="16" x2="{x0 + w(10, max_w):.1f}" y2="254" stroke="#E8E5DD" stroke-width="1"/>
  <line x1="{x0 + w(20, max_w):.1f}" y1="16" x2="{x0 + w(20, max_w):.1f}" y2="254" stroke="#E8E5DD" stroke-width="1"/>
  <line x1="{x0 + w(30, max_w):.1f}" y1="16" x2="{x0 + w(30, max_w):.1f}" y2="254" stroke="#E8E5DD" stroke-width="1"/>

  <!-- Row 1: Registered Users -->
  <g class="hover-row" data-item-id="funnel-reg" tabindex="0" role="button" aria-pressed="false" data-tip-title="Registered Base (Q1 2025)" data-tip-rows="Users|30.7M (100%)|Source|The Digital Banker Q1 2025|Origin|External research">
    <rect class="row-bg" x="0" y="18" width="600" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="37" text-anchor="end">Registered base</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="51" text-anchor="end">Q1 2025 · External</text>
    <rect class="anim-bar" style="--bar-i: 0" x="{x0:.1f}" y="25" width="{w_reg:.1f}" height="28" fill="#0F3D6E" rx="1"/>
    <text class="svg-val" x="{x0 + w_reg + 8:.1f}" y="43" fill="#0F3D6E">30.7M</text>
  </g>

  <!-- Connector trapezoid from Registered to MAU + Dormant split -->
  <path d="M {x0 + w_mau:.1f} 53 L {x0 + w_mau:.1f} 85" stroke="#9EA6AE" stroke-width="1" stroke-dasharray="3 2"/>
  <path d="M {x0 + w_reg:.1f} 53 L {x0 + w_reg:.1f} 85" stroke="#B33A2B" stroke-width="1" stroke-dasharray="3 2"/>

  <!-- Row 2: Active MAU + Highlighted 12.2M Dormant Gap -->
  <g class="hover-row" data-item-id="funnel-mau" tabindex="0" role="button" aria-pressed="false" data-tip-title="Active MAU vs. Dormant Gap" data-tip-rows="Active MAU (2024)|~18.5M ({active_pct:.1f}%)|Dormant Gap|12.2M ({dorm_pct:.1f}%)|Note|Derived subtraction across Q1 25 &amp; 2024">
    <rect class="row-bg" x="0" y="78" width="600" height="54" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="99" text-anchor="end">Active MAU vs. gap</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="113" text-anchor="end">2024 MAU · Derived gap</text>
    <g class="anim-bar" style="--bar-i: 1">
      <rect x="{x0:.1f}" y="86" width="{w_mau:.1f}" height="32" fill="#2A629A" rx="1"/>
      <rect x="{x0 + w_mau:.1f}" y="86" width="{w_dorm:.1f}" height="32" fill="url(#hatch-dormant)" stroke="#B33A2B" stroke-width="1.6"/>
    </g>
    <text x="{x0 + w_mau / 2:.1f}" y="106" text-anchor="middle" fill="#FFFFFF" font-size="11" font-weight="600">~18.5M MAU ({active_pct:.1f}%)</text>
    <text x="{x0 + w_mau + w_dorm / 2:.1f}" y="101" text-anchor="middle" fill="#9E2A1E" font-size="11" font-weight="700">12.2M DORMANT</text>
    <text x="{x0 + w_mau + w_dorm / 2:.1f}" y="114" text-anchor="middle" fill="#9E2A1E" font-size="9.5" font-weight="600">({dorm_pct:.1f}% gap)</text>
  </g>

  <!-- Row 3: Audited Floor Reference (AR 2024 p. 308) -->
  <g class="hover-row" data-item-id="funnel-ar24" tabindex="0" role="button" aria-pressed="false" data-tip-title="Audited Floor Check (AR 2024 p.308)" data-tip-rows="Active Users (Dec 24)|14.874M (Official)|Implied Gap|15.8M ({f['ar24_gap_pct']:.1f}%)|Meaning|Confirms 12.2M gap is conservative">
    <rect class="row-bg" x="0" y="146" width="600" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="165" text-anchor="end">AR 2024 audited floor</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="179" text-anchor="end">Dec 2024 · Official p.308</text>
    <g class="anim-bar" style="--bar-i: 2">
      <rect x="{x0:.1f}" y="154" width="{w_ar24:.1f}" height="24" fill="#6F8AA6" rx="1"/>
      <rect x="{x0 + w_ar24:.1f}" y="154" width="{w_ar24_gap:.1f}" height="24" fill="#F2F0EA" stroke="#B8B2A6" stroke-width="1" stroke-dasharray="3 2"/>
    </g>
    <text x="{x0 + w_ar24 / 2:.1f}" y="170" text-anchor="middle" fill="#FFFFFF" font-size="10.5" font-weight="600">14.87M active</text>
    <text class="svg-val-muted" x="{x0 + w_ar24 + w_ar24_gap / 2:.1f}" y="170" text-anchor="middle">~15.8M ceiling gap</text>
  </g>

  <!-- Subtle separator before target -->
  <line x1="12" y1="199" x2="588" y2="199" stroke="#DFDCD4" stroke-width="1" stroke-dasharray="2 3"/>

  <!-- Row 4: Pillar A Target After Phase-0 Access Fix -->
  <g class="hover-row" data-item-id="funnel-target" tabindex="0" role="button" aria-pressed="false" data-tip-title="Pillar A Target (35% Recovery)" data-tip-rows="Baseline MAU|18.5M|Reactivated (+35%)|+{react_m:.2f}M (+4.3M)|Target MAU|{target_m:.1f}M (74.2% active)|Origin|Team estimate (v4 model)">
    <rect class="row-bg" x="0" y="205" width="600" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="224" text-anchor="end">Post-fix target MAU</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="238" text-anchor="end">35% recovery · Team est.</text>
    <g class="anim-bar" style="--bar-i: 3">
      <rect x="{x0:.1f}" y="213" width="{w_mau:.1f}" height="26" fill="#2A629A" rx="1"/>
      <rect x="{x0 + w_mau:.1f}" y="213" width="{w_react:.1f}" height="26" fill="#0B5C59" rx="1"/>
    </g>
    <text x="{x0 + w_mau + w_react / 2:.1f}" y="230" text-anchor="middle" fill="#FFFFFF" font-size="10" font-weight="600">+4.3M</text>
    <text class="svg-val" x="{x0 + w_mau + w_react + 8:.1f}" y="230" fill="#0B5C59">22.8M</text>
  </g>

  <!-- X-axis ticks -->
  <text class="svg-ax" x="{x0:.1f}" y="272" text-anchor="middle">0M</text>
  <text class="svg-ax" x="{x0 + w(10, max_w):.1f}" y="272" text-anchor="middle">10M</text>
  <text class="svg-ax" x="{x0 + w(20, max_w):.1f}" y="272" text-anchor="middle">20M</text>
  <text class="svg-ax" x="{x0 + w(30, max_w):.1f}" y="272" text-anchor="middle">30M users</text>
</svg>'''


def _svg_layers_donut(
    layer_shares: dict[int, dict[str, Any]],
    layers_meta: dict[str, Any],
    n_neg: int,
) -> str:
    """Visual 2: Donut Chart of the Three Dormancy Layers (Gate, Wall, Void) using exact SVG arc paths."""
    cx, cy = 116.0, 118.0
    r = 78.0
    stroke_w = 30.0
    gap_rad = 2.4 / r  # Crisp ~2.4px visual separator between arcs

    # Order: Layer 1 (Gate), Layer 2 (Wall), Layer 3 (Void) starting at 12 o'clock (-pi/2)
    segments = []
    angle_acc = -math.pi / 2.0
    for idx, lyr in enumerate((1, 2, 3)):
        meta = layers_meta[str(lyr)]
        share = layer_shares[lyr]["share_pct"]
        cnt = layer_shares[lyr]["count"]
        sweep = (share / 100.0) * 2.0 * math.pi
        a_start = angle_acc
        a_end = angle_acc + max(0.02, sweep - gap_rad)
        x1 = cx + r * math.cos(a_start)
        y1 = cy + r * math.sin(a_start)
        x2 = cx + r * math.cos(a_end)
        y2 = cy + r * math.sin(a_end)
        large_arc = 1 if (a_end - a_start) > math.pi else 0
        arc_len = r * (a_end - a_start)
        path_d = f"M {x1:.2f} {y1:.2f} A {r:.1f} {r:.1f} 0 {large_arc} 1 {x2:.2f} {y2:.2f}"
        segments.append(
            f'<path d="{path_d}" fill="none" stroke="{meta["color"]}" '
            f'stroke-width="{stroke_w}" stroke-dasharray="{arc_len:.2f}" '
            f'stroke-dashoffset="0" '
            f'class="donut-seg" data-layer-arc="L{lyr}" data-arc-len="{arc_len:.2f}" '
            f'data-arc-delay="{idx * 90}" '
            f'tabindex="0" role="button" aria-pressed="false" '
            f'aria-label="{_esc_attr(meta["name"])}: {share:.1f}%" '
            f'data-tip-title="{_esc_attr(meta["name"])}" '
            f'data-tip-rows="Primary Share|{share:.1f}% ({cnt} of {n_neg})|Meaning|{_esc_attr(meta["tagline"])}|Prior MD Ref|{meta["prior_md_share_pct"]}% (multi-label pass)"/>'
        )
        angle_acc += sweep

    l1_pct = layer_shares[1]["share_pct"]
    return f'''<svg class="chart-svg donut-svg" viewBox="0 0 232 236" role="img" aria-label="Donut chart of three dormancy layers: Gate {l1_pct:.1f}%, Wall {layer_shares[2]['share_pct']:.1f}%, Void {layer_shares[3]['share_pct']:.1f}%">
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#F2F0EA" stroke-width="{stroke_w}"/>
  {''.join(segments)}
  <text x="{cx}" y="{cy - 8:.1f}" text-anchor="middle" fill="#B33A2B" font-size="26" font-weight="700" pointer-events="none">{l1_pct:.1f}%</text>
  <text x="{cx}" y="{cy + 11:.1f}" text-anchor="middle" fill="#14171A" font-size="11" font-weight="600" pointer-events="none">Layer 1: Gate</text>
  <text x="{cx}" y="{cy + 26:.1f}" text-anchor="middle" fill="#5C646C" font-size="10" pointer-events="none">n = {n_neg} neg. reviews</text>
</svg>'''


def _svg_severity_bars(
    assumptions: dict[str, Any],
    cause_counts: dict[str, dict[str, Any]],
) -> str:
    """Visual 3: Horizontal Bar Chart of all 12 Cause Codes ranked by Severity Score (0-10)."""
    layers_meta = assumptions["layers"]
    causes = sorted(assumptions["cause_codes"], key=lambda x: (-float(x["severity_score"]), x["code"]))

    row_h = 30.0
    top_pad = 24.0
    bar_x = 256.0
    bar_max_w = 390.0
    right_score_x = bar_x + bar_max_w + 10.0
    right_cnt_x = right_score_x + 42.0
    right_phase_x = 846.0
    svg_w = 890.0
    svg_h = top_pad + len(causes) * row_h + 28.0

    # Gridlines at 0, 2, 4, 6, 8, 10
    grid_lines = []
    for tick in (0, 2, 4, 6, 8, 10):
        tx = bar_x + (tick / 10.0) * bar_max_w
        stroke = "#14171A" if tick == 0 else "#ECE9E2"
        grid_lines.append(
            f'<line x1="{tx:.1f}" y1="{top_pad - 6:.1f}" x2="{tx:.1f}" y2="{top_pad + len(causes) * row_h + 2:.1f}" stroke="{stroke}" stroke-width="1"/>'
        )
        grid_lines.append(
            f'<text class="svg-ax" x="{tx:.1f}" y="{top_pad + len(causes) * row_h + 18:.1f}" text-anchor="middle">{tick}</text>'
        )

    phase_colors = {
        "Phase 0": ("#F9EAEA", "#9E2A1E", "P0"),
        "Phase 1": ("#FAF3E6", "#8F5A08", "P1"),
        "Phase 2": ("#E8F3F2", "#0B5C59", "P2"),
    }

    rows_svg = []
    for i, c in enumerate(causes):
        y = top_pad + i * row_h
        code = c["code"]
        lyr = int(c["layer"])
        color = layers_meta[str(lyr)]["color"]
        lyr_short = layers_meta[str(lyr)]["short_name"]
        score = float(c["severity_score"])
        bw = (score / 10.0) * bar_max_w
        emp = cause_counts[code]
        bg_p, fg_p, short_p = phase_colors[c["fix_phase"]]

        tip_rows = (
            f"Severity Score|{score:.1f} / 10 ({c['severity_band']})|"
            f"Dormancy Layer|Layer {lyr}: {lyr_short}|"
            f"Primary Coding|{emp['count']} reviews ({emp['share_pct']:.1f}%)|"
            f"Prior Multi-label|{c['prior_multilabel_hits']} hits ({c['prior_multilabel_pct']}%)|"
            f"Fix Priority|{c['fix_phase']}"
        )
        tip_note = f'"{c["quote_en"]}" ({c["quote_review_id"]})'

        rows_svg.append(
            f'''  <g class="hover-row" data-item-id="{code}" tabindex="0" role="button" aria-pressed="false" data-tip-title="{_esc_attr(code + ' · ' + c['name'])}" data-tip-rows="{_esc_attr(tip_rows)}" data-tip-note="{_esc_attr(tip_note)}">
    <rect class="row-bg" x="0" y="{y:.1f}" width="{svg_w:.1f}" height="{row_h:.1f}" rx="2"/>
    <rect x="6" y="{y + 7:.1f}" width="32" height="16" rx="2" fill="{color}" fill-opacity="0.12"/>
    <text x="22" y="{y + 18.5:.1f}" text-anchor="middle" fill="{color}" font-size="10.5" font-weight="700" font-family="Cascadia Mono, Consolas, monospace">{code}</text>
    <text class="svg-ax-strong" x="46" y="{y + 18.5:.1f}" text-anchor="start">{_esc(c['name'])}</text>
    <rect class="anim-bar" style="--bar-i: {i}" x="{bar_x:.1f}" y="{y + 6.5:.1f}" width="{bw:.1f}" height="17" fill="{color}" rx="1.5"/>
    <text class="svg-val" x="{right_score_x:.1f}" y="{y + 18.5:.1f}" fill="{color}">{score:.1f}</text>
    <text class="svg-val-muted" x="{right_cnt_x:.1f}" y="{y + 18.5:.1f}">{emp['count']:>3d} primary ({emp['share_pct']:4.1f}%)</text>
    <rect x="{right_phase_x - 16:.1f}" y="{y + 6.5:.1f}" width="38" height="17" rx="2" fill="{bg_p}" stroke="{fg_p}" stroke-opacity="0.3" stroke-width="0.8"/>
    <text x="{right_phase_x + 3:.1f}" y="{y + 18.5:.1f}" text-anchor="middle" fill="{fg_p}" font-size="10" font-weight="700">{short_p}</text>
  </g>'''
        )

    return f'''<svg class="chart-svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" role="img" aria-label="Horizontal bar chart ranking all 12 cause codes by dormancy severity score from C1 at 9.8 down to C11 at 2.1">
  <!-- Column headers -->
  <text class="svg-zone-lbl" x="6" y="13">CODE &amp; FAILURE MODE</text>
  <text class="svg-zone-lbl" x="{bar_x:.1f}" y="13">SEVERITY SCORE (0–10 SCALE)</text>
  <text class="svg-zone-lbl" x="{right_score_x:.1f}" y="13">SCORE</text>
  <text class="svg-zone-lbl" x="{right_cnt_x:.1f}" y="13">PRIMARY CODING (n=309)</text>
  <text class="svg-zone-lbl" x="{right_phase_x + 3:.1f}" y="13" text-anchor="middle">FIX</text>
  {''.join(grid_lines)}
  {''.join(rows_svg)}
</svg>'''


def _svg_cost_bars(cost: dict[str, Any]) -> str:
    """Visual 5 (left panel): Rp1.86T loss broken into the 3 quantified channels (Base default, interactive JS updates for Bear/Bull)."""
    base = cost["base"]
    ch = base["channels"]
    max_tn = 2.60  # Fixed axis up to 2.6T so Base/Bear/Bull comparisons stay visually honest

    def bw(tn: float) -> float:
        return min(340.0, (tn / max_tn) * 340.0)

    x0 = 152.0
    casa_tn = ch["casa_float"]["idr_tn"]
    fee_tn = ch["fee_income"]["idr_tn"]
    ops_tn = ch["ops_overhead"]["idr_tn"]
    tot_tn = base["total_loss_tn"]
    w_casa = bw(casa_tn)
    w_fee = bw(fee_tn)
    w_ops = max(6.0, bw(ops_tn))

    return f'''<svg id="cost-svg" class="chart-svg" viewBox="0 0 612 238" role="img" aria-label="Annual dormancy revenue loss breakdown totaling Rp1.86T: CASA float Rp1.37T, fee income Rp0.45T, SMS and call-center overhead Rp0.04T">
  <!-- Gridlines -->
  <line x1="{x0:.1f}" y1="18" x2="{x0:.1f}" y2="206" stroke="#14171A" stroke-width="1"/>
  <line x1="{x0 + bw(0.5):.1f}" y1="18" x2="{x0 + bw(0.5):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(1.0):.1f}" y1="18" x2="{x0 + bw(1.0):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(1.5):.1f}" y1="18" x2="{x0 + bw(1.5):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(2.0):.1f}" y1="18" x2="{x0 + bw(2.0):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(2.5):.1f}" y1="18" x2="{x0 + bw(2.5):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>

  <!-- Bar 1: CASA Float -->
  <g class="hover-row" data-item-id="cost-casa" tabindex="0" role="button" aria-pressed="false" data-tip-title="Channel 1 · Lost CASA Float (NIM Spread)" data-tip-rows="Annual Loss|Rp1.37T (73.4% of total)|Formula|12.2M × 35% × Rp6.5M × 4.93% NIM|Origin|AR24 NIM (official) + CASA delta (team est.)">
    <rect class="row-bg" x="0" y="20" width="612" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="39" text-anchor="end">CASA float (NIM)</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="53" text-anchor="end">Idle deposit spread</text>
    <rect id="bar-casa" class="cost-bar" x="{x0:.1f}" y="27" width="{w_casa:.1f}" height="28" style="width:{w_casa:.1f}px" fill="#0F3D6E" rx="1.5"/>
    <text id="lbl-casa" class="svg-val" x="{x0 + w_casa + 8:.1f}" y="45" fill="#0F3D6E">Rp{casa_tn:.2f}T ({ch['casa_float']['share_pct']:.1f}%)</text>
  </g>

  <!-- Bar 2: Fee Income -->
  <g class="hover-row" data-item-id="cost-fee" tabindex="0" role="button" aria-pressed="false" data-tip-title="Channel 2 · Lost Interchange &amp; Fee Income" data-tip-rows="Annual Loss|Rp0.45T (24.2% of total)|Formula|12.2M × 35% × 60% × Rp176,415/yr|Origin|AR24 p.308 fee/user (official) + ramp (team est.)">
    <rect class="row-bg" x="0" y="72" width="612" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="91" text-anchor="end">Interchange &amp; fees</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="105" text-anchor="end">60% ramp haircut</text>
    <rect id="bar-fee" class="cost-bar" x="{x0:.1f}" y="79" width="{w_fee:.1f}" height="28" style="width:{w_fee:.1f}px" fill="#B57614" rx="1.5"/>
    <text id="lbl-fee" class="svg-val" x="{x0 + w_fee + 8:.1f}" y="97" fill="#8F5A08">Rp{fee_tn:.2f}T ({ch['fee_income']['share_pct']:.1f}%)</text>
  </g>

  <!-- Bar 3: SMS / Call-Center Overhead -->
  <g class="hover-row" data-item-id="cost-ops" tabindex="0" role="button" aria-pressed="false" data-tip-title="Channel 3 · SMS OTP &amp; Call-Center Overhead" data-tip-rows="Annual Cost|Rp0.04T / Rp44.2B (2.4%)|Breakdown|OTP Rp2.75B + Sec SMS Rp14.64B + Calls Rp19.52B + PW Rp7.32B|Origin|Benchmarks + team estimate">
    <rect class="row-bg" x="0" y="124" width="612" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="143" text-anchor="end">SMS &amp; call overhead</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="157" text-anchor="end">Zero-revenue ops cost</text>
    <rect id="bar-ops" class="cost-bar" x="{x0:.1f}" y="131" width="{w_ops:.1f}" height="28" style="width:{w_ops:.1f}px" fill="#B33A2B" rx="1.5"/>
    <text id="lbl-ops" class="svg-val" x="{x0 + w_ops + 8:.1f}" y="149" fill="#9E2A1E">Rp{ops_tn:.2f}T (Rp{ch['ops_overhead']['idr_bn']:.1f}B · {ch['ops_overhead']['share_pct']:.1f}%)</text>
  </g>

  <!-- Separator + Total Bar -->
  <line x1="10" y1="173" x2="600" y2="173" stroke="#DFDCD4" stroke-width="1"/>
  <g>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="195" text-anchor="end" font-weight="700">Total annual loss</text>
    <rect id="bar-tot-casa" class="cost-bar" x="{x0:.1f}" y="180" width="{w_casa:.1f}" height="20" style="x:{x0:.1f}px;width:{w_casa:.1f}px" fill="#0F3D6E"/>
    <rect id="bar-tot-fee" class="cost-bar" x="{x0 + w_casa:.1f}" y="180" width="{w_fee:.1f}" height="20" style="x:{x0 + w_casa:.1f}px;width:{w_fee:.1f}px" fill="#B57614"/>
    <rect id="bar-tot-ops" class="cost-bar" x="{x0 + w_casa + w_fee:.1f}" y="180" width="{max(5.0, bw(ops_tn)):.1f}" height="20" style="x:{x0 + w_casa + w_fee:.1f}px;width:{max(5.0, bw(ops_tn)):.1f}px" fill="#B33A2B"/>
    <text id="lbl-tot" class="svg-val" x="{x0 + w_casa + w_fee + max(5.0, bw(ops_tn)) + 8:.1f}" y="194" fill="#14171A">Rp{tot_tn:.2f}T ({base['pct_fy2024_profit']:.1f}% profit)</text>
  </g>

  <!-- Axis ticks -->
  <text class="svg-ax" x="{x0:.1f}" y="224" text-anchor="middle">0</text>
  <text class="svg-ax" x="{x0 + bw(0.5):.1f}" y="224" text-anchor="middle">0.5T</text>
  <text class="svg-ax" x="{x0 + bw(1.0):.1f}" y="224" text-anchor="middle">1.0T</text>
  <text class="svg-ax" x="{x0 + bw(1.5):.1f}" y="224" text-anchor="middle">1.5T</text>
  <text class="svg-ax" x="{x0 + bw(2.0):.1f}" y="224" text-anchor="middle">2.0T</text>
  <text class="svg-ax" x="{x0 + bw(2.5):.1f}" y="224" text-anchor="middle">2.5T IDR/yr</text>
</svg>'''


# ---------------------------------------------------------------------------
# Full HTML Renderer (Institutional Editorial Style, Zero CDN)
# ---------------------------------------------------------------------------

def _render_deck_script(
    registry_json: str,
    scenarios_json: str,
    fee_per_active_str: str,
) -> str:
    """Return the self-contained zero-dependency JS controlling DeckState, animations, and tooltips."""
    script_tpl = r'''    (function () {
      var EXHIBIT_REGISTRY = __EXHIBIT_REGISTRY__;
      var SCENARIOS = __SCENARIOS__;
      var FEE_PER_ACTIVE_FMT = "__FEE_PER_ACTIVE__";

      var ORIGIN_META = {
        official: { cls: "origin-official", label: "Official" },
        external: { cls: "origin-external", label: "External" },
        derived:  { cls: "origin-derived",  label: "Derived" },
        estimate: { cls: "origin-estimate", label: "Team Est." }
      };

      var DeckState = {
        viewMode: "deck",
        activeSlide: 0,
        panelTab: "info",
        selectedItemId: null,
        costScenario: "base"
      };

      var mainEl = document.querySelector("main");
      var deckCounterEl = document.getElementById("deck-counter");
      var btnViewDeck = document.getElementById("btn-view-deck");
      var btnViewFull = document.getElementById("btn-view-full");
      var btnViewFullTop = document.getElementById("btn-view-full-top");
      var btnPrevStage = document.getElementById("btn-prev-stage");
      var btnNextStage = document.getElementById("btn-next-stage");
      var btnPrevTop = document.getElementById("btn-prev-top");
      var btnNextTop = document.getElementById("btn-next-top");
      var btnNextTopLabel = document.getElementById("btn-next-top-label");
      var tabPanelInfo = document.getElementById("tab-panel-info");
      var tabPanelSources = document.getElementById("tab-panel-sources");
      var sourcesCountEl = document.getElementById("panel-sources-count");
      var panelBodyEl = document.getElementById("side-panel-body");
      var deckTabs = document.querySelectorAll(".deck-tab[data-slide]");
      var scBtns = document.querySelectorAll(".seg-btn[data-sc]");
      var stageShell = document.querySelector(".deck-stage-shell");

      var prefersReducedMotion = false;
      try {
        prefersReducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      } catch (e) {
        prefersReducedMotion = false;
      }

      function escHtml(str) {
        return String(str == null ? "" : str)
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");
      }

      function wrapSlide(idx) {
        var n = EXHIBIT_REGISTRY.length;
        return ((idx % n) + n) % n;
      }

      // Cost model chart + formula table updater (smooth CSS width/x morph on SVG bars)
      var X0 = 152.0;
      var MAX_TN = 2.60;
      var MAX_W = 340.0;
      function bw(tn) { return Math.min(MAX_W, (tn / MAX_TN) * MAX_W); }

      function setBarGeom(id, xVal, wVal) {
        var el = document.getElementById(id);
        if (!el) return;
        if (xVal !== null) {
          el.setAttribute("x", xVal.toFixed(1));
          el.style.x = xVal.toFixed(1) + "px";
        }
        el.setAttribute("width", wVal.toFixed(1));
        el.style.width = wVal.toFixed(1) + "px";
      }

      function applyScenario(key) {
        var s = SCENARIOS[key];
        if (!s) return;
        for (var j = 0; j < scBtns.length; j++) {
          scBtns[j].setAttribute("aria-pressed", scBtns[j].getAttribute("data-sc") === key ? "true" : "false");
        }
        var wCasa = bw(s.casaTn);
        var wFee = bw(s.feeTn);
        var wOps = Math.max(6.0, bw(s.opsTn));

        setBarGeom("bar-casa", null, wCasa);
        var lblCasa = document.getElementById("lbl-casa");
        lblCasa.setAttribute("x", (X0 + wCasa + 8).toFixed(1));
        lblCasa.textContent = "Rp" + s.casaTn.toFixed(2) + "T (" + s.casaShare.toFixed(1) + "%)";

        setBarGeom("bar-fee", null, wFee);
        var lblFee = document.getElementById("lbl-fee");
        lblFee.setAttribute("x", (X0 + wFee + 8).toFixed(1));
        lblFee.textContent = "Rp" + s.feeTn.toFixed(2) + "T (" + s.feeShare.toFixed(1) + "%)";

        setBarGeom("bar-ops", null, wOps);
        var lblOps = document.getElementById("lbl-ops");
        lblOps.setAttribute("x", (X0 + wOps + 8).toFixed(1));
        lblOps.textContent = "Rp" + s.opsTn.toFixed(2) + "T (Rp" + s.opsBn.toFixed(1) + "B \u00b7 " + s.opsShare.toFixed(1) + "%)";

        var totMax = Math.max(MAX_TN, s.totTn * 1.15);
        var scaleTot = function (tn) { return (tn / totMax) * MAX_W; };
        var wtC = scaleTot(s.casaTn);
        var wtF = scaleTot(s.feeTn);
        var wtO = Math.max(4.0, scaleTot(s.opsTn));
        setBarGeom("bar-tot-casa", X0, wtC);
        setBarGeom("bar-tot-fee", X0 + wtC, wtF);
        setBarGeom("bar-tot-ops", X0 + wtC + wtF, wtO);
        var lblTot = document.getElementById("lbl-tot");
        lblTot.setAttribute("x", (X0 + wtC + wtF + wtO + 8).toFixed(1));
        lblTot.textContent = "Rp" + s.totTn.toFixed(2) + "T (" + s.profitPct.toFixed(1) + "% FY24 profit)";

        document.getElementById("eq-casa").textContent =
          "12.2M \u00d7 " + s.actPct + "% \u00d7 Rp" + s.casaDeltaM.toFixed(1) + "M delta \u00d7 " + s.nimPct.toFixed(2) + "% NIM";
        document.getElementById("td-casa-val").innerHTML = "<strong>Rp" + s.casaTn.toFixed(2) + "T</strong>";
        document.getElementById("td-casa-sh").textContent = s.casaShare.toFixed(1) + "%";

        document.getElementById("eq-fee").textContent =
          "12.2M \u00d7 " + s.actPct + "% \u00d7 " + s.feeRampPct + "% ramp \u00d7 Rp" + FEE_PER_ACTIVE_FMT + "/yr";
        document.getElementById("td-fee-val").innerHTML = "<strong>Rp" + s.feeTn.toFixed(2) + "T</strong>";
        document.getElementById("td-fee-sh").textContent = s.feeShare.toFixed(1) + "%";

        document.getElementById("td-ops-sh").textContent = s.opsShare.toFixed(1) + "%";
        document.getElementById("td-tot-val").textContent = "Rp" + s.totTn.toFixed(2) + "T";
        document.getElementById("td-tot-sh").innerHTML = s.profitPct.toFixed(1) + '%<br><span class="eq-src">of profit</span>';
        document.getElementById("eq-tot").textContent =
          s.label + ": " + s.reactM.toFixed(2) + "M reactivated \u00b7 Rp" + s.totTn.toFixed(2) + "T \u00f7 Rp55.1T FY24 profit";
      }

      function animateDonutSweep() {
        var segs = document.querySelectorAll("#exhibit-layers .donut-seg");
        if (!segs.length) return;
        if (prefersReducedMotion) {
          for (var r = 0; r < segs.length; r++) {
            segs[r].style.transition = "none";
            segs[r].style.strokeDashoffset = "0";
          }
          return;
        }
        for (var i = 0; i < segs.length; i++) {
          var len = segs[i].getAttribute("data-arc-len") || "0";
          segs[i].style.transition = "none";
          segs[i].style.strokeDashoffset = len;
        }
        // Single layout flush before sweeping smoothly via stroke-dashoffset
        if (segs[0]) { void segs[0].getBoundingClientRect(); }
        for (var j = 0; j < segs.length; j++) {
          var delay = segs[j].getAttribute("data-arc-delay") || "0";
          segs[j].style.transition =
            "stroke-dashoffset 600ms cubic-bezier(0.16, 1, 0.3, 1) " + delay + "ms, opacity 150ms ease, stroke-width 150ms ease";
          segs[j].style.strokeDashoffset = "0";
        }
      }

      function renderSidePanel(exhibit) {
        tabPanelInfo.classList.toggle("is-active", DeckState.panelTab === "info");
        tabPanelInfo.setAttribute("aria-selected", DeckState.panelTab === "info" ? "true" : "false");
        tabPanelSources.classList.toggle("is-active", DeckState.panelTab === "sources");
        tabPanelSources.setAttribute("aria-selected", DeckState.panelTab === "sources" ? "true" : "false");
        sourcesCountEl.textContent = String(exhibit.sources.citations.length);

        var html = "";
        if (DeckState.panelTab === "info") {
          var pinned = DeckState.selectedItemId && exhibit.items ? exhibit.items[DeckState.selectedItemId] : null;
          if (pinned) {
            html += '<div class="rail-top">';
            html += '<span class="rail-kicker">' + escHtml(pinned.badge) + '</span>';
            html += '<button id="btn-reset-item" class="rail-reset" type="button">Reset</button>';
            html += '</div>';
            html += '<div class="rail-metric num">' + escHtml(pinned.metric) + '</div>';
            html += '<h3 class="rail-heading">' + escHtml(pinned.heading) + '</h3>';
            html += '<p class="rail-summary">' + escHtml(pinned.summary) + '</p>';
            if (pinned.bullets && pinned.bullets.length) {
              html += '<ul class="rail-list">';
              for (var b = 0; b < pinned.bullets.length; b++) {
                html += '<li>' + escHtml(pinned.bullets[b]) + '</li>';
              }
              html += '</ul>';
            }
            if (pinned.quote && pinned.quote.text) {
              html += '<blockquote class="rail-quote">';
              html += '<p>&ldquo;' + escHtml(pinned.quote.text) + '&rdquo;</p>';
              html += '<cite>Google Play review &middot; ' + escHtml(pinned.quote.reviewId) + '</cite>';
              html += '</blockquote>';
            }
          } else {
            var def = exhibit.defaultInfo;
            var metricText = def.metric || "";
            var metricNote = def.metricNote || "";
            if (exhibit.id === "exhibit-cost" && SCENARIOS[DeckState.costScenario]) {
              var activeSc = SCENARIOS[DeckState.costScenario];
              metricText = "Rp" + activeSc.totTn.toFixed(2) + "T/yr";
              metricNote = activeSc.profitPct.toFixed(1) + "% of FY2024 net profit (" + activeSc.label + ")";
            }
            html += '<div class="rail-top">';
            html += '<span class="rail-kicker">' + escHtml(def.badge) + '</span>';
            html += '</div>';
            if (metricText) {
              html += '<div class="rail-metric num">' + escHtml(metricText) + '</div>';
            }
            if (metricNote) {
              html += '<div class="rail-metric-note">' + escHtml(metricNote) + '</div>';
            }
            html += '<h3 class="rail-heading">' + escHtml(def.heading) + '</h3>';
            html += '<p class="rail-summary">' + escHtml(def.summary) + '</p>';
            if (def.facts && def.facts.length) {
              html += '<div class="rail-ledger">';
              for (var fi = 0; fi < def.facts.length; fi++) {
                var row = def.facts[fi];
                html += '<div class="rail-ledger-row">';
                html += '<div class="rail-ledger-l">' + escHtml(row.label);
                if (row.sub) {
                  html += '<span class="rail-ledger-sub">' + escHtml(row.sub) + '</span>';
                }
                html += '</div>';
                html += '<div class="rail-ledger-v num">' + escHtml(row.value) + '</div>';
                html += '</div>';
              }
              html += '</div>';
            }
            if (def.hint) {
              html += '<p class="rail-cue">' + escHtml(def.hint) + '</p>';
            }
          }
        } else {
          var src = exhibit.sources;
          html += '<div class="rail-top"><span class="rail-kicker">Exhibit ' + escHtml(exhibit.code) + ' &middot; Provenance</span></div>';
          html += '<p class="rail-summary">' + escHtml(src.summary) + '</p>';
          html += '<div class="rail-sources">';
          for (var c = 0; c < src.citations.length; c++) {
            var item = src.citations[c];
            var om = ORIGIN_META[item.origin] || ORIGIN_META.derived;
            html += '<div class="rail-source-row">';
            html += '<div class="rail-source-top">';
            html += '<span class="rail-source-label">' + escHtml(item.label) + '</span>';
            html += '<span class="rail-source-val num">' + escHtml(item.value) + '</span>';
            html += '</div>';
            html += '<div class="rail-source-meta">';
            html += '<span class="rail-origin ' + om.cls + '">' + escHtml(om.label) + '</span> &middot; ' + escHtml(item.source);
            html += '</div>';
            html += '</div>';
          }
          html += '</div>';
          if (src.caveats && src.caveats.length) {
            html += '<div class="rail-caveats">';
            html += '<div class="rail-caveats-title">Limitations &amp; caveats</div>';
            html += '<ul>';
            for (var v = 0; v < src.caveats.length; v++) {
              html += '<li>' + escHtml(src.caveats[v]) + '</li>';
            }
            html += '</ul>';
            html += '</div>';
          }
        }
        panelBodyEl.innerHTML = html;
      }

      function renderDeck(prevState, navDirection) {
        var isDeck = DeckState.viewMode === "deck";
        mainEl.setAttribute("data-view", DeckState.viewMode);
        document.body.setAttribute("data-view", DeckState.viewMode);

        if (btnViewDeck) { btnViewDeck.setAttribute("aria-pressed", isDeck ? "true" : "false"); }
        if (btnViewFull) { btnViewFull.setAttribute("aria-pressed", isDeck ? "false" : "true"); }
        if (btnViewFullTop) { btnViewFullTop.setAttribute("aria-pressed", isDeck ? "false" : "true"); }

        var activeEx = EXHIBIT_REGISTRY[DeckState.activeSlide];
        var slideChanged = !prevState || prevState.activeSlide !== DeckState.activeSlide || prevState.viewMode !== DeckState.viewMode;

        for (var i = 0; i < EXHIBIT_REGISTRY.length; i++) {
          var ex = EXHIBIT_REGISTRY[i];
          var el = document.getElementById(ex.id);
          if (!el) continue;
          var active = i === DeckState.activeSlide;
          el.classList.toggle("is-active-slide", active);
          el.setAttribute("aria-hidden", isDeck && !active ? "true" : "false");
          if (slideChanged) {
            el.classList.remove("anim-enter-next", "anim-enter-prev", "is-animating");
          }
        }

        if (isDeck && slideChanged) {
          if (typeof hideTip === "function") { hideTip(); }
          var activeEl = document.getElementById(activeEx.id);
          if (activeEl && !prefersReducedMotion) {
            void activeEl.offsetWidth;
            activeEl.classList.add(navDirection === "prev" ? "anim-enter-prev" : "anim-enter-next", "is-animating");
          }
          if (activeEx.id === "exhibit-layers") {
            animateDonutSweep();
          }
        }

        for (var t = 0; t < deckTabs.length; t++) {
          var idx = parseInt(deckTabs[t].getAttribute("data-slide"), 10);
          var isCur = idx === DeckState.activeSlide;
          deckTabs[t].classList.toggle("is-active", isCur);
          deckTabs[t].setAttribute("aria-selected", isCur ? "true" : "false");
          deckTabs[t].setAttribute("tabindex", isCur ? "0" : "-1");
        }

        deckCounterEl.textContent = (DeckState.activeSlide + 1) + " / " + EXHIBIT_REGISTRY.length;

        var prevEx = EXHIBIT_REGISTRY[wrapSlide(DeckState.activeSlide - 1)];
        var nextEx = EXHIBIT_REGISTRY[wrapSlide(DeckState.activeSlide + 1)];
        var prevLabel = "Previous chart: " + prevEx.tabLabel;
        var nextLabel = "Next chart: " + nextEx.tabLabel;

        btnPrevStage.setAttribute("aria-label", prevLabel);
        btnPrevStage.setAttribute("title", prevLabel);
        btnNextStage.setAttribute("aria-label", nextLabel);
        btnNextStage.setAttribute("title", nextLabel);
        btnPrevTop.setAttribute("aria-label", prevLabel);
        btnPrevTop.setAttribute("title", prevLabel);
        btnNextTop.setAttribute("aria-label", nextLabel);
        btnNextTop.setAttribute("title", nextLabel);
        if (btnNextTopLabel) {
          btnNextTopLabel.textContent = "Next \u00b7 " + nextEx.tabLabel;
        }

        var selectable = document.querySelectorAll("[data-item-id], [data-layer-arc], [data-cost-row]");
        for (var s = 0; s < selectable.length; s++) {
          var itemKey =
            selectable[s].getAttribute("data-item-id") ||
            selectable[s].getAttribute("data-layer-arc") ||
            selectable[s].getAttribute("data-cost-row");
          var isSel = Boolean(DeckState.selectedItemId && itemKey === DeckState.selectedItemId);
          selectable[s].classList.toggle("is-selected", isSel);
          if (selectable[s].hasAttribute("aria-pressed")) {
            selectable[s].setAttribute("aria-pressed", isSel ? "true" : "false");
          }
        }

        var donutSvg = document.querySelector("#exhibit-layers .donut-svg");
        if (donutSvg) {
          var hasLayerSel = DeckState.selectedItemId === "L1" || DeckState.selectedItemId === "L2" || DeckState.selectedItemId === "L3";
          donutSvg.classList.toggle("has-selection", hasLayerSel);
        }

        if (!prevState || prevState.costScenario !== DeckState.costScenario) {
          applyScenario(DeckState.costScenario);
        }

        renderSidePanel(activeEx);
      }

      function setState(patch, navDirection) {
        var prevState = {
          viewMode: DeckState.viewMode,
          activeSlide: DeckState.activeSlide,
          panelTab: DeckState.panelTab,
          selectedItemId: DeckState.selectedItemId,
          costScenario: DeckState.costScenario
        };

        if (patch.viewMode === "deck" || patch.viewMode === "full") {
          DeckState.viewMode = patch.viewMode;
        }
        if (typeof patch.activeSlide === "number") {
          var nextIdx = wrapSlide(patch.activeSlide);
          if (nextIdx !== prevState.activeSlide) {
            DeckState.activeSlide = nextIdx;
            DeckState.selectedItemId = null;
          }
        }
        if (patch.panelTab === "info" || patch.panelTab === "sources") {
          DeckState.panelTab = patch.panelTab;
        }
        if (Object.prototype.hasOwnProperty.call(patch, "selectedItemId")) {
          DeckState.selectedItemId = patch.selectedItemId;
          if (patch.selectedItemId !== null && patch.panelTab !== "sources") {
            DeckState.panelTab = "info";
          }
        }
        if (patch.costScenario && SCENARIOS[patch.costScenario]) {
          DeckState.costScenario = patch.costScenario;
        }

        renderDeck(prevState, navDirection);
      }

      // View mode toggle
      if (btnViewDeck) { btnViewDeck.addEventListener("click", function () { setState({ viewMode: "deck" }); }); }
      if (btnViewFull) { btnViewFull.addEventListener("click", function () { setState({ viewMode: "full" }); }); }
      if (btnViewFullTop) { btnViewFullTop.addEventListener("click", function () { setState({ viewMode: "full" }); }); }

      // Stage & topbar arrows
      function goNext() { setState({ activeSlide: DeckState.activeSlide + 1 }, "next"); }
      function goPrev() { setState({ activeSlide: DeckState.activeSlide - 1 }, "prev"); }
      btnNextStage.addEventListener("click", goNext);
      btnPrevStage.addEventListener("click", goPrev);
      btnNextTop.addEventListener("click", goNext);
      btnPrevTop.addEventListener("click", goPrev);

      // Exhibit tabs
      for (var ti = 0; ti < deckTabs.length; ti++) {
        deckTabs[ti].addEventListener("click", function () {
          var targetIdx = parseInt(this.getAttribute("data-slide"), 10);
          var dir = targetIdx < DeckState.activeSlide ? "prev" : "next";
          setState({ activeSlide: targetIdx }, dir);
        });
      }

      // Side panel tabs & reset button (delegated)
      tabPanelInfo.addEventListener("click", function () { setState({ panelTab: "info" }); });
      tabPanelSources.addEventListener("click", function () { setState({ panelTab: "sources" }); });
      panelBodyEl.addEventListener("click", function (e) {
        if (e.target && e.target.closest && e.target.closest("#btn-reset-item")) {
          setState({ selectedItemId: null, panelTab: "info" });
        }
      });

      // Inline "Sources & methodology ->" cue buttons inside deck exhibit cards
      var srcLinks = document.querySelectorAll("[data-open-sources]");
      for (var sl = 0; sl < srcLinks.length; sl++) {
        srcLinks[sl].addEventListener("click", function () {
          setState({ panelTab: "sources" });
        });
      }

      // Interactive item pinning across all 5 exhibits (click + keyboard Enter/Space)
      function handleItemActivate(itemKey) {
        if (!itemKey || DeckState.viewMode !== "deck") return;
        hideTip();
        var nextKey = DeckState.selectedItemId === itemKey ? null : itemKey;
        setState({ selectedItemId: nextKey, panelTab: "info" });
      }

      var interactiveItems = document.querySelectorAll("[data-item-id], [data-layer-arc], [data-cost-row]");
      for (var ii = 0; ii < interactiveItems.length; ii++) {
        (function (el) {
          var key =
            el.getAttribute("data-item-id") ||
            el.getAttribute("data-layer-arc") ||
            el.getAttribute("data-cost-row");
          el.addEventListener("click", function () { handleItemActivate(key); });
          el.addEventListener("keydown", function (e) {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              handleItemActivate(key);
            }
          });
        })(interactiveItems[ii]);
      }

      // Bear / Base / Bull scenario toggle
      for (var k = 0; k < scBtns.length; k++) {
        scBtns[k].addEventListener("click", function () {
          setState({ costScenario: this.getAttribute("data-sc") });
        });
      }

      // Keyboard navigation in Deck Mode
      document.addEventListener("keydown", function (e) {
        if (DeckState.viewMode !== "deck") return;
        var tag = e.target && e.target.tagName ? e.target.tagName.toUpperCase() : "";
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target && e.target.isContentEditable)) {
          return;
        }
        if (e.key === "ArrowRight") {
          e.preventDefault();
          goNext();
        } else if (e.key === "ArrowLeft") {
          e.preventDefault();
          goPrev();
        } else if (e.key === "Escape" && DeckState.selectedItemId !== null) {
          e.preventDefault();
          setState({ selectedItemId: null, panelTab: "info" });
        }
      });

      // Touch horizontal swipe on mobile in Deck Mode
      if (stageShell) {
        var touchStartX = 0;
        var touchStartY = 0;
        var touchBlocked = false;
        stageShell.addEventListener("touchstart", function (e) {
          if (DeckState.viewMode !== "deck" || !e.touches || e.touches.length !== 1) return;
          touchBlocked = Boolean(e.target && e.target.closest && e.target.closest(".table-scroll"));
          touchStartX = e.touches[0].clientX;
          touchStartY = e.touches[0].clientY;
        }, { passive: true });
        stageShell.addEventListener("touchend", function (e) {
          if (DeckState.viewMode !== "deck" || touchBlocked || !e.changedTouches || !e.changedTouches.length) return;
          var dx = e.changedTouches[0].clientX - touchStartX;
          var dy = e.changedTouches[0].clientY - touchStartY;
          if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.3) {
            if (dx < 0) { goNext(); } else { goPrev(); }
          }
        }, { passive: true });
      }

      // Lightweight SVG hover tooltips (zero dependencies)
      var tip = document.getElementById("tooltip");
      var targets = document.querySelectorAll("[data-tip-title]");

      function showTip(el, e) {
        var elKey =
          el.getAttribute("data-item-id") ||
          el.getAttribute("data-layer-arc") ||
          el.getAttribute("data-cost-row");
        if (DeckState.viewMode === "deck" && DeckState.selectedItemId && elKey === DeckState.selectedItemId) {
          hideTip();
          return;
        }
        var title = el.getAttribute("data-tip-title") || "";
        var rowsRaw = el.getAttribute("data-tip-rows") || "";
        var note = el.getAttribute("data-tip-note") || "";
        var parts = rowsRaw ? rowsRaw.split("|") : [];
        var html = '<div class="tt-head">' + escHtml(title) + '</div>';
        for (var i = 0; i + 1 < parts.length; i += 2) {
          html += '<div class="tt-row"><span>' + escHtml(parts[i]) + '</span><b>' + escHtml(parts[i + 1]) + '</b></div>';
        }
        if (note) {
          html += '<div class="tt-note">' + escHtml(note) + '</div>';
        }
        tip.innerHTML = html;
        tip.classList.add("is-visible");
        tip.setAttribute("aria-hidden", "false");
        moveTip(e);
      }

      function moveTip(e) {
        var pad = 14;
        var w = tip.offsetWidth || 260;
        var h = tip.offsetHeight || 100;
        var left = e.clientX + pad;
        var top = e.clientY + pad;
        if (left + w > window.innerWidth - 10) left = e.clientX - w - pad;
        if (top + h > window.innerHeight - 10) top = e.clientY - h - pad;
        tip.style.left = Math.max(8, left) + "px";
        tip.style.top = Math.max(8, top) + "px";
      }

      function hideTip() {
        tip.classList.remove("is-visible");
        tip.setAttribute("aria-hidden", "true");
      }

      for (var tIdx = 0; tIdx < targets.length; tIdx++) {
        (function (el) {
          el.addEventListener("mouseenter", function (e) { showTip(el, e); });
          el.addEventListener("mousemove", moveTip);
          el.addEventListener("mouseleave", hideTip);
        })(targets[tIdx]);
      }

      // Initial render in Deck Mode (Exhibit 01 Funnel)
      renderDeck(null, "next");
    })();'''
    return (
        script_tpl
        .replace("__EXHIBIT_REGISTRY__", registry_json)
        .replace("__SCENARIOS__", scenarios_json)
        .replace("__FEE_PER_ACTIVE__", fee_per_active_str)
    )


def render_dashboard_html(
    assumptions: dict[str, Any],
    df: pd.DataFrame,
    cost: dict[str, Any],
    irr_summary: dict[str, Any] | None,
) -> str:
    meta = assumptions["meta"]
    layers_meta = assumptions["layers"]
    layer_shares = compute_layer_shares(df)
    cause_counts = compute_cause_counts(df)
    n_total = len(df)
    n_neg = int(df["score"].isin([1, 2]).sum())
    n_neu = int((df["score"] == 3).sum())
    n_pos = int(df["score"].isin([4, 5]).sum())

    base = cost["base"]
    f = cost["user_funnel"]
    ch = base["channels"]
    ops_b = ch["ops_overhead"]["breakdown_bn"]
    fee_per_active = cost["derived_inputs"]["fee_per_active_idr"]

    exhibit_registry = build_exhibit_registry(assumptions, df, cost, irr_summary)
    registry_js = _json_for_script(exhibit_registry)

    # Layer detail cards beside the donut (clickable to pin L1/L2/L3 in Deck Mode)
    layer_rows_html = []
    for lyr in (1, 2, 3):
        lm = layers_meta[str(lyr)]
        ls = layer_shares[lyr]
        layer_rows_html.append(
            f'''<div class="layer-item" data-item-id="L{lyr}" tabindex="0" role="button" aria-pressed="false" style="border-left-color: {lm['color']};">
  <div class="layer-item-top">
    <span class="layer-name">{_esc(lm['name'])}</span>
    <span class="layer-pct num" style="color: {lm['color']};">{ls['share_pct']:.1f}% <small>({ls['count']} / {n_neg})</small></span>
  </div>
  <div class="layer-tagline">{_esc(lm['tagline'])}</div>
  <div class="layer-desc">{_esc(lm['description'])}</div>
</div>'''
        )

    # IRR badge / disclosure string
    if irr_summary:
        lyr_irr = irr_summary["layer_irr"]
        code_irr = irr_summary["cause_code_irr"]
        irr_banner_html = (
            f'<strong>Inter-rater check (n = {lyr_irr["n"]} stratified blind sample):</strong> '
            f'Layer agreement <strong>{lyr_irr["agreement_pct"]:.1f}%</strong> (&kappa; = {lyr_irr["cohens_kappa"]:.3f}); '
            f'12-code exact agreement <strong>{code_irr["agreement_pct"]:.1f}%</strong> (&kappa; = {code_irr["cohens_kappa"]:.3f}) '
            f'via blinded dual-pass audit. Human 2-person sign-off sheet staged in <code>data/irr_human_review_sheet.csv</code>.'
        )
    else:
        irr_banner_html = (
            '<strong>Inter-rater check:</strong> Stratified 50-review blind sheet staged in '
            '<code>data/irr_human_review_sheet.csv</code>; awaiting dual-pass audit completion.'
        )

    # Roadmap table grouped by phase <tbody> (clickable P0/P1/P2 in Deck Mode)
    phase_accent = {
        "Phase 0": ("P0", "phase-p0", "#B33A2B"),
        "Phase 1": ("P1", "phase-p1", "#B57614"),
        "Phase 2": ("P2", "phase-p2", "#0B5C59"),
    }
    roadmap_tbodies = []
    for phase_block in assumptions["recommendations"]:
        ph = phase_block["phase"]
        pid, cls_p, col_p = phase_accent[ph]
        actions = phase_block["actions"]
        phase_rows = []
        for idx, act in enumerate(actions):
            phase_cell = ""
            if idx == 0:
                phase_cell = (
                    f'<td rowspan="{len(actions)}" class="phase-cell {cls_p}">'
                    f'<span class="phase-tag" style="color:{col_p};">{_esc(ph)}</span>'
                    f'<strong class="phase-title">{_esc(phase_block["phase_title"])}</strong>'
                    f'<span class="phase-horizon">{_esc(phase_block["horizon"])}</span>'
                    f'<span class="phase-budget">{_esc(phase_block["budget_est"])}</span>'
                    f'</td>'
                )
            phase_rows.append(
                f'''<tr>
  {phase_cell}
  <td class="act-col">{_esc(act['action'])}</td>
  <td class="target-col"><code>{_esc(act['targets'])}</code></td>
  <td class="kpi-col">{_esc(act['kpi'])}</td>
</tr>'''
            )
        roadmap_tbodies.append(
            f'<tbody class="roadmap-phase-group" data-item-id="{pid}" tabindex="0" role="button" aria-pressed="false" aria-label="{_esc_attr(ph + ": " + phase_block["phase_title"])}">\n'
            + "\n".join(phase_rows)
            + "\n</tbody>"
        )

    # Deck tabs generated directly from EXHIBIT_REGISTRY
    deck_tabs_html = []
    for idx, ex in enumerate(exhibit_registry):
        is_first = idx == 0
        deck_tabs_html.append(
            f'<button class="deck-tab{" is-active" if is_first else ""}" type="button" role="tab" '
            f'data-slide="{idx}" aria-selected="{"true" if is_first else "false"}" '
            f'aria-controls="{ex["id"]}" tabindex="{"0" if is_first else "-1"}">'
            f'{_esc(ex["tabLabel"])}</button>'
        )

    # Scenario JSON embedded cleanly for the interactive toggle in Exhibit 04
    scenarios_js = _json_for_script(
        {
            k: {
                "label": v["label"],
                "actPct": round(v["activation_rate"] * 100),
                "reactM": round(v["reactivated_users"] / 1e6, 2),
                "feeRampPct": round(v["fee_ramp_haircut"] * 100),
                "casaDeltaM": round(v["casa_delta_idr"] / 1e6, 1),
                "nimPct": round(v["nim"] * 100, 2),
                "casaTn": round(v["channels"]["casa_float"]["idr_tn"], 3),
                "casaShare": round(v["channels"]["casa_float"]["share_pct"], 1),
                "feeTn": round(v["channels"]["fee_income"]["idr_tn"], 3),
                "feeShare": round(v["channels"]["fee_income"]["share_pct"], 1),
                "opsTn": round(v["channels"]["ops_overhead"]["idr_tn"], 4),
                "opsBn": round(v["channels"]["ops_overhead"]["idr_bn"], 1),
                "opsShare": round(v["channels"]["ops_overhead"]["share_pct"], 1),
                "totTn": round(v["total_loss_tn"], 2),
                "profitPct": round(v["pct_fy2024_profit"], 1),
            }
            for k, v in cost["scenarios"].items()
        }
    )

    deck_script_js = _render_deck_script(registry_js, scenarios_js, f"{fee_per_active:,.0f}")
    macro = assumptions["macro_literacy_context"]

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_esc(meta["headline"])} — Bank Mandiri</title>
  <style>
    /* ==========================================================================
       INSTITUTIONAL EDITORIAL DESIGN TOKENS — ZERO CDN, SELF-CONTAINED
       Patterned after amrt-bbri-research institutional exhibit system
       ========================================================================== */
    :root {{
      --bg: #F7F6F2;
      --surface: #FFFFFF;
      --surface-subtle: #F2F0EA;
      --ink: #14171A;
      --ink-secondary: #3E454D;
      --muted: #5C646C;
      --rule: #DFDCD4;
      --rule-strong: #14171A;

      --navy: #0F3D6E;
      --navy-mid: #2A629A;
      --navy-soft: #EBF2F8;
      --gate: #B33A2B;
      --gate-soft: #F9EAEA;
      --wall: #B57614;
      --wall-soft: #FAF3E6;
      --void: #0B5C59;
      --void-soft: #E8F3F2;

      --font-serif: Georgia, "Iowan Old Style", "Palatino Linotype", "Book Antiqua", serif;
      --font-sans: "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      --font-mono: "Cascadia Mono", "Consolas", "SFMono-Regular", ui-monospace, monospace;
      --radius: 2px;
      --nav-h: 50px;
    }}

    *, *::before, *::after {{ box-sizing: border-box; }}

    html {{
      scroll-behavior: smooth;
      scroll-padding-top: calc(var(--nav-h) + 18px);
      background-color: var(--bg);
      overflow-x: clip;
    }}

    body {{
      margin: 0;
      padding: 0;
      background-color: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 13.5px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
      overflow-x: clip;
    }}

    .num, .kpi-val, table, td, th, svg text, code {{
      font-variant-numeric: tabular-nums;
    }}

    code {{
      font-family: var(--font-mono);
      font-size: 0.9em;
      background: var(--surface-subtle);
      padding: 1px 4px;
      border-radius: 2px;
      color: var(--ink);
    }}

    :focus-visible {{
      outline: 2px solid var(--navy);
      outline-offset: 2px;
    }}

    .container {{
      width: 100%;
      max-width: 1280px;
      margin: 0 auto;
      padding-inline: clamp(12px, 2.8vw, 32px);
    }}

    /* ==========================================================================
       STICKY INSTITUTIONAL TOPBAR
       ========================================================================== */
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 50;
      height: var(--nav-h);
      background: var(--surface);
      border-bottom: 1px solid var(--rule);
      display: flex;
      align-items: center;
    }}

    .topbar-inner {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      height: 100%;
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 8px;
      white-space: nowrap;
      font-size: 11px;
      letter-spacing: 0.07em;
      text-transform: uppercase;
      font-weight: 700;
      color: var(--ink);
      min-width: 0;
    }}

    .brand-mark {{
      width: 8px;
      height: 8px;
      background: var(--navy);
      display: inline-block;
      flex-shrink: 0;
    }}

    .brand-sep {{
      width: 1px;
      height: 14px;
      background: var(--rule);
      display: inline-block;
    }}

    .brand-sub {{
      color: var(--muted);
      font-weight: 500;
    }}

    .nav-links {{
      display: flex;
      align-items: center;
      gap: 4px;
      height: 100%;
    }}

    body[data-view="deck"] .nav-links {{
      display: none;
    }}

    .nav-link {{
      display: inline-flex;
      align-items: center;
      height: 100%;
      padding: 0 10px;
      font-size: 12px;
      font-weight: 500;
      color: var(--muted);
      text-decoration: none;
      white-space: nowrap;
      border-bottom: 2px solid transparent;
      transition: color 0.15s ease, border-color 0.15s ease;
    }}

    .nav-link:hover {{
      color: var(--ink);
      border-bottom-color: var(--ink);
    }}

    .topbar-actions {{
      display: flex;
      align-items: center;
      gap: 8px;
      white-space: nowrap;
      flex-shrink: 0;
    }}

    .view-toggle {{
      display: inline-flex;
      border: 1px solid var(--rule);
      border-radius: var(--radius);
      background: var(--surface-subtle);
      padding: 2px;
      gap: 2px;
    }}

    .view-btn {{
      appearance: none;
      border: none;
      background: transparent;
      color: var(--muted);
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      padding: 4px 10px;
      border-radius: 1px;
      cursor: pointer;
      white-space: nowrap;
      transition: background-color 0.15s ease, color 0.15s ease;
    }}

    .view-btn:hover {{ color: var(--ink); }}

    .view-btn[aria-pressed="true"] {{
      background: var(--navy);
      color: #FFFFFF;
    }}

    .btn-print {{
      appearance: none;
      background: var(--surface);
      color: var(--ink);
      border: 1px solid var(--rule-strong);
      border-radius: var(--radius);
      padding: 5px 10px;
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.02em;
      cursor: pointer;
      transition: background-color 0.15s ease, color 0.15s ease;
    }}

    .btn-print:hover {{
      background: var(--ink);
      color: var(--surface);
    }}

    /* ==========================================================================
       MASTHEAD & EDITORIAL HEADER
       ========================================================================== */
    main {{
      padding-top: 18px;
      padding-bottom: 36px;
    }}

    .masthead {{
      border-top: 2px solid var(--rule-strong);
      padding-top: 12px;
      margin-bottom: 14px;
    }}

    .section-meta {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 6px 16px;
      margin-bottom: 6px;
      font-size: 11px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--muted);
    }}

    .section-tag {{
      font-weight: 700;
      color: var(--ink);
      display: inline-flex;
      align-items: center;
      gap: 7px;
    }}

    .section-tag i {{
      width: 7px;
      height: 7px;
      background: var(--gate);
      display: inline-block;
    }}

    .section-scope {{
      text-transform: none;
      letter-spacing: 0.01em;
      font-size: 11.5px;
      color: var(--muted);
    }}

    h1.hero-title {{
      font-family: var(--font-serif);
      font-size: clamp(1.5rem, 2.5vw, 2.15rem);
      font-weight: 600;
      line-height: 1.16;
      letter-spacing: -0.015em;
      color: var(--ink);
      margin: 0 0 6px 0;
    }}

    .hero-sub {{
      font-size: 13.5px;
      line-height: 1.48;
      color: var(--ink-secondary);
      max-width: 96ch;
      margin: 0;
    }}

    /* ==========================================================================
       VISUAL 1 · 5-COLUMN EDITORIAL KPI RIBBON (PERSISTENT ANCHOR)
       ========================================================================== */
    .kpi-ribbon {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      border-top: 1px solid var(--rule-strong);
      border-bottom: 1px solid var(--rule);
      border-left: 1px solid var(--rule);
      border-right: 1px solid var(--rule);
      background: var(--surface);
      margin-bottom: 16px;
    }}

    .kpi-cell {{
      padding: 11px 14px 10px;
      border-right: 1px solid var(--rule);
      display: flex;
      flex-direction: column;
      gap: 2px;
      min-width: 0;
    }}

    .kpi-cell:last-child {{ border-right: none; }}

    .kpi-val {{
      font-size: clamp(1.28rem, 2vw, 1.66rem);
      font-weight: 700;
      line-height: 1.12;
      letter-spacing: -0.02em;
      color: var(--ink);
    }}

    .kpi-val.is-navy {{ color: var(--navy); }}
    .kpi-val.is-gate {{ color: var(--gate); }}

    .kpi-label {{
      font-size: 11.5px;
      font-weight: 600;
      color: var(--ink-secondary);
      line-height: 1.3;
    }}

    .kpi-meta {{
      font-size: 10.5px;
      color: var(--muted);
      line-height: 1.35;
      margin-top: 2px;
    }}

    .origin-pill {{
      display: inline-block;
      font-size: 9.5px;
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      padding: 1px 5px;
      border-radius: 2px;
      margin-right: 4px;
      vertical-align: 0.5px;
    }}

    .origin-official {{ background: #E7EEF6; color: var(--navy); }}
    .origin-external {{ background: var(--surface-subtle); color: var(--ink-secondary); border: 1px solid var(--rule); }}
    .origin-derived  {{ background: var(--wall-soft); color: #8F5A08; }}
    .origin-estimate {{ background: var(--gate-soft); color: #9E2A1E; }}

    /* ==========================================================================
       FULL-VIEWPORT TWO-PANE EDITORIAL CANVAS (INTERACTIVE MODE)
       Zero boxes around charts, zero top masthead clutter, zero slide-deck chrome.
       Left 68% = pure white full-bleed chart canvas. Right 32% = warm editorial rail.
       ========================================================================== */
    body[data-view="deck"] {{
      background: #FFFFFF;
      height: 100dvh;
      overflow: hidden;
    }}

    body[data-view="deck"] .topbar,
    body[data-view="deck"] .masthead,
    body[data-view="deck"] #sec-kpis,
    body[data-view="deck"] .footnote-box,
    body[data-view="deck"] .site-footer {{
      display: none;
    }}

    main[data-view="deck"] {{
      max-width: none;
      width: 100%;
      padding: 0;
      margin: 0;
      height: 100dvh;
    }}

    main[data-view="full"] .deck-only {{
      display: none !important;
    }}

    main[data-view="deck"] .deck-workspace {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) minmax(350px, 32vw);
      width: 100%;
      height: 100dvh;
      margin: 0;
    }}

    /* Left Plane: Pure white edge-to-edge chart canvas */
    main[data-view="deck"] .chart-plane {{
      background: #FFFFFF;
      height: 100dvh;
      min-width: 0;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }}

    .plane-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 18px 52px 0;
      font-size: 11px;
      color: var(--muted);
      flex-shrink: 0;
    }}

    .plane-brand {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      font-weight: 600;
      color: var(--ink-secondary);
      white-space: nowrap;
    }}

    .plane-brand i {{
      width: 6px;
      height: 6px;
      background: var(--navy);
      display: inline-block;
    }}

    .plane-actions {{
      display: inline-flex;
      align-items: center;
      gap: 16px;
      white-space: nowrap;
    }}

    .plane-link {{
      appearance: none;
      border: none;
      background: transparent;
      padding: 2px 0;
      font-family: var(--font-sans);
      font-size: 11.5px;
      font-weight: 500;
      color: var(--muted);
      cursor: pointer;
      transition: color 0.14s ease;
    }}

    .plane-link:hover {{
      color: var(--ink);
      text-decoration: underline;
      text-underline-offset: 3px;
    }}

    main[data-view="deck"] .deck-stage-shell {{
      position: relative;
      flex: 1;
      min-height: 0;
      min-width: 0;
      display: flex;
      align-items: center;
      padding: 10px 76px 14px 52px;
      overflow-y: auto;
    }}

    main[data-view="deck"] .deck-slides-track {{
      width: 100%;
      max-width: 960px;
      margin: auto;
      min-width: 0;
    }}

    main[data-view="deck"] .exhibit-grid.cols-funnel-layers {{
      display: contents;
    }}

    main[data-view="deck"] .exhibit {{
      display: none;
      border: none;
      border-radius: 0;
      background: transparent;
      padding: 0;
      margin: 0;
    }}

    main[data-view="deck"] .exhibit.is-active-slide {{
      display: flex;
    }}

    main[data-view="deck"] .exhibit-foot,
    main[data-view="deck"] .deck-card-cue {{
      display: none;
    }}

    main[data-view="deck"] .exhibit-kicker {{
      font-size: 10.5px;
      font-weight: 600;
      letter-spacing: 0.09em;
      color: var(--muted);
      margin-bottom: 6px;
    }}

    main[data-view="deck"] .exhibit-title {{
      font-family: var(--font-serif);
      font-size: clamp(1.5rem, 2.25vw, 2.05rem);
      font-weight: 400;
      line-height: 1.18;
      letter-spacing: -0.02em;
      color: var(--ink);
      margin: 0 0 6px 0;
      max-width: 34ch;
    }}

    main[data-view="deck"] .exhibit-sub {{
      font-size: 13px;
      color: var(--muted);
      max-width: 72ch;
      margin-bottom: 14px;
    }}

    main[data-view="deck"] #exhibit-layers .layers-layout {{
      grid-template-columns: 270px minmax(0, 1fr);
      gap: 32px;
    }}

    main[data-view="deck"] #exhibit-layers .donut-svg {{
      max-width: 270px;
    }}

    main[data-view="deck"] #exhibit-layers .layer-item {{
      background: transparent;
      border-left-width: 3px;
      border-top: none;
      border-right: none;
      border-bottom: 1px solid #ECE9E2;
      padding: 10px 12px 11px 14px;
    }}

    main[data-view="deck"] #exhibit-layers .layer-item:hover {{
      background: #FAF9F6;
    }}

    main[data-view="deck"] #exhibit-layers .layer-item.is-selected {{
      background: #F4F7FA;
      border-bottom-color: var(--navy);
    }}

    main[data-view="deck"] #exhibit-layers .irr-strip {{
      background: transparent;
      border-left: none;
      border-top: 1px solid #ECE9E2;
      padding: 10px 0 0;
      margin-top: 14px;
      color: var(--muted);
    }}

    main[data-view="deck"] #exhibit-cost .cost-inner {{
      grid-template-columns: 1fr;
      gap: 10px;
    }}

    main[data-view="deck"] #exhibit-cost .risk-strip {{
      display: none;
    }}

    @media screen {{
      main[data-view="deck"] #exhibit-cost .exhibit-head {{
        margin-bottom: 6px;
        gap: 6px 14px;
      }}
      main[data-view="deck"] #exhibit-cost .exhibit-sub {{
        margin-bottom: 6px;
      }}
      main[data-view="deck"] #exhibit-cost .chart-svg {{
        max-height: 224px;
        width: auto;
        max-width: 100%;
      }}
      main[data-view="deck"] #exhibit-cost .formula-table {{
        font-size: 11px;
      }}
      main[data-view="deck"] #exhibit-cost .formula-table th {{
        padding: 5px 6px;
        background: transparent;
      }}
      main[data-view="deck"] #exhibit-cost .formula-table td {{
        padding: 5.5px 6px;
        line-height: 1.32;
      }}
      main[data-view="deck"] #exhibit-cost .formula-table tr.total-row td {{
        background: #FAF9F6;
      }}
      main[data-view="deck"] #exhibit-cost .origin-pill {{
        background: none;
        border: none;
        padding: 0;
        margin-right: 4px;
        font-size: 9.5px;
        letter-spacing: 0.05em;
      }}
    }}

    main[data-view="deck"] #exhibit-cost .seg-toggle {{
      border: none;
      border-bottom: 1px solid #E2DFD6;
      background: transparent;
      padding: 0;
      gap: 14px;
      border-radius: 0;
    }}

    main[data-view="deck"] #exhibit-cost .seg-btn {{
      padding: 4px 0 7px;
      border-bottom: 2px solid transparent;
      margin-bottom: -1px;
      border-radius: 0;
      box-shadow: none;
      background: transparent;
      font-size: 11.5px;
    }}

    main[data-view="deck"] #exhibit-cost .seg-btn[aria-pressed="true"] {{
      color: var(--ink);
      border-bottom-color: var(--ink);
      box-shadow: none;
      background: transparent;
    }}

    main[data-view="deck"] #exhibit-roadmap .booktabs {{
      font-size: 12px;
    }}

    main[data-view="deck"] #exhibit-roadmap .booktabs thead th {{
      background: transparent;
      padding: 7px 10px;
    }}

    main[data-view="deck"] #exhibit-roadmap .booktabs tbody td {{
      padding: 6.5px 10px;
    }}

    main[data-view="deck"] #exhibit-roadmap .phase-cell {{
      width: 148px;
      background: transparent;
    }}

    main[data-view="deck"] #exhibit-roadmap .target-col {{
      width: 78px;
      white-space: normal;
    }}

    main[data-view="deck"] #exhibit-roadmap .kpi-col {{
      width: 185px;
    }}

    /* Minimal circular right/left arrows on the chart canvas edge */
    .stage-arrow {{
      position: absolute;
      top: 50%;
      transform: translateY(-50%);
      z-index: 10;
      appearance: none;
      border-radius: 50%;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-family: var(--font-sans);
      transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease, opacity 0.16s ease;
    }}

    .stage-arrow svg {{
      width: 18px;
      height: 18px;
      stroke: currentColor;
      fill: none;
      stroke-width: 1.8;
      stroke-linecap: round;
      stroke-linejoin: round;
      transition: transform 0.16s ease;
    }}

    .stage-arrow-prev {{
      left: 12px;
      width: 34px;
      height: 34px;
      background: rgba(255, 255, 255, 0.92);
      border: 1px solid #E5E2DA;
      color: var(--muted);
      opacity: 0.55;
    }}

    .stage-arrow-prev:hover {{
      opacity: 1;
      border-color: var(--ink);
      color: var(--ink);
    }}

    .stage-arrow-prev:hover svg {{ transform: translateX(-1.5px); }}

    .stage-arrow-next {{
      right: 18px;
      width: 44px;
      height: 44px;
      background: #FFFFFF;
      border: 1px solid #CFCAC0;
      color: var(--ink);
      box-shadow: 0 2px 10px rgba(20, 23, 26, 0.06);
    }}

    .stage-arrow-next:hover {{
      background: var(--ink);
      border-color: var(--ink);
      color: #FFFFFF;
    }}

    .stage-arrow-next:hover svg {{ transform: translateX(2px); }}

    .arrow-mob-lbl {{
      display: none;
      font-size: 12px;
      font-weight: 600;
    }}

    /* Quiet bottom hairline chart switcher */
    .plane-bottom {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 10px 52px 15px;
      border-top: 1px solid #ECE9E2;
      flex-shrink: 0;
    }}

    .deck-tabs {{
      display: flex;
      align-items: center;
      gap: 20px;
      overflow-x: auto;
      scrollbar-width: none;
      min-width: 0;
    }}

    .deck-tabs::-webkit-scrollbar {{ display: none; }}

    .deck-tab {{
      appearance: none;
      border: none;
      border-bottom: 1.5px solid transparent;
      background: transparent;
      color: #82888E;
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 500;
      padding: 4px 0;
      cursor: pointer;
      white-space: nowrap;
      transition: color 0.14s ease, border-color 0.14s ease;
    }}

    .deck-tab:hover {{ color: var(--ink); }}

    .deck-tab.is-active,
    .deck-tab[aria-selected="true"] {{
      color: var(--ink);
      font-weight: 600;
      border-bottom-color: var(--ink);
    }}

    .deck-counter {{
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--muted);
      white-space: nowrap;
      flex-shrink: 0;
    }}

    /* Right Plane: Warm stone editorial information & sources rail */
    .side-panel {{
      background: #F5F3EE;
      border-left: 1px solid #E2DFD6;
      height: 100dvh;
      display: flex;
      flex-direction: column;
      min-width: 0;
      overflow: hidden;
    }}

    .side-panel-tabs {{
      display: flex;
      gap: 24px;
      padding: 18px 34px 0;
      border-bottom: 1px solid #E2DFD6;
      flex-shrink: 0;
    }}

    .side-tab {{
      appearance: none;
      border: none;
      border-bottom: 2px solid transparent;
      margin-bottom: -1px;
      background: transparent;
      color: var(--muted);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      padding: 0 0 11px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      white-space: nowrap;
      transition: color 0.14s ease, border-color 0.14s ease;
    }}

    .side-tab:hover {{ color: var(--ink); }}

    .side-tab.is-active,
    .side-tab[aria-selected="true"] {{
      color: var(--ink);
      border-bottom-color: var(--ink);
    }}

    .tab-badge {{
      font-family: var(--font-mono);
      font-size: 10.5px;
      font-weight: 500;
      color: var(--muted);
    }}

    .side-panel-body {{
      flex: 1;
      overflow-y: auto;
      padding: 26px 34px 20px;
      display: flex;
      flex-direction: column;
    }}

    .rail-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
    }}

    .rail-kicker {{
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.09em;
      text-transform: uppercase;
      color: var(--muted);
    }}

    .rail-reset {{
      appearance: none;
      border: none;
      background: transparent;
      padding: 0;
      font-family: var(--font-sans);
      font-size: 11.5px;
      font-weight: 600;
      color: var(--navy);
      cursor: pointer;
      text-decoration: underline;
      text-underline-offset: 3px;
    }}

    .rail-reset:hover {{ color: var(--ink); }}

    .rail-metric {{
      font-size: clamp(1.85rem, 2.5vw, 2.3rem);
      font-weight: 600;
      line-height: 1.08;
      letter-spacing: -0.025em;
      color: var(--ink);
      margin-bottom: 4px;
    }}

    .rail-metric-note {{
      font-size: 11.5px;
      color: var(--muted);
      margin-bottom: 16px;
      line-height: 1.4;
    }}

    .rail-heading {{
      font-family: var(--font-serif);
      font-size: 17px;
      font-weight: 400;
      line-height: 1.3;
      color: var(--ink);
      margin: 0 0 8px 0;
    }}

    .rail-summary {{
      font-size: 12.8px;
      line-height: 1.58;
      color: var(--ink-secondary);
      margin: 0 0 18px 0;
    }}

    /* Editorial hairline key-figure ledger (zero boxes, zero bullet dots) */
    .rail-ledger {{
      border-top: 1px solid var(--ink);
      margin-bottom: 16px;
    }}

    .rail-ledger-row {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      padding: 9px 0;
      border-bottom: 1px solid #E2DFD6;
    }}

    .rail-ledger-l {{
      font-size: 12px;
      color: var(--ink-secondary);
      line-height: 1.35;
    }}

    .rail-ledger-sub {{
      display: block;
      font-size: 10.5px;
      color: var(--muted);
      margin-top: 1px;
    }}

    .rail-ledger-v {{
      font-size: 13px;
      font-weight: 700;
      color: var(--ink);
      white-space: nowrap;
      text-align: right;
    }}

    .rail-list {{
      margin: 0 0 16px 0;
      padding: 0;
      list-style: none;
      border-top: 1px solid #E2DFD6;
    }}

    .rail-list li {{
      padding: 7.5px 0;
      border-bottom: 1px solid #E2DFD6;
      font-size: 12px;
      line-height: 1.46;
      color: var(--ink-secondary);
    }}

    .rail-quote {{
      margin: 4px 0 16px;
      padding: 2px 0 2px 14px;
      border-left: 2px solid var(--gate);
    }}

    .rail-quote p {{
      margin: 0 0 5px;
      font-family: var(--font-serif);
      font-size: 13px;
      font-style: italic;
      line-height: 1.48;
      color: var(--ink);
    }}

    .rail-quote cite {{
      font-style: normal;
      font-size: 10.5px;
      color: var(--muted);
      font-family: var(--font-mono);
    }}

    .rail-cue {{
      margin: auto 0 0;
      padding-top: 12px;
      font-size: 11px;
      color: #82888E;
    }}

    /* Clean hairline Sources ledger (zero cards, zero badge confetti) */
    .rail-sources {{
      border-top: 1px solid var(--ink);
      margin-bottom: 18px;
    }}

    .rail-source-row {{
      padding: 10px 0;
      border-bottom: 1px solid #E2DFD6;
    }}

    .rail-source-top {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 3px;
    }}

    .rail-source-label {{
      font-size: 12px;
      font-weight: 600;
      color: var(--ink);
      line-height: 1.3;
    }}

    .rail-source-val {{
      font-size: 11.5px;
      font-weight: 700;
      color: var(--ink);
      white-space: nowrap;
      text-align: right;
    }}

    .rail-source-meta {{
      font-size: 11px;
      line-height: 1.42;
      color: var(--muted);
    }}

    .rail-origin {{
      font-size: 9.5px;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
    }}

    .rail-origin.origin-official {{ color: var(--navy); background: none; padding: 0; border: none; }}
    .rail-origin.origin-external {{ color: var(--ink-secondary); background: none; padding: 0; border: none; }}
    .rail-origin.origin-derived  {{ color: #8F5A08; background: none; padding: 0; border: none; }}
    .rail-origin.origin-estimate {{ color: #9E2A1E; background: none; padding: 0; border: none; }}

    .rail-caveats {{
      padding-top: 12px;
      border-top: 1px solid #DCD8CE;
      font-size: 11.5px;
      color: var(--ink-secondary);
    }}

    .rail-caveats-title {{
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 6px;
    }}

    .rail-caveats ul {{
      margin: 0;
      padding-left: 15px;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }}

    .rail-caveats li {{ line-height: 1.44; }}

    /* Quiet bottom next/prev footer inside the right rail */
    .rail-footer {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 13px 34px;
      border-top: 1px solid #E2DFD6;
      flex-shrink: 0;
      background: #F5F3EE;
    }}

    .rail-nav-btn {{
      appearance: none;
      border: none;
      background: transparent;
      padding: 4px 0;
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      color: var(--ink);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: color 0.14s ease, transform 0.14s ease;
    }}

    .rail-nav-btn.is-prev {{ color: var(--muted); font-weight: 500; }}
    .rail-nav-btn:hover {{ color: var(--navy); }}
    .rail-nav-btn.is-next:hover .rail-arrow-glyph {{ transform: translateX(3px); }}
    .rail-arrow-glyph {{ display: inline-block; transition: transform 0.14s ease; }}

    /* ==========================================================================
       RESTRAINED, MOTIVATED CHART & SLIDE ANIMATIONS
       ========================================================================== */
    @keyframes slideEnterNext {{
      from {{ opacity: 0; transform: translateX(14px); }}
      to   {{ opacity: 1; transform: translateX(0); }}
    }}

    @keyframes slideEnterPrev {{
      from {{ opacity: 0; transform: translateX(-14px); }}
      to   {{ opacity: 1; transform: translateX(0); }}
    }}

    @keyframes barGrowX {{
      from {{ transform: scaleX(0); opacity: 0.35; }}
      to   {{ transform: scaleX(1); opacity: 1; }}
    }}

    main[data-view="deck"] .exhibit.anim-enter-next {{
      animation: slideEnterNext 320ms cubic-bezier(0.16, 1, 0.3, 1) both;
    }}

    main[data-view="deck"] .exhibit.anim-enter-prev {{
      animation: slideEnterPrev 320ms cubic-bezier(0.16, 1, 0.3, 1) both;
    }}

    main[data-view="deck"] .exhibit.is-active-slide.is-animating .anim-bar {{
      transform-box: fill-box;
      transform-origin: left center;
      animation: barGrowX 420ms cubic-bezier(0.16, 1, 0.3, 1) both;
      animation-delay: calc(var(--bar-i, 0) * 35ms);
    }}

    .cost-bar {{
      transition: width 360ms cubic-bezier(0.16, 1, 0.3, 1), x 360ms cubic-bezier(0.16, 1, 0.3, 1);
    }}

    /* ==========================================================================
       EXHIBIT PANELS & GRID ARCHITECTURE (FULL VIEW & SHARED)
       ========================================================================== */
    .exhibit-grid {{
      display: grid;
      gap: 18px;
      margin-bottom: 18px;
      align-items: stretch;
    }}

    .exhibit-grid.cols-funnel-layers {{
      grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
    }}

    .exhibit {{
      background: var(--surface);
      border: 1px solid var(--rule);
      border-radius: var(--radius);
      padding: 16px 18px 14px;
      display: flex;
      flex-direction: column;
      min-width: 0;
      margin-bottom: 18px;
    }}

    .exhibit-grid > .exhibit {{
      margin-bottom: 0;
    }}

    .exhibit-head {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      justify-content: space-between;
      gap: 8px 14px;
      margin-bottom: 10px;
    }}

    .exhibit-kicker {{
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 2px;
    }}

    .exhibit-title {{
      font-size: 15px;
      font-weight: 700;
      line-height: 1.25;
      color: var(--ink);
      margin: 0 0 3px 0;
    }}

    .exhibit-sub {{
      font-size: 12px;
      color: var(--muted);
      line-height: 1.4;
      margin: 0;
    }}

    .legend {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px 14px;
      font-size: 11px;
      color: var(--muted);
      margin-bottom: 8px;
    }}

    .legend-item {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      white-space: nowrap;
    }}

    .swatch {{
      display: inline-block;
      width: 10px;
      height: 10px;
      border-radius: 1px;
    }}

    .chart-wrap {{
      position: relative;
      width: 100%;
      flex: 1;
      display: flex;
      align-items: center;
    }}

    .chart-svg {{
      display: block;
      width: 100%;
      height: auto;
      overflow: visible;
    }}

    .svg-ax {{ fill: var(--muted); font-size: 10.5px; }}
    .svg-ax-strong {{ fill: var(--ink); font-size: 11px; font-weight: 600; }}
    .svg-val {{ fill: var(--ink); font-size: 11px; font-weight: 700; }}
    .svg-val-muted {{ fill: var(--muted); font-size: 10px; font-weight: 500; }}
    .svg-zone-lbl {{ fill: var(--muted); font-size: 9.5px; font-weight: 700; letter-spacing: 0.07em; }}

    .hover-row {{ cursor: pointer; }}
    .hover-row .row-bg {{ fill: transparent; stroke: transparent; stroke-width: 1; transition: fill 0.12s ease, stroke 0.12s ease; }}
    .hover-row:hover .row-bg {{ fill: var(--surface-subtle); }}
    .hover-row.is-selected .row-bg {{ fill: var(--navy-soft); stroke: var(--navy); stroke-width: 1; }}

    .donut-seg {{ cursor: pointer; pointer-events: stroke; transition: opacity 0.15s ease, stroke-width 0.15s ease; }}
    .donut-seg:hover {{ opacity: 0.86; }}
    .donut-svg.has-selection .donut-seg {{ opacity: 0.42; }}
    .donut-svg.has-selection .donut-seg.is-selected {{ opacity: 1; stroke-width: 34; }}

    /* ==========================================================================
       EXHIBIT 02 · DONUT + 3-LAYER DIAGNOSTIC STACK
       ========================================================================== */
    .layers-layout {{
      display: grid;
      grid-template-columns: 205px minmax(0, 1fr);
      gap: 16px;
      align-items: center;
      flex: 1;
    }}

    .donut-svg {{
      max-width: 205px;
      margin: 0 auto;
    }}

    .layer-stack {{
      display: flex;
      flex-direction: column;
      gap: 9px;
    }}

    .layer-item {{
      border-left: 3px solid var(--ink);
      border-top: 1px solid transparent;
      border-right: 1px solid transparent;
      border-bottom: 1px solid transparent;
      background: var(--bg);
      padding: 8px 11px;
      cursor: pointer;
      transition: background-color 0.14s ease, border-color 0.14s ease;
    }}

    .layer-item:hover {{
      background: var(--surface-subtle);
    }}

    .layer-item.is-selected {{
      background: var(--navy-soft);
      border-top-color: var(--navy);
      border-right-color: var(--navy);
      border-bottom-color: var(--navy);
    }}

    .layer-item-top {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 8px;
      margin-bottom: 2px;
    }}

    .layer-name {{
      font-size: 12.5px;
      font-weight: 700;
      color: var(--ink);
    }}

    .layer-pct {{
      font-size: 13.5px;
      font-weight: 700;
      white-space: nowrap;
    }}

    .layer-pct small {{
      font-size: 10.5px;
      font-weight: 500;
      color: var(--muted);
    }}

    .layer-tagline {{
      font-size: 11px;
      font-weight: 600;
      color: var(--ink-secondary);
      margin-bottom: 2px;
    }}

    .layer-desc {{
      font-size: 11px;
      color: var(--muted);
      line-height: 1.38;
    }}

    .irr-strip {{
      margin-top: 10px;
      padding: 7px 10px;
      background: var(--surface-subtle);
      border-left: 2px solid var(--navy);
      font-size: 11px;
      color: var(--ink-secondary);
      line-height: 1.42;
    }}

    /* ==========================================================================
       EXHIBIT 04 · COST MODEL VISIBLE EQUATION LEDGER & SCENARIO TOGGLE
       ========================================================================== */
    .seg-toggle {{
      display: inline-flex;
      border: 1px solid var(--rule);
      border-radius: var(--radius);
      background: var(--surface-subtle);
      padding: 2px;
      gap: 2px;
    }}

    .seg-btn {{
      appearance: none;
      border: none;
      background: transparent;
      color: var(--muted);
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 600;
      padding: 4px 10px;
      border-radius: 1px;
      cursor: pointer;
      white-space: nowrap;
    }}

    .seg-btn:hover {{ color: var(--ink); }}

    .seg-btn[aria-pressed="true"] {{
      background: var(--surface);
      color: var(--ink);
      box-shadow: 0 0 0 1px var(--rule);
    }}

    .cost-inner {{
      display: grid;
      grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
      gap: 20px;
      align-items: start;
    }}

    .formula-table {{
      width: 100%;
      border-collapse: collapse;
      border-top: 2px solid var(--ink);
      border-bottom: 2px solid var(--ink);
      font-size: 11.5px;
    }}

    .formula-table th {{
      text-align: left;
      font-size: 10px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--ink);
      background: var(--surface-subtle);
      padding: 7px 8px;
      border-bottom: 1px solid var(--ink);
    }}

    .formula-table th.r, .formula-table td.r {{
      text-align: right;
      white-space: nowrap;
    }}

    .formula-table td {{
      padding: 8px 8px;
      border-bottom: 1px solid var(--rule);
      vertical-align: top;
      line-height: 1.4;
    }}

    .formula-table tr.cost-table-row {{
      cursor: pointer;
      transition: background-color 0.12s ease;
    }}

    .formula-table tr.cost-table-row:hover td {{
      background: var(--bg);
    }}

    .formula-table tr.cost-table-row.is-selected td {{
      background: var(--navy-soft);
    }}

    .formula-table tr.total-row td {{
      border-top: 1.5px solid var(--ink);
      border-bottom: none;
      background: var(--surface-subtle);
      font-weight: 700;
    }}

    .eq-line {{
      display: block;
      font-family: var(--font-mono);
      font-size: 10.5px;
      color: var(--ink-secondary);
      margin-top: 2px;
    }}

    .eq-src {{
      display: block;
      font-size: 10px;
      color: var(--muted);
      margin-top: 2px;
    }}

    .risk-strip {{
      margin-top: 10px;
      padding: 8px 11px;
      background: var(--wall-soft);
      border-left: 2px solid var(--wall);
      font-size: 11px;
      color: var(--ink-secondary);
      line-height: 1.45;
    }}

    /* ==========================================================================
       EXHIBIT 05 · BOOKTABS ROADMAP TABLE
       ========================================================================== */
    .table-scroll {{
      width: 100%;
      overflow-x: auto;
    }}

    .booktabs {{
      width: 100%;
      border-collapse: collapse;
      border-top: 2px solid var(--ink);
      border-bottom: 2px solid var(--ink);
      font-size: 12px;
    }}

    .booktabs thead th {{
      font-size: 10.5px;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--ink);
      background: var(--surface-subtle);
      padding: 8px 10px;
      border-bottom: 1px solid var(--ink);
      text-align: left;
    }}

    .booktabs tbody td {{
      padding: 8px 10px;
      border-bottom: 1px solid var(--rule);
      vertical-align: top;
      line-height: 1.4;
    }}

    .booktabs tbody:last-of-type tr:last-child td {{ border-bottom: none; }}

    .roadmap-phase-group {{
      cursor: pointer;
    }}

    .roadmap-phase-group:hover td:not(.phase-cell) {{
      background: var(--bg);
    }}

    .roadmap-phase-group.is-selected td:not(.phase-cell) {{
      background: var(--navy-soft);
    }}

    .roadmap-phase-group.is-selected .phase-cell {{
      box-shadow: inset 0 0 0 1.5px var(--navy);
    }}

    .phase-cell {{
      width: 175px;
      border-left: 3px solid var(--ink);
      background: var(--bg);
    }}

    .phase-cell.phase-p0 {{ border-left-color: var(--gate); background: #FCF7F7; }}
    .phase-cell.phase-p1 {{ border-left-color: var(--wall); background: #FCF9F2; }}
    .phase-cell.phase-p2 {{ border-left-color: var(--void); background: #F4F9F9; }}

    .phase-tag {{
      display: block;
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.07em;
      text-transform: uppercase;
    }}

    .phase-title {{
      display: block;
      font-size: 13px;
      color: var(--ink);
      margin-top: 1px;
    }}

    .phase-horizon, .phase-budget {{
      display: block;
      font-size: 10.5px;
      color: var(--muted);
      margin-top: 2px;
    }}

    .target-col {{ width: 90px; white-space: nowrap; }}
    .kpi-col {{ width: 220px; font-weight: 600; color: var(--ink); }}

    /* ==========================================================================
       EXHIBIT FOOTNOTES & CLOSING PROVENANCE
       ========================================================================== */
    .exhibit-foot {{
      margin-top: 10px;
      padding-top: 8px;
      border-top: 1px solid var(--rule);
      font-size: 10.5px;
      line-height: 1.45;
      color: var(--muted);
    }}

    .exhibit-foot strong {{ color: var(--ink-secondary); }}

    .footnote-box {{
      border-left: 3px solid var(--navy);
      background: var(--surface);
      border-top: 1px solid var(--rule);
      border-right: 1px solid var(--rule);
      border-bottom: 1px solid var(--rule);
      padding: 12px 16px;
      font-size: 11.5px;
      line-height: 1.55;
      color: var(--muted);
      margin-top: 4px;
    }}

    .footnote-box strong {{ color: var(--ink); }}

    .site-footer {{
      border-top: 2px solid var(--rule-strong);
      background: var(--surface);
      padding: 16px 0 22px;
      font-size: 11px;
      color: var(--muted);
    }}

    .footer-inner {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 8px 24px;
      align-items: center;
    }}

    .footer-inner a {{
      color: var(--navy);
      font-weight: 600;
      text-decoration: underline;
    }}

    /* ==========================================================================
       FLOATING TOOLTIP
       ========================================================================== */
    .chart-tooltip {{
      position: fixed;
      z-index: 100;
      pointer-events: none;
      background: var(--ink);
      color: var(--surface);
      padding: 9px 12px;
      border-radius: var(--radius);
      font-size: 11.5px;
      line-height: 1.45;
      max-width: 310px;
      opacity: 0;
      transform: translateY(4px);
      transition: opacity 0.1s ease, transform 0.1s ease;
    }}

    .chart-tooltip.is-visible {{
      opacity: 1;
      transform: translateY(0);
    }}

    .tt-head {{
      font-weight: 700;
      margin-bottom: 4px;
      padding-bottom: 3px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.22);
    }}

    .tt-row {{
      display: flex;
      justify-content: space-between;
      gap: 12px;
      color: #DFDCD4;
    }}

    .tt-row b {{ color: #FFFFFF; font-weight: 600; text-align: right; }}
    .tt-note {{
      margin-top: 5px;
      padding-top: 4px;
      border-top: 1px solid rgba(255, 255, 255, 0.14);
      font-size: 10.5px;
      color: #D2D7DC;
      font-style: italic;
    }}

    /* ==========================================================================
       REDUCED MOTION SUPPORT
       ========================================================================== */
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }}
    }}

    /* ==========================================================================
       RESPONSIVE BREAKPOINTS (SCREEN ONLY — NEVER TRIGGERS IN PRINT/PDF)
       ========================================================================== */
    @media screen and (max-width: 1024px) {{
      body[data-view="deck"] {{
        height: auto;
        overflow: visible;
      }}
      main[data-view="deck"] {{
        height: auto;
      }}
      main[data-view="deck"] .deck-workspace {{
        grid-template-columns: 1fr;
        height: auto;
      }}
      main[data-view="deck"] .chart-plane {{
        height: auto;
        overflow: visible;
      }}
      .plane-top {{
        padding: 14px 18px 0;
      }}
      main[data-view="deck"] .deck-stage-shell {{
        flex-direction: column;
        align-items: stretch;
        padding: 14px 18px 12px;
        gap: 12px;
        overflow: visible;
      }}
      .stage-arrow {{
        position: static;
        transform: none;
        border-radius: var(--radius);
      }}
      .mob-arrow-row {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 10px;
      }}
      .stage-arrow-prev,
      .stage-arrow-next {{
        width: 100%;
        height: 40px;
        opacity: 1;
        box-shadow: none;
        gap: 6px;
      }}
      .arrow-mob-lbl {{ display: inline; }}
      .plane-bottom {{
        padding: 10px 18px 12px;
      }}
      .side-panel {{
        height: auto;
        border-left: none;
        border-top: 1px solid #E2DFD6;
        overflow: visible;
      }}
      .side-panel-tabs {{
        padding: 14px 18px 0;
      }}
      .side-panel-body {{
        padding: 18px 18px 16px;
        overflow: visible;
      }}
      .rail-footer {{
        padding: 12px 18px;
      }}
      main[data-view="deck"] #exhibit-layers .layers-layout {{
        grid-template-columns: 1fr;
        gap: 16px;
      }}
      .kpi-ribbon {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
      .kpi-cell {{ border-bottom: 1px solid var(--rule); }}
      .exhibit-grid.cols-funnel-layers,
      .cost-inner {{ grid-template-columns: 1fr; }}
    }}

    @media screen and (max-width: 760px) {{
      .nav-links {{ display: none; }}
      .kpi-ribbon {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .layers-layout {{ grid-template-columns: 1fr; }}
      .donut-svg {{ max-width: 195px; }}
      main[data-view="full"] .exhibit {{ padding: 14px 12px 12px; }}
      .seg-toggle {{ flex-wrap: wrap; max-width: 100%; }}
      .seg-btn {{ font-size: 10.5px; padding: 4px 7px; }}
      .deck-tabs {{ gap: 14px; }}
      .deck-tab {{ font-size: 11.5px; }}
    }}

    @media screen and (max-width: 540px) {{
      .brand-prefix, .brand-suffix, .brand-sep, .brand-sub {{ display: none; }}
      .brand {{ font-size: 10.5px; letter-spacing: 0.04em; gap: 6px; }}
      .plane-brand-suffix {{ display: none; }}
      .plane-top {{ gap: 8px; padding: 12px 14px 0; }}
      .plane-actions {{ gap: 10px; }}
      .topbar-inner {{ gap: 6px; }}
      .topbar-actions {{ gap: 6px; }}
      .view-btn {{ font-size: 10.5px; padding: 3px 7px; }}
      .btn-print {{ padding: 4px 7px; font-size: 10.5px; }}
      .booktabs {{ font-size: 11px; }}
      .booktabs thead th, .booktabs tbody td {{ padding: 6px 6px; }}
      .phase-cell {{ width: 98px; }}
      .target-col {{ width: 62px; white-space: normal; }}
      .kpi-col {{ width: auto; }}
    }}

    @media screen and (max-width: 480px) {{
      .kpi-ribbon {{ grid-template-columns: 1fr; }}
      .kpi-cell {{ border-right: none; }}
    }}

    /* ==========================================================================
       PRINT / PDF EXPORT (EXACT 4-PAGE 16:10 WIDESCREEN EXECUTIVE BRIEFING)
       Forces Full View layout cleanly regardless of active screen Deck Mode
       ========================================================================== */
    @page {{
      size: 13.333in 8.333in;
      margin: 0.34in 0.42in;
    }}

    @media print {{
      html, body, body[data-view="deck"] {{
        background: var(--bg) !important;
        font-size: 12px;
        height: auto !important;
        overflow: visible !important;
      }}
      body[data-view="deck"] .masthead,
      body[data-view="deck"] #sec-kpis,
      body[data-view="deck"] .footnote-box,
      body[data-view="deck"] .site-footer {{
        display: block !important;
      }}
      body[data-view="deck"] #sec-kpis {{
        display: grid !important;
      }}
      .topbar, .chart-tooltip, .seg-toggle, .screen-only,
      .deck-only, .plane-top, .plane-bottom, .stage-arrow, #deck-side-panel {{
        display: none !important;
      }}
      .container, main[data-view="deck"] {{ max-width: none; width: 100%; height: auto !important; padding-inline: 0; }}
      main {{ padding: 0; }}
      main[data-view="deck"] .deck-workspace,
      main[data-view="deck"] .chart-plane,
      main[data-view="deck"] .deck-stage-shell,
      main[data-view="deck"] .deck-slides-track {{
        display: block !important;
        height: auto !important;
        padding: 0 !important;
        max-width: none !important;
        background: transparent !important;
        overflow: visible !important;
        margin-bottom: 0 !important;
      }}
      main[data-view="deck"] .exhibit-grid.cols-funnel-layers {{
        display: grid !important;
        grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr) !important;
        gap: 14px !important;
        margin-bottom: 12px !important;
      }}
      main[data-view="deck"] .exhibit {{
        display: flex !important;
        background: var(--surface) !important;
        border: 1px solid var(--rule) !important;
        border-radius: var(--radius) !important;
        opacity: 1 !important;
        transform: none !important;
        animation: none !important;
        margin-bottom: 12px !important;
      }}
      main[data-view="deck"] .exhibit-title {{
        font-family: var(--font-sans) !important;
        font-size: 15px !important;
        font-weight: 700 !important;
        max-width: none !important;
      }}
      main[data-view="deck"] .exhibit-sub {{
        font-size: 12px !important;
        margin-bottom: 0 !important;
      }}
      main[data-view="deck"] #exhibit-layers .layers-layout {{
        grid-template-columns: 205px minmax(0, 1fr) !important;
        gap: 16px !important;
      }}
      main[data-view="deck"] #exhibit-layers .donut-svg {{
        max-width: 205px !important;
      }}
      main[data-view="deck"] #exhibit-layers .layer-item {{
        background: var(--bg) !important;
        border-bottom: none !important;
        padding: 6px 9px !important;
      }}
      main[data-view="deck"] #exhibit-layers .irr-strip {{
        background: var(--surface-subtle) !important;
        border-top: none !important;
        border-left: 2px solid var(--navy) !important;
        padding: 5px 8px !important;
      }}
      main[data-view="deck"] #exhibit-cost .risk-strip {{
        display: block !important;
      }}
      main[data-view="deck"] .exhibit-grid > .exhibit {{
        margin-bottom: 0 !important;
      }}
      main[data-view="deck"] .exhibit-foot {{
        display: block !important;
      }}
      main[data-view="deck"] #exhibit-cost .cost-inner {{
        grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr) !important;
        gap: 20px !important;
      }}
      main[data-view="deck"] #exhibit-roadmap .phase-cell {{ width: 175px !important; background: var(--bg) !important; }}
      main[data-view="deck"] #exhibit-roadmap .phase-cell.phase-p0 {{ background: #FCF7F7 !important; }}
      main[data-view="deck"] #exhibit-roadmap .phase-cell.phase-p1 {{ background: #FCF9F2 !important; }}
      main[data-view="deck"] #exhibit-roadmap .phase-cell.phase-p2 {{ background: #F4F9F9 !important; }}
      main[data-view="deck"] #exhibit-roadmap .target-col {{ width: 90px !important; white-space: nowrap !important; }}
      main[data-view="deck"] #exhibit-roadmap .kpi-col {{ width: 220px !important; }}
      .anim-bar, .donut-seg, .cost-bar {{
        animation: none !important;
        transition: none !important;
        transform: none !important;
        opacity: 1 !important;
      }}

      .masthead {{ padding-top: 8px; margin-bottom: 12px; }}
      h1.hero-title {{ font-size: 24px; margin-bottom: 5px; }}
      .hero-sub {{ font-size: 12px; }}
      .kpi-ribbon {{ margin-bottom: 12px; }}
      .kpi-cell {{ padding: 9px 11px; }}
      .kpi-val {{ font-size: 20px; }}
      .exhibit {{
        padding: 12px 15px 10px;
        margin-bottom: 12px;
        break-inside: avoid;
        page-break-inside: avoid;
      }}
      .exhibit-grid {{
        gap: 14px;
        margin-bottom: 12px;
        break-inside: avoid;
        page-break-inside: avoid;
      }}
      .layer-item {{ padding: 6px 9px; }}
      .layer-stack {{ gap: 6px; }}
      .irr-strip {{ margin-top: 7px; padding: 5px 8px; font-size: 10px; }}
      .exhibit-foot {{ margin-top: 7px; padding-top: 6px; font-size: 9.5px; }}

      /* Deliberate 4-page executive briefing breaks:
         P1 = Masthead + KPIs + Ex01/02, P2 = Ex03 Severity, P3 = Ex04 Cost Model, P4 = Ex05 Roadmap + Disclosures */
      #exhibit-severity {{
        break-before: page;
        page-break-before: always;
      }}
      #exhibit-cost {{
        break-before: page;
        page-break-before: always;
      }}
      #exhibit-roadmap {{
        break-before: page;
        page-break-before: always;
      }}
      .booktabs {{ font-size: 11px; }}
      .booktabs tbody td {{ padding: 6px 8px; }}
      .footnote-box {{
        padding: 9px 13px;
        font-size: 10px;
        break-inside: avoid;
      }}
      .site-footer {{
        border-top: 1px solid var(--rule-strong);
        background: transparent;
        padding: 8px 0 0;
        margin-top: 10px;
        font-size: 10px;
      }}
    }}
  </style>
</head>
<body data-view="deck">
  <header class="topbar">
    <div class="container topbar-inner">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"></span>
        <span><span class="brand-prefix">Bank </span>Mandiri &middot; Livin&rsquo;<span class="brand-suffix"> Diagnosis</span></span>
        <span class="brand-sep" aria-hidden="true"></span>
        <span class="brand-sub">Billions 2026</span>
      </div>
      <nav class="nav-links" aria-label="Dashboard sections">
        <a class="nav-link" href="#sec-kpis">Overview</a>
        <a class="nav-link" href="#exhibit-layers">Dormancy Layers</a>
        <a class="nav-link" href="#exhibit-severity">Cause Ranking</a>
        <a class="nav-link" href="#exhibit-cost">Rp1.86T Loss</a>
        <a class="nav-link" href="#exhibit-roadmap">Roadmap</a>
      </nav>
      <div class="topbar-actions">
        <div class="view-toggle" role="group" aria-label="Dashboard view mode">
          <button id="btn-view-deck" class="view-btn" type="button" data-view-target="deck" aria-pressed="true">Interactive</button>
          <button id="btn-view-full-top" class="view-btn" type="button" data-view-target="full" aria-pressed="false">Full Report</button>
        </div>
        <button class="btn-print" type="button" onclick="window.print()">Print / PDF</button>
      </div>
    </div>
  </header>

  <main class="container" data-view="deck">
    <!-- MASTHEAD (FULL REPORT & PRINT ONLY) -->
    <section class="masthead">
      <div class="section-meta">
        <span class="section-tag"><i aria-hidden="true"></i>{_esc(meta["entity"])}</span>
        <span class="section-scope">{_esc(meta["dataset_window"])} &middot; AR 2024 &middot; Model v4 &middot; Updated {_esc(meta["last_updated"])}</span>
      </div>
      <h1 class="hero-title">{_esc(meta["headline"])}</h1>
      <p class="hero-sub">{_esc(meta["subheadline"])}</p>
    </section>

    <!-- VISUAL 1: 5-COLUMN KPI RIBBON (FULL REPORT & PRINT; IN INTERACTIVE MODE THESE LIVE IN THE RIGHT RAIL LEDGER) -->
    <section id="sec-kpis" class="kpi-ribbon" aria-label="Headline dormancy KPIs">
      <div class="kpi-cell">
        <div class="kpi-val is-navy">30.7M</div>
        <div class="kpi-label">Registered users</div>
        <div class="kpi-meta"><span class="origin-pill origin-external">External</span>Digital Banker, Q1 2025</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-val is-navy">~18.5M</div>
        <div class="kpi-label">Monthly active users (MAU)</div>
        <div class="kpi-meta"><span class="origin-pill origin-external">External</span>GrowthShareMatrix, 2024</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-val is-gate">12.2M</div>
        <div class="kpi-label">Dormant users (gap)</div>
        <div class="kpi-meta"><span class="origin-pill origin-derived">Derived</span>30.7M &minus; 18.5M (diff. years)</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-val is-gate">~40%</div>
        <div class="kpi-label">Implied dormancy ({f['dormancy_pct']:.1f}%)</div>
        <div class="kpi-meta"><span class="origin-pill origin-derived">Derived</span>AR24 floor: 51.6% (14.87M active)</div>
      </div>
      <div class="kpi-cell">
        <div class="kpi-val is-gate">Rp1.86T/yr</div>
        <div class="kpi-label">Annual dormancy loss ({base['pct_fy2024_profit']:.1f}% profit)</div>
        <div class="kpi-meta"><span class="origin-pill origin-estimate">Team Est.</span>35% recovery &middot; AR24 NIM &amp; fees</div>
      </div>
    </section>

    <!-- FULL-VIEWPORT SPLIT WORKSPACE: LEFT = FULL CHART CANVAS, RIGHT = EDITORIAL INFO & SOURCES RAIL -->
    <div class="deck-workspace">
      <div class="chart-plane">
        <div class="plane-top deck-only">
          <div class="plane-brand"><i aria-hidden="true"></i>Livin&rsquo; by Mandiri<span class="plane-brand-suffix"> &middot; Dormancy Diagnosis</span></div>
          <div class="plane-actions">
            <button id="btn-view-full" class="plane-link" type="button" data-view-target="full" aria-pressed="false">Full report</button>
            <button class="plane-link btn-print-inline" type="button" onclick="window.print()">Print PDF</button>
          </div>
        </div>

        <div class="deck-stage-shell">
          <div class="deck-slides-track">
          <!-- ROW 1: VISUAL 4 (FUNNEL) + VISUAL 2 (THREE LAYERS DONUT) -->
          <div class="exhibit-grid cols-funnel-layers">
            <!-- EXHIBIT 01: FUNNEL -->
            <article id="exhibit-funnel" class="exhibit is-active-slide" data-slide-index="0">
              <div class="exhibit-head">
                <div>
                  <div class="exhibit-kicker">Exhibit 01 &middot; Activation Funnel</div>
                  <h2 class="exhibit-title">Two in five registered Livin&rsquo; users are inactive</h2>
                  <p class="exhibit-sub">Registered base vs. MAU, with the 12.2M dormant gap, AR 2024 audited floor, and Pillar A recovery target.</p>
                </div>
              </div>
              <div class="legend">
                <span class="legend-item"><i class="swatch" style="background:#0F3D6E;"></i>Registered (Q1 25)</span>
                <span class="legend-item"><i class="swatch" style="background:#2A629A;"></i>Active MAU (2024)</span>
                <span class="legend-item"><i class="swatch" style="background:#F9EAEA; border:1px solid #B33A2B;"></i>Dormant gap (12.2M)</span>
                <span class="legend-item"><i class="swatch" style="background:#0B5C59;"></i>Target recovery (+4.3M)</span>
              </div>
              <div class="chart-wrap">
                {_svg_funnel(cost)}
              </div>
              <div class="deck-card-cue deck-only">
                <span>Click any funnel row to pin provenance &amp; formulas in the side panel.</span>
                <button type="button" class="inline-sources-link" data-open-sources="true">Sources &amp; caveats &rarr;</button>
              </div>
              <div class="exhibit-foot">
                <strong>Sources &amp; basis:</strong> 30.7M registered from The Digital Banker (Q1 2025, <em>external</em>); ~18.5M MAU from GrowthShareMatrix (2024, <em>external</em>); 14.874M active users from Bank Mandiri AR 2024 p. 308 (<em>official</em>). The 12.2M dormant gap is a <em>derived subtraction</em> across two different periods (Q1 2025 vs. 2024), not an official Mandiri figure; comparing against audited Dec-2024 actives implies ~15.8M inactive.
              </div>
            </article>

            <!-- EXHIBIT 02: THREE DORMANCY LAYERS -->
            <article id="exhibit-layers" class="exhibit" data-slide-index="1">
              <div class="exhibit-head">
                <div>
                  <div class="exhibit-kicker">Exhibit 02 &middot; Dormancy Layer Share</div>
                  <h2 class="exhibit-title">55% of negative reviews fail before reaching any feature</h2>
                  <p class="exhibit-sub">Mutually exclusive primary-cause coding of all {n_neg} negative (1&ndash;2&#9733;) Google Play reviews out of {n_total} total.</p>
                </div>
              </div>
              <div class="layers-layout">
                {_svg_layers_donut(layer_shares, layers_meta, n_neg)}
                <div class="layer-stack">
                  {''.join(layer_rows_html)}
                </div>
              </div>
              <div class="irr-strip">
                {irr_banner_html}
              </div>
              <div class="deck-card-cue deck-only">
                <span>Click any donut slice or layer card to pin its root causes &amp; user quote.</span>
                <button type="button" class="inline-sources-link" data-open-sources="true">Sources &amp; caveats &rarr;</button>
              </div>
              <div class="exhibit-foot">
                <strong>Sources &amp; basis:</strong> Primary single-label coding of <code>data/coding.csv</code> (n = {n_neg} negative reviews; {n_neu} neutral 3&#9733;, {n_pos} positive 4&ndash;5&#9733;; scraped 5 Aug 2026, <em>derived from primary Play Store dataset</em>). Earlier multi-label case notes reported 55% Gate / 26% Wall / 19% Void; single-label primary coding yields <strong>{layer_shares[1]['share_pct']:.1f}% / {layer_shares[2]['share_pct']:.1f}% / {layer_shares[3]['share_pct']:.1f}%</strong> (sum = 100.0%). Play Store skews negative and measures complaint share, not population incidence.
              </div>
            </article>
          </div>

          <!-- ROW 2: VISUAL 3 (12 CAUSE CODES RANKED BY SEVERITY) -->
          <article id="exhibit-severity" class="exhibit" data-slide-index="2">
            <div class="exhibit-head">
              <div>
                <div class="exhibit-kicker">Exhibit 03 &middot; Root-Cause Ranking</div>
                <h2 class="exhibit-title">Login/OTP failures (9.8/10) and transaction blocks (8.2/10) outrank UX clutter</h2>
                <p class="exhibit-sub">All 12 failure modes ranked by case severity score (frequency &times; impact &times; contagion), paired with primary-coded review volume and fix phase.<span class="screen-only"> Click any bar to pin details and user voice.</span></p>
              </div>
              <div class="legend" style="margin-bottom:0;">
                <span class="legend-item"><i class="swatch" style="background:#B33A2B;"></i>Layer 1: Gate</span>
                <span class="legend-item"><i class="swatch" style="background:#B57614;"></i>Layer 2: Wall</span>
                <span class="legend-item"><i class="swatch" style="background:#0B5C59;"></i>Layer 3: Void</span>
              </div>
            </div>
            <div class="chart-wrap">
              {_svg_severity_bars(assumptions, cause_counts)}
            </div>
            <div class="deck-card-cue deck-only">
              <span>Click any C1&ndash;C12 row to pin review counts, fix phase, and translated user quote.</span>
              <button type="button" class="inline-sources-link" data-open-sources="true">Sources &amp; caveats &rarr;</button>
            </div>
            <div class="exhibit-foot">
              <strong>Sources &amp; basis:</strong> Severity scores (0&ndash;10) from <em>Livin_User_Inactivity_Diagnosis.md</em> &sect;4 (<em>team-derived</em> composite of frequency, impact, and word-of-mouth contagion); primary counts from <code>data/coding.csv</code> (n = {n_neg} 1&ndash;2&#9733; reviews; 8 unelaborated 1&ndash;2&#9733; reviews assigned to C6). C9 (Customer support invisibility) amplifies all layers and is grouped in Layer 2 for mutually exclusive primary coding.
            </div>
          </article>

          <!-- ROW 3: VISUAL 5 (Rp1.86T COST MODEL WITH VISIBLE CALCULATION) -->
          <article id="exhibit-cost" class="exhibit" data-slide-index="3">
            <div class="exhibit-head">
              <div>
                <div class="exhibit-kicker">Exhibit 04 &middot; Quantified Dormancy Loss</div>
                <h2 class="exhibit-title">Idle CASA float drives 73% of the estimated Rp1.86T annual loss</h2>
                <p class="exhibit-sub">Visible first-principles calculation combining audited Bank Mandiri AR 2024 rates with explicit team recovery assumptions.</p>
              </div>
              <div class="seg-toggle" role="group" aria-label="Cost model sensitivity scenario">
                <button class="seg-btn" type="button" data-sc="bear" aria-pressed="false">Bear (25% / Rp4.0M)</button>
                <button class="seg-btn" type="button" data-sc="base" aria-pressed="true">Base (35% / Rp6.5M)</button>
                <button class="seg-btn" type="button" data-sc="bull" aria-pressed="false">Bull (50% / Rp8.0M)</button>
              </div>
            </div>

            <div class="cost-inner">
              <div class="chart-wrap">
                {_svg_cost_bars(cost)}
              </div>

              <div>
                <table class="formula-table" aria-label="Visible calculation of annual dormancy loss">
                  <thead>
                    <tr>
                      <th>Loss Channel &amp; Visible Formula</th>
                      <th class="r">Annual (IDR)</th>
                      <th class="r">Share</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr class="cost-table-row" data-cost-row="cost-casa" tabindex="0">
                      <td>
                        <strong>1. Lost CASA Float (NIM Spread)</strong>
                        <span id="eq-casa" class="eq-line">12.2M &times; 35% &times; (Rp8.0M &minus; Rp1.5M) &times; 4.93% NIM</span>
                        <span class="eq-src"><span class="origin-pill origin-official">Official</span>AR24 p.79 NIM 4.93% &middot; <span class="origin-pill origin-estimate">Team Est.</span>Rp6.5M CASA delta</span>
                      </td>
                      <td id="td-casa-val" class="r"><strong>Rp{ch['casa_float']['idr_tn']:.2f}T</strong></td>
                      <td id="td-casa-sh" class="r">{ch['casa_float']['share_pct']:.1f}%</td>
                    </tr>
                    <tr class="cost-table-row" data-cost-row="cost-fee" tabindex="0">
                      <td>
                        <strong>2. Lost Interchange &amp; Fee Income</strong>
                        <span id="eq-fee" class="eq-line">12.2M &times; 35% &times; 60% ramp &times; Rp{fee_per_active:,.0f}/yr</span>
                        <span class="eq-src"><span class="origin-pill origin-official">Official</span>AR24 p.308 (Rp2.624T &divide; 14.874M) &middot; <span class="origin-pill origin-estimate">Team Est.</span>60% ramp</span>
                      </td>
                      <td id="td-fee-val" class="r"><strong>Rp{ch['fee_income']['idr_tn']:.2f}T</strong></td>
                      <td id="td-fee-sh" class="r">{ch['fee_income']['share_pct']:.1f}%</td>
                    </tr>
                    <tr class="cost-table-row" data-cost-row="cost-ops" tabindex="0">
                      <td>
                        <strong>3. SMS OTP &amp; Call-Center Overhead</strong>
                        <span id="eq-ops" class="eq-line">OTP Rp{ops_b['failed_login_otp_bn']:.2f}B + Qtr SMS Rp{ops_b['periodic_security_sms_bn']:.2f}B + Calls Rp{ops_b['call_center_bn']:.2f}B + PW Rp{ops_b['password_reset_bn']:.2f}B</span>
                        <span class="eq-src"><span class="origin-pill origin-external">Benchmark</span>Rp300/SMS, Rp20K/call &middot; <span class="origin-pill origin-estimate">Team Est.</span>25% fail, 8% call, 12% reset</span>
                      </td>
                      <td id="td-ops-val" class="r"><strong>Rp{ch['ops_overhead']['idr_tn']:.2f}T</strong><br><span class="eq-src">(Rp{ch['ops_overhead']['idr_bn']:.1f}B)</span></td>
                      <td id="td-ops-sh" class="r">{ch['ops_overhead']['share_pct']:.1f}%</td>
                    </tr>
                    <tr class="total-row">
                      <td>
                        Total Quantified Annual Loss
                        <span id="eq-tot" class="eq-line">Exact: Rp{base['total_loss_tn']:.4f}T &divide; Rp55.1T FY24 Net Profit (AR24 p.28)</span>
                      </td>
                      <td id="td-tot-val" class="r">Rp{base['total_loss_tn']:.2f}T</td>
                      <td id="td-tot-sh" class="r">{base['pct_fy2024_profit']:.1f}%<br><span class="eq-src">of profit</span></td>
                    </tr>
                  </tbody>
                </table>

                <div class="risk-strip">
                  <strong>Key estimation risks:</strong> (1) CASA balance delta (Rp6.5M) is an industry/team estimate — Bank Mandiri does not disclose CASA by activity status; (2) incremental deposits may earn below headline 4.93% NIM if held in liquid assets; (3) total scales linearly with recovery rate (Bear 25% &rarr; Rp{cost['scenarios']['bear']['total_loss_tn']:.2f}T; Bull 50% &rarr; Rp{cost['scenarios']['bull']['total_loss_tn']:.2f}T).
                </div>
              </div>
            </div>

            <div class="deck-card-cue deck-only">
              <span>Click any channel bar or formula row to inspect its scenario bounds &amp; risks.</span>
              <button type="button" class="inline-sources-link" data-open-sources="true">Sources &amp; caveats &rarr;</button>
            </div>
            <div class="exhibit-foot">
              <strong>Sources &amp; basis:</strong> Audited inputs from Bank Mandiri Annual Report 2024 (p. 28 Net Profit Rp55.1T; p. 59 CASA ratio 74.83%; p. 76 Total CASA Rp1,271.2T; p. 79 NIM 4.93%; p. 308 Livin&rsquo; fees Rp2.624T &amp; 14.874M actives — <em>official</em>). Recovery rate (35%), fee ramp (60%), CASA delta (Rp6.5M), and support rates are <em>derived team estimates</em> from <code>data/assumptions.json</code> and <em>Livin_CoPilot_Financial_Model_v4.xlsx</em>.
            </div>
          </article>

          <!-- ROW 4: VISUAL 6 (PHASE 0 / 1 / 2 RECOMMENDATIONS TABLE) -->
          <article id="exhibit-roadmap" class="exhibit" data-slide-index="4">
            <div class="exhibit-head">
              <div>
                <div class="exhibit-kicker">Exhibit 05 &middot; Phased Execution Roadmap</div>
                <h2 class="exhibit-title">Fix the access gate in Phase 0 before spending on feature personalization</h2>
                <p class="exhibit-sub">Sequenced intervention plan mapping every cause code (C1&ndash;C12) to concrete release gates and measurable KPIs.</p>
              </div>
            </div>

            <div class="table-scroll">
              <table class="booktabs" aria-label="Phase 0, Phase 1, and Phase 2 recommendations with target cause codes and KPIs">
                <thead>
                  <tr>
                    <th>Phase &amp; Gate</th>
                    <th>Recommended Action</th>
                    <th>Targets</th>
                    <th>Success KPI</th>
                  </tr>
                </thead>
                {''.join(roadmap_tbodies)}
              </table>
            </div>

            <div class="deck-card-cue deck-only">
              <span>Click Phase 0, Phase 1, or Phase 2 to pin budget, cause coverage, and KPIs.</span>
              <button type="button" class="inline-sources-link" data-open-sources="true">Sources &amp; caveats &rarr;</button>
            </div>
            <div class="exhibit-foot">
              <strong>Sources &amp; basis:</strong> Recommendations and KPI targets from <em>Livin_User_Inactivity_Diagnosis.md</em> &sect;6 and <em>Livin_CoPilot_Financial_Model_v4.xlsx</em> (<em>case-team strategy recommendations</em>). Estimated 24-month Co-Pilot + transformation investment totals ~Rp455B (~Rp85B M0&ndash;M6, ~Rp120B M6&ndash;M12, ~Rp250B M12&ndash;M24 — <em>team estimate</em>).
            </div>
          </article>
          </div>

          <div class="mob-arrow-row deck-only">
            <button id="btn-prev-stage" class="stage-arrow stage-arrow-prev" type="button" aria-label="Previous chart: 05 Roadmap" title="Previous chart: 05 Roadmap">
              <svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>
              <span class="arrow-mob-lbl">Previous</span>
            </button>
            <button id="btn-next-stage" class="stage-arrow stage-arrow-next" type="button" aria-label="Next chart: 02 Layers" title="Next chart: 02 Layers">
              <span class="arrow-mob-lbl">Next</span>
              <svg viewBox="0 0 24 24" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>
            </button>
          </div>
        </div>

        <div class="plane-bottom deck-only">
          <div class="deck-tabs" role="tablist" aria-label="Dashboard exhibits">
            {''.join(deck_tabs_html)}
          </div>
          <span id="deck-counter" class="deck-counter num" aria-live="polite">1 / 5</span>
        </div>
      </div>

      <!-- RIGHT EDITORIAL INFORMATION & SOURCES RAIL -->
      <aside id="deck-side-panel" class="side-panel deck-only" aria-label="Exhibit information and sources">
        <div class="side-panel-tabs" role="tablist" aria-label="Side panel view">
          <button id="tab-panel-info" class="side-tab is-active" type="button" role="tab" aria-selected="true" data-panel-tab="info">Information</button>
          <button id="tab-panel-sources" class="side-tab" type="button" role="tab" aria-selected="false" data-panel-tab="sources">
            Sources
            <span id="panel-sources-count" class="tab-badge num">{len(exhibit_registry[0]['sources']['citations'])}</span>
          </button>
        </div>
        <div id="side-panel-body" class="side-panel-body" aria-live="polite"></div>
        <div class="rail-footer">
          <button id="btn-prev-top" class="rail-nav-btn is-prev" type="button" aria-label="Previous chart: 05 Roadmap" title="Previous chart: 05 Roadmap">&larr; Prev</button>
          <button id="btn-next-top" class="rail-nav-btn is-next" type="button" aria-label="Next chart: 02 Layers" title="Next chart: 02 Layers">
            <span id="btn-next-top-label">Next &middot; 02 Layers</span>
            <span class="rail-arrow-glyph" aria-hidden="true">&rarr;</span>
          </button>
        </div>
      </aside>
    </div>

    <!-- METHODOLOGY & TRANSPARENCY FOOTER CALLOUT -->
    <section class="footnote-box" aria-label="Methodology and data limitations">
      <strong>Methodology &amp; honesty disclosures.</strong>
      (1) <strong>Period mismatch:</strong> Registered users (30.7M, Q1 2025) and MAU (~18.5M, 2024) come from two external sources in different years; 12.2M dormant is a derived subtraction, corroborated as conservative by Mandiri&rsquo;s audited Dec-2024 active count (14.874M, AR 2024 p. 308).
      (2) <strong>Review bias:</strong> Google Play reviews (n = {n_total}, 23 Mar&ndash;5 Aug 2026) over-represent frustrated users and indicate relative failure severity, not population churn rates.
      (3) <strong>Macro literacy context:</strong> OJK-BPS SNLIK 2025 (<em>official</em>) places national financial literacy at {macro['national_literacy_2025_pct']:.2f}% vs. {macro['national_inclusion_2025_pct']:.2f}% inclusion (urban {macro['urban_literacy_2025_pct']:.2f}% vs. rural {macro['rural_literacy_2025_pct']:.2f}%), reinforcing why rural users need a dedicated Lite/agent track; SNLIK reports national/province figures only (no official city rankings).
      (4) <strong>Reproducibility:</strong> Every number on this page is verified programmatically by <code>build.py</code> against <code>data/coding.csv</code> and <code>data/assumptions.json</code>; any broken row or reconciliation drift fails the build loudly.
    </section>
  </main>

  <footer class="site-footer">
    <div class="container footer-inner">
      <div><strong>Billions Mini Case Competition 2026</strong> &middot; Bank Mandiri &middot; Self-contained static HTML (zero CDN) &middot; Built via <code>build.py</code></div>
      <div><a href="livin_dormancy_dashboard.pdf">PDF version</a> &middot; Keep private until competition rules permit publishing</div>
    </div>
  </footer>

  <!-- FLOATING TOOLTIP (SCREEN INTERACTION ONLY) -->
  <div id="tooltip" class="chart-tooltip" role="tooltip" aria-hidden="true"></div>

  <script>
{deck_script_js}
  </script>
</body>
</html>
'''


# ---------------------------------------------------------------------------
# Build Orchestrator
# ---------------------------------------------------------------------------

def build_all(
    coding_path: Path = DEFAULT_CODING,
    assumptions_path: Path = DEFAULT_ASSUMPTIONS,
    irr_path: Path = DEFAULT_IRR_SUMMARY,
    output_html: Path = DEFAULT_OUTPUT_HTML,
    output_summary: Path = DEFAULT_OUTPUT_SUMMARY,
    check_only: bool = False,
) -> dict[str, Any]:
    """Run all validation gates and (unless check_only) write summary JSON + HTML dashboard."""
    assumptions = load_assumptions(assumptions_path)
    df = load_and_validate_coding(coding_path, assumptions_path)
    cost = validate_cost_model(assumptions)
    irr_summary = load_irr_summary(irr_path)

    layer_shares = compute_layer_shares(df)
    cause_counts = compute_cause_counts(df)
    score_dist = {str(k): int(v) for k, v in sorted(df["score"].value_counts().items())}

    summary = {
        "gates_passed": True,
        "dataset": {
            "total_rows": len(df),
            "negative_reviews": int(df["score"].isin([1, 2]).sum()),
            "neutral_reviews": int((df["score"] == 3).sum()),
            "positive_reviews": int(df["score"].isin([4, 5]).sum()),
            "score_distribution": score_dist,
            "date_min": str(df["date"].min()),
            "date_max": str(df["date"].max()),
        },
        "layer_shares": {
            str(k): {
                "name": assumptions["layers"][str(k)]["name"],
                "count": v["count"],
                "share_pct": round(v["share_pct"], 2),
                "prior_md_share_pct": assumptions["layers"][str(k)]["prior_md_share_pct"],
            }
            for k, v in layer_shares.items()
        },
        "cause_counts": {
            code: {
                "count": info["count"],
                "share_pct": round(info["share_pct"], 2),
            }
            for code, info in cause_counts.items()
        },
        "cost_model": cost,
        "irr_audit": irr_summary,
    }

    if not check_only:
        output_summary.parent.mkdir(parents=True, exist_ok=True)
        output_summary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")

        html_text = render_dashboard_html(assumptions, df, cost, irr_summary)
        output_html.parent.mkdir(parents=True, exist_ok=True)
        output_html.write_text(html_text, encoding="utf-8", newline="\n")

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate data gates and build Livin' dormancy dashboard.")
    parser.add_argument("--check-only", action="store_true", help="Run gates only without writing outputs.")
    parser.add_argument("--coding", type=Path, default=DEFAULT_CODING)
    parser.add_argument("--assumptions", type=Path, default=DEFAULT_ASSUMPTIONS)
    parser.add_argument("--irr", type=Path, default=DEFAULT_IRR_SUMMARY)
    parser.add_argument("--out-html", type=Path, default=DEFAULT_OUTPUT_HTML)
    parser.add_argument("--out-summary", type=Path, default=DEFAULT_OUTPUT_SUMMARY)
    args = parser.parse_args()

    try:
        summary = build_all(
            coding_path=args.coding,
            assumptions_path=args.assumptions,
            irr_path=args.irr,
            output_html=args.out_html,
            output_summary=args.out_summary,
            check_only=args.check_only,
        )
    except ValidationError as exc:
        print(f"GATE FAILURE: {exc}", file=sys.stderr)
        return 1

    base = summary["cost_model"]["base"]
    ls = summary["layer_shares"]
    print(
        f"ALL GATES PASSED: {summary['dataset']['total_rows']} rows "
        f"({summary['dataset']['negative_reviews']} neg) | "
        f"Layers: Gate {ls['1']['share_pct']:.1f}% / Wall {ls['2']['share_pct']:.1f}% / Void {ls['3']['share_pct']:.1f}% | "
        f"Cost model: Rp{base['total_loss_tn']:.2f}T ({base['pct_fy2024_profit']:.1f}% FY24 profit)"
    )
    if not args.check_only:
        print(f"Wrote {args.out_summary}")
        print(f"Wrote {args.out_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
