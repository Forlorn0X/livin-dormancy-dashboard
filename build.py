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
  <g class="hover-row" data-tip-title="Registered Base (Q1 2025)" data-tip-rows="Users|30.7M (100%)|Source|The Digital Banker Q1 2025|Origin|External research">
    <rect class="row-bg" x="0" y="18" width="600" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="37" text-anchor="end">Registered base</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="51" text-anchor="end">Q1 2025 · External</text>
    <rect x="{x0:.1f}" y="25" width="{w_reg:.1f}" height="28" fill="#0F3D6E" rx="1"/>
    <text class="svg-val" x="{x0 + w_reg + 8:.1f}" y="43" fill="#0F3D6E">30.7M</text>
  </g>

  <!-- Connector trapezoid from Registered to MAU + Dormant split -->
  <path d="M {x0 + w_mau:.1f} 53 L {x0 + w_mau:.1f} 85" stroke="#9EA6AE" stroke-width="1" stroke-dasharray="3 2"/>
  <path d="M {x0 + w_reg:.1f} 53 L {x0 + w_reg:.1f} 85" stroke="#B33A2B" stroke-width="1" stroke-dasharray="3 2"/>

  <!-- Row 2: Active MAU + Highlighted 12.2M Dormant Gap -->
  <g class="hover-row" data-tip-title="Active MAU vs. Dormant Gap" data-tip-rows="Active MAU (2024)|~18.5M ({active_pct:.1f}%)|Dormant Gap|12.2M ({dorm_pct:.1f}%)|Note|Derived subtraction across Q1 25 &amp; 2024">
    <rect class="row-bg" x="0" y="78" width="600" height="54" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="99" text-anchor="end">Active MAU vs. gap</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="113" text-anchor="end">2024 MAU · Derived gap</text>
    <rect x="{x0:.1f}" y="86" width="{w_mau:.1f}" height="32" fill="#2A629A" rx="1"/>
    <text x="{x0 + w_mau / 2:.1f}" y="106" text-anchor="middle" fill="#FFFFFF" font-size="11" font-weight="600">~18.5M MAU ({active_pct:.1f}%)</text>
    <!-- Highlighted Dormant Gap -->
    <rect x="{x0 + w_mau:.1f}" y="86" width="{w_dorm:.1f}" height="32" fill="url(#hatch-dormant)" stroke="#B33A2B" stroke-width="1.6"/>
    <text x="{x0 + w_mau + w_dorm / 2:.1f}" y="101" text-anchor="middle" fill="#9E2A1E" font-size="11" font-weight="700">12.2M DORMANT</text>
    <text x="{x0 + w_mau + w_dorm / 2:.1f}" y="114" text-anchor="middle" fill="#9E2A1E" font-size="9.5" font-weight="600">({dorm_pct:.1f}% gap)</text>
  </g>

  <!-- Row 3: Audited Floor Reference (AR 2024 p. 308) -->
  <g class="hover-row" data-tip-title="Audited Floor Check (AR 2024 p.308)" data-tip-rows="Active Users (Dec 24)|14.874M (Official)|Implied Gap|15.8M ({f['ar24_gap_pct']:.1f}%)|Meaning|Confirms 12.2M gap is conservative">
    <rect class="row-bg" x="0" y="146" width="600" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="165" text-anchor="end">AR 2024 audited floor</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="179" text-anchor="end">Dec 2024 · Official p.308</text>
    <rect x="{x0:.1f}" y="154" width="{w_ar24:.1f}" height="24" fill="#6F8AA6" rx="1"/>
    <text x="{x0 + w_ar24 / 2:.1f}" y="170" text-anchor="middle" fill="#FFFFFF" font-size="10.5" font-weight="600">14.87M active</text>
    <rect x="{x0 + w_ar24:.1f}" y="154" width="{w_ar24_gap:.1f}" height="24" fill="#F2F0EA" stroke="#B8B2A6" stroke-width="1" stroke-dasharray="3 2"/>
    <text class="svg-val-muted" x="{x0 + w_ar24 + w_ar24_gap / 2:.1f}" y="170" text-anchor="middle">~15.8M ceiling gap</text>
  </g>

  <!-- Subtle separator before target -->
  <line x1="12" y1="199" x2="588" y2="199" stroke="#DFDCD4" stroke-width="1" stroke-dasharray="2 3"/>

  <!-- Row 4: Pillar A Target After Phase-0 Access Fix -->
  <g class="hover-row" data-tip-title="Pillar A Target (35% Recovery)" data-tip-rows="Baseline MAU|18.5M|Reactivated (+35%)|+{react_m:.2f}M (+4.3M)|Target MAU|{target_m:.1f}M (74.2% active)|Origin|Team estimate (v4 model)">
    <rect class="row-bg" x="0" y="205" width="600" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="224" text-anchor="end">Post-fix target MAU</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="238" text-anchor="end">35% recovery · Team est.</text>
    <rect x="{x0:.1f}" y="213" width="{w_mau:.1f}" height="26" fill="#2A629A" rx="1"/>
    <rect x="{x0 + w_mau:.1f}" y="213" width="{w_react:.1f}" height="26" fill="#0B5C59" rx="1"/>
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
    """Visual 2: Donut Chart of the Three Dormancy Layers (Gate, Wall, Void)."""
    cx, cy = 116.0, 118.0
    r = 78.0
    circumference = 2.0 * math.pi * r
    stroke_w = 30.0

    # Order: Layer 1 (Gate), Layer 2 (Wall), Layer 3 (Void)
    segments = []
    offset_acc = 0.0
    for lyr in (1, 2, 3):
        meta = layers_meta[str(lyr)]
        share = layer_shares[lyr]["share_pct"]
        cnt = layer_shares[lyr]["count"]
        seg_len = (share / 100.0) * circumference
        # Small 1.8px visual gap between arcs for institutional crispness
        dash = max(0.0, seg_len - 2.0)
        dashoffset = -offset_acc
        segments.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{meta["color"]}" '
            f'stroke-width="{stroke_w}" stroke-dasharray="{dash:.2f} {circumference:.2f}" '
            f'stroke-dashoffset="{dashoffset:.2f}" transform="rotate(-90 {cx} {cy})" '
            f'class="donut-seg" '
            f'data-tip-title="{_esc_attr(meta["name"])}" '
            f'data-tip-rows="Primary Share|{share:.1f}% ({cnt} of {n_neg})|Meaning|{_esc_attr(meta["tagline"])}|Prior MD Ref|{meta["prior_md_share_pct"]}% (multi-label pass)"/>'
        )
        offset_acc += seg_len

    l1_pct = layer_shares[1]["share_pct"]
    return f'''<svg class="chart-svg donut-svg" viewBox="0 0 232 236" role="img" aria-label="Donut chart of three dormancy layers: Gate {l1_pct:.1f}%, Wall {layer_shares[2]['share_pct']:.1f}%, Void {layer_shares[3]['share_pct']:.1f}%">
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#F2F0EA" stroke-width="{stroke_w}"/>
  {''.join(segments)}
  <text x="{cx}" y="{cy - 8:.1f}" text-anchor="middle" fill="#B33A2B" font-size="26" font-weight="700">{l1_pct:.1f}%</text>
  <text x="{cx}" y="{cy + 11:.1f}" text-anchor="middle" fill="#14171A" font-size="11" font-weight="600">Layer 1: Gate</text>
  <text x="{cx}" y="{cy + 26:.1f}" text-anchor="middle" fill="#5C646C" font-size="10">n = {n_neg} neg. reviews</text>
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
    left_label_x = 246.0
    bar_x = 256.0
    bar_max_w = 454.0
    right_score_x = bar_x + bar_max_w + 12.0
    right_cnt_x = right_score_x + 54.0
    right_phase_x = 928.0
    svg_w = 980.0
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
            f'''  <g class="hover-row" data-tip-title="{_esc_attr(code + ' · ' + c['name'])}" data-tip-rows="{_esc_attr(tip_rows)}" data-tip-note="{_esc_attr(tip_note)}">
    <rect class="row-bg" x="0" y="{y:.1f}" width="{svg_w:.1f}" height="{row_h:.1f}" rx="2"/>
    <rect x="6" y="{y + 7:.1f}" width="32" height="16" rx="2" fill="{color}" fill-opacity="0.12"/>
    <text x="22" y="{y + 18.5:.1f}" text-anchor="middle" fill="{color}" font-size="10.5" font-weight="700" font-family="Cascadia Mono, Consolas, monospace">{code}</text>
    <text class="svg-ax-strong" x="46" y="{y + 18.5:.1f}" text-anchor="start">{_esc(c['name'])}</text>
    <rect x="{bar_x:.1f}" y="{y + 6.5:.1f}" width="{bw:.1f}" height="17" fill="{color}" rx="1.5"/>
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

    return f'''<svg id="cost-svg" class="chart-svg" viewBox="0 0 612 238" role="img" aria-label="Annual dormancy revenue loss breakdown totaling Rp1.86T: CASA float Rp1.37T, fee income Rp0.45T, SMS and call-center overhead Rp0.04T">
  <!-- Gridlines -->
  <line x1="{x0:.1f}" y1="18" x2="{x0:.1f}" y2="206" stroke="#14171A" stroke-width="1"/>
  <line x1="{x0 + bw(0.5):.1f}" y1="18" x2="{x0 + bw(0.5):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(1.0):.1f}" y1="18" x2="{x0 + bw(1.0):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(1.5):.1f}" y1="18" x2="{x0 + bw(1.5):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(2.0):.1f}" y1="18" x2="{x0 + bw(2.0):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>
  <line x1="{x0 + bw(2.5):.1f}" y1="18" x2="{x0 + bw(2.5):.1f}" y2="206" stroke="#ECE9E2" stroke-width="1"/>

  <!-- Bar 1: CASA Float -->
  <g class="hover-row" data-tip-title="Channel 1 · Lost CASA Float (NIM Spread)" data-tip-rows="Annual Loss|Rp1.37T (73.4% of total)|Formula|12.2M × 35% × Rp6.5M × 4.93% NIM|Origin|AR24 NIM (official) + CASA delta (team est.)">
    <rect class="row-bg" x="0" y="20" width="612" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="39" text-anchor="end">CASA float (NIM)</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="53" text-anchor="end">Idle deposit spread</text>
    <rect id="bar-casa" x="{x0:.1f}" y="27" width="{bw(casa_tn):.1f}" height="28" fill="#0F3D6E" rx="1.5"/>
    <text id="lbl-casa" class="svg-val" x="{x0 + bw(casa_tn) + 8:.1f}" y="45" fill="#0F3D6E">Rp{casa_tn:.2f}T ({ch['casa_float']['share_pct']:.1f}%)</text>
  </g>

  <!-- Bar 2: Fee Income -->
  <g class="hover-row" data-tip-title="Channel 2 · Lost Interchange &amp; Fee Income" data-tip-rows="Annual Loss|Rp0.45T (24.2% of total)|Formula|12.2M × 35% × 60% × Rp176,415/yr|Origin|AR24 p.308 fee/user (official) + ramp (team est.)">
    <rect class="row-bg" x="0" y="72" width="612" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="91" text-anchor="end">Interchange &amp; fees</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="105" text-anchor="end">60% ramp haircut</text>
    <rect id="bar-fee" x="{x0:.1f}" y="79" width="{bw(fee_tn):.1f}" height="28" fill="#B57614" rx="1.5"/>
    <text id="lbl-fee" class="svg-val" x="{x0 + bw(fee_tn) + 8:.1f}" y="97" fill="#8F5A08">Rp{fee_tn:.2f}T ({ch['fee_income']['share_pct']:.1f}%)</text>
  </g>

  <!-- Bar 3: SMS / Call-Center Overhead -->
  <g class="hover-row" data-tip-title="Channel 3 · SMS OTP &amp; Call-Center Overhead" data-tip-rows="Annual Cost|Rp0.04T / Rp44.2B (2.4%)|Breakdown|OTP Rp2.75B + Sec SMS Rp14.64B + Calls Rp19.52B + PW Rp7.32B|Origin|Benchmarks + team estimate">
    <rect class="row-bg" x="0" y="124" width="612" height="44" rx="2"/>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="143" text-anchor="end">SMS &amp; call overhead</text>
    <text class="svg-val-muted" x="{x0 - 10:.1f}" y="157" text-anchor="end">Zero-revenue ops cost</text>
    <rect id="bar-ops" x="{x0:.1f}" y="131" width="{max(6.0, bw(ops_tn)):.1f}" height="28" fill="#B33A2B" rx="1.5"/>
    <text id="lbl-ops" class="svg-val" x="{x0 + max(6.0, bw(ops_tn)) + 8:.1f}" y="149" fill="#9E2A1E">Rp{ops_tn:.2f}T (Rp{ch['ops_overhead']['idr_bn']:.1f}B · {ch['ops_overhead']['share_pct']:.1f}%)</text>
  </g>

  <!-- Separator + Total Bar -->
  <line x1="10" y1="173" x2="600" y2="173" stroke="#DFDCD4" stroke-width="1"/>
  <g>
    <text class="svg-ax-strong" x="{x0 - 10:.1f}" y="195" text-anchor="end" font-weight="700">Total annual loss</text>
    <rect id="bar-tot-casa" x="{x0:.1f}" y="180" width="{bw(casa_tn):.1f}" height="20" fill="#0F3D6E"/>
    <rect id="bar-tot-fee" x="{x0 + bw(casa_tn):.1f}" y="180" width="{bw(fee_tn):.1f}" height="20" fill="#B57614"/>
    <rect id="bar-tot-ops" x="{x0 + bw(casa_tn) + bw(fee_tn):.1f}" y="180" width="{max(5.0, bw(ops_tn)):.1f}" height="20" fill="#B33A2B"/>
    <text id="lbl-tot" class="svg-val" x="{x0 + bw(casa_tn) + bw(fee_tn) + max(5.0, bw(ops_tn)) + 8:.1f}" y="194" fill="#14171A">Rp{tot_tn:.2f}T ({base['pct_fy2024_profit']:.1f}% profit)</text>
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

    # Layer detail cards beside the donut
    layer_rows_html = []
    for lyr in (1, 2, 3):
        lm = layers_meta[str(lyr)]
        ls = layer_shares[lyr]
        layer_rows_html.append(
            f'''<div class="layer-item" style="border-left-color: {lm['color']};">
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

    # Roadmap table rows (Visual 6)
    phase_accent = {
        "Phase 0": ("phase-p0", "#B33A2B"),
        "Phase 1": ("phase-p1", "#B57614"),
        "Phase 2": ("phase-p2", "#0B5C59"),
    }
    roadmap_rows = []
    for phase_block in assumptions["recommendations"]:
        ph = phase_block["phase"]
        cls_p, col_p = phase_accent[ph]
        actions = phase_block["actions"]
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
            roadmap_rows.append(
                f'''<tr>
  {phase_cell}
  <td class="act-col">{_esc(act['action'])}</td>
  <td class="target-col"><code>{_esc(act['targets'])}</code></td>
  <td class="kpi-col">{_esc(act['kpi'])}</td>
</tr>'''
            )

    # Scenario JSON embedded cleanly for the interactive toggle in Exhibit 04
    scenarios_js = json.dumps(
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
      max-width: 1240px;
      margin: 0 auto;
      padding-inline: clamp(16px, 3vw, 36px);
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
      gap: 16px;
      height: 100%;
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 9px;
      white-space: nowrap;
      font-size: 11px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      font-weight: 700;
      color: var(--ink);
    }}

    .brand-mark {{
      width: 8px;
      height: 8px;
      background: var(--navy);
      display: inline-block;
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

    .nav-link {{
      display: inline-flex;
      align-items: center;
      height: 100%;
      padding: 0 11px;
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
      gap: 12px;
      white-space: nowrap;
    }}

    .updated-meta {{
      font-size: 11px;
      color: var(--muted);
    }}

    .btn-print {{
      appearance: none;
      background: var(--surface);
      color: var(--ink);
      border: 1px solid var(--rule-strong);
      border-radius: var(--radius);
      padding: 5px 11px;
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
      padding-top: 22px;
      padding-bottom: 40px;
    }}

    .masthead {{
      border-top: 2px solid var(--rule-strong);
      padding-top: 14px;
      margin-bottom: 18px;
    }}

    .section-meta {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 6px 16px;
      margin-bottom: 8px;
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
      font-size: clamp(1.65rem, 2.7vw, 2.25rem);
      font-weight: 600;
      line-height: 1.16;
      letter-spacing: -0.015em;
      color: var(--ink);
      margin: 0 0 8px 0;
    }}

    .hero-sub {{
      font-size: 14px;
      line-height: 1.5;
      color: var(--ink-secondary);
      max-width: 92ch;
      margin: 0;
    }}

    /* ==========================================================================
       VISUAL 1 · 5-COLUMN EDITORIAL KPI RIBBON
       ========================================================================== */
    .kpi-ribbon {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      border-top: 1px solid var(--rule-strong);
      border-bottom: 1px solid var(--rule);
      border-left: 1px solid var(--rule);
      border-right: 1px solid var(--rule);
      background: var(--surface);
      margin-bottom: 20px;
    }}

    .kpi-cell {{
      padding: 13px 15px 12px;
      border-right: 1px solid var(--rule);
      display: flex;
      flex-direction: column;
      gap: 3px;
      min-width: 0;
    }}

    .kpi-cell:last-child {{ border-right: none; }}

    .kpi-val {{
      font-size: clamp(1.35rem, 2.1vw, 1.72rem);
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
       EXHIBIT PANELS & GRID ARCHITECTURE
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

    .exhibit-grid.cols-cost {{
      grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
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
    .hover-row .row-bg {{ fill: transparent; transition: fill 0.12s ease; }}
    .hover-row:hover .row-bg {{ fill: var(--surface-subtle); }}
    .donut-seg {{ cursor: pointer; transition: opacity 0.15s ease; }}
    .donut-seg:hover {{ opacity: 0.82; }}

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
      background: var(--bg);
      padding: 8px 11px;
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

    .booktabs tbody tr:last-child td {{ border-bottom: none; }}

    .phase-cell {{
      width: 185px;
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

    .target-col {{ width: 96px; white-space: nowrap; }}
    .kpi-col {{ width: 240px; font-weight: 600; color: var(--ink); }}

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
       RESPONSIVE BREAKPOINTS (SCREEN ONLY — NEVER TRIGGERS IN PRINT/PDF)
       ========================================================================== */
    @media screen and (max-width: 1020px) {{
      .kpi-ribbon {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
      .kpi-cell {{ border-bottom: 1px solid var(--rule); }}
      .exhibit-grid.cols-funnel-layers,
      .cost-inner {{ grid-template-columns: 1fr; }}
    }}

    @media screen and (max-width: 760px) {{
      .nav-links, .updated-meta {{ display: none; }}
      .kpi-ribbon {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .layers-layout {{ grid-template-columns: 1fr; }}
      .donut-svg {{ max-width: 190px; }}
      .exhibit {{ padding: 14px 13px 12px; }}
      .seg-toggle {{ flex-wrap: wrap; max-width: 100%; }}
      .seg-btn {{ font-size: 10px; padding: 4px 7px; }}
    }}

    @media screen and (max-width: 540px) {{
      .brand-sep, .brand-sub {{ display: none; }}
      .brand {{ font-size: 10.5px; letter-spacing: 0.05em; }}
      .btn-print {{ padding: 4px 8px; font-size: 10.5px; }}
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
       PRINT / PDF EXPORT (EXACT 3-PAGE 16:10 WIDESCREEN EXECUTIVE BRIEFING)
       Matches the desktop institutional grid — zero mobile collapse
       ========================================================================== */
    @page {{
      size: 13.333in 8.333in;
      margin: 0.34in 0.42in;
    }}

    @media print {{
      html, body {{
        background: var(--bg);
        font-size: 12px;
      }}
      .topbar, .chart-tooltip, .seg-toggle, .screen-only {{ display: none !important; }}
      .container {{ max-width: none; width: 100%; padding-inline: 0; }}
      main {{ padding: 0; }}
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
<body>
  <header class="topbar">
    <div class="container topbar-inner">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true"></span>
        <span>Bank Mandiri &middot; Livin&rsquo; Diagnosis</span>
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
        <span class="updated-meta">Updated {_esc(meta["last_updated"])}</span>
        <button class="btn-print" type="button" onclick="window.print()">Print / PDF</button>
      </div>
    </div>
  </header>

  <main class="container">
    <!-- MASTHEAD -->
    <section class="masthead">
      <div class="section-meta">
        <span class="section-tag"><i aria-hidden="true"></i>{_esc(meta["entity"])}</span>
        <span class="section-scope">{_esc(meta["dataset_window"])} &middot; AR 2024 &middot; Model v4</span>
      </div>
      <h1 class="hero-title">{_esc(meta["headline"])}</h1>
      <p class="hero-sub">{_esc(meta["subheadline"])}</p>
    </section>

    <!-- VISUAL 1: 5-COLUMN KPI RIBBON -->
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

    <!-- ROW 1: VISUAL 4 (FUNNEL) + VISUAL 2 (THREE LAYERS DONUT) -->
    <div class="exhibit-grid cols-funnel-layers">
      <!-- EXHIBIT 01: FUNNEL -->
      <article id="exhibit-funnel" class="exhibit">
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
        <div class="exhibit-foot">
          <strong>Sources &amp; basis:</strong> 30.7M registered from The Digital Banker (Q1 2025, <em>external</em>); ~18.5M MAU from GrowthShareMatrix (2024, <em>external</em>); 14.874M active users from Bank Mandiri AR 2024 p. 308 (<em>official</em>). The 12.2M dormant gap is a <em>derived subtraction</em> across two different periods (Q1 2025 vs. 2024), not an official Mandiri figure; comparing against audited Dec-2024 actives implies ~15.8M inactive.
        </div>
      </article>

      <!-- EXHIBIT 02: THREE DORMANCY LAYERS -->
      <article id="exhibit-layers" class="exhibit">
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
        <div class="exhibit-foot">
          <strong>Sources &amp; basis:</strong> Primary single-label coding of <code>data/coding.csv</code> (n = {n_neg} negative reviews; {n_neu} neutral 3&#9733;, {n_pos} positive 4&ndash;5&#9733;; scraped 5 Aug 2026, <em>derived from primary Play Store dataset</em>). Earlier multi-label case notes reported 55% Gate / 26% Wall / 19% Void; single-label primary coding yields <strong>{layer_shares[1]['share_pct']:.1f}% / {layer_shares[2]['share_pct']:.1f}% / {layer_shares[3]['share_pct']:.1f}%</strong> (sum = 100.0%). Play Store skews negative and measures complaint share, not population incidence.
        </div>
      </article>
    </div>

    <!-- ROW 2: VISUAL 3 (12 CAUSE CODES RANKED BY SEVERITY) -->
    <article id="exhibit-severity" class="exhibit">
      <div class="exhibit-head">
        <div>
          <div class="exhibit-kicker">Exhibit 03 &middot; Root-Cause Ranking</div>
          <h2 class="exhibit-title">Login/OTP failures (9.8/10) and transaction blocks (8.2/10) outrank UX clutter</h2>
          <p class="exhibit-sub">All 12 failure modes ranked by case severity score (frequency &times; impact &times; contagion), paired with primary-coded review volume and fix phase.<span class="screen-only"> Hover any row for user voice.</span></p>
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
      <div class="exhibit-foot">
        <strong>Sources &amp; basis:</strong> Severity scores (0&ndash;10) from <em>Livin_User_Inactivity_Diagnosis.md</em> &sect;4 (<em>team-derived</em> composite of frequency, impact, and word-of-mouth contagion); primary counts from <code>data/coding.csv</code> (n = {n_neg} 1&ndash;2&#9733; reviews; 8 unelaborated 1&ndash;2&#9733; reviews assigned to C6). C9 (Customer support invisibility) amplifies all layers and is grouped in Layer 2 for mutually exclusive primary coding.
      </div>
    </article>

    <!-- ROW 3: VISUAL 5 (Rp1.86T COST MODEL WITH VISIBLE CALCULATION) -->
    <article id="exhibit-cost" class="exhibit">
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
              <tr>
                <td>
                  <strong>1. Lost CASA Float (NIM Spread)</strong>
                  <span id="eq-casa" class="eq-line">12.2M &times; 35% &times; (Rp8.0M &minus; Rp1.5M) &times; 4.93% NIM</span>
                  <span class="eq-src"><span class="origin-pill origin-official">Official</span>AR24 p.79 NIM 4.93% &middot; <span class="origin-pill origin-estimate">Team Est.</span>Rp6.5M CASA delta</span>
                </td>
                <td id="td-casa-val" class="r"><strong>Rp{ch['casa_float']['idr_tn']:.2f}T</strong></td>
                <td id="td-casa-sh" class="r">{ch['casa_float']['share_pct']:.1f}%</td>
              </tr>
              <tr>
                <td>
                  <strong>2. Lost Interchange &amp; Fee Income</strong>
                  <span id="eq-fee" class="eq-line">12.2M &times; 35% &times; 60% ramp &times; Rp{fee_per_active:,.0f}/yr</span>
                  <span class="eq-src"><span class="origin-pill origin-official">Official</span>AR24 p.308 (Rp2.624T &divide; 14.874M) &middot; <span class="origin-pill origin-estimate">Team Est.</span>60% ramp</span>
                </td>
                <td id="td-fee-val" class="r"><strong>Rp{ch['fee_income']['idr_tn']:.2f}T</strong></td>
                <td id="td-fee-sh" class="r">{ch['fee_income']['share_pct']:.1f}%</td>
              </tr>
              <tr>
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

      <div class="exhibit-foot">
        <strong>Sources &amp; basis:</strong> Audited inputs from Bank Mandiri Annual Report 2024 (p. 28 Net Profit Rp55.1T; p. 59 CASA ratio 74.83%; p. 76 Total CASA Rp1,271.2T; p. 79 NIM 4.93%; p. 308 Livin&rsquo; fees Rp2.624T &amp; 14.874M actives — <em>official</em>). Recovery rate (35%), fee ramp (60%), CASA delta (Rp6.5M), and support rates are <em>derived team estimates</em> from <code>data/assumptions.json</code> and <em>Livin_CoPilot_Financial_Model_v4.xlsx</em>.
      </div>
    </article>

    <!-- ROW 4: VISUAL 6 (PHASE 0 / 1 / 2 RECOMMENDATIONS TABLE) -->
    <article id="exhibit-roadmap" class="exhibit">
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
          <tbody>
            {''.join(roadmap_rows)}
          </tbody>
        </table>
      </div>

      <div class="exhibit-foot">
        <strong>Sources &amp; basis:</strong> Recommendations and KPI targets from <em>Livin_User_Inactivity_Diagnosis.md</em> &sect;6 and <em>Livin_CoPilot_Financial_Model_v4.xlsx</em> (<em>case-team strategy recommendations</em>). Estimated 24-month Co-Pilot + transformation investment totals ~Rp455B (~Rp85B M0&ndash;M6, ~Rp120B M6&ndash;M12, ~Rp250B M12&ndash;M24 — <em>team estimate</em>).
      </div>
    </article>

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
    (function () {{
      // 1. Lightweight SVG hover tooltips (zero dependencies)
      var tip = document.getElementById("tooltip");
      var targets = document.querySelectorAll("[data-tip-title]");

      function showTip(el, e) {{
        var title = el.getAttribute("data-tip-title") || "";
        var rowsRaw = el.getAttribute("data-tip-rows") || "";
        var note = el.getAttribute("data-tip-note") || "";
        var parts = rowsRaw ? rowsRaw.split("|") : [];
        var html = '<div class="tt-head">' + title + '</div>';
        for (var i = 0; i + 1 < parts.length; i += 2) {{
          html += '<div class="tt-row"><span>' + parts[i] + '</span><b>' + parts[i + 1] + '</b></div>';
        }}
        if (note) {{
          html += '<div class="tt-note">' + note + '</div>';
        }}
        tip.innerHTML = html;
        tip.classList.add("is-visible");
        tip.setAttribute("aria-hidden", "false");
        moveTip(e);
      }}

      function moveTip(e) {{
        var pad = 14;
        var w = tip.offsetWidth || 260;
        var h = tip.offsetHeight || 100;
        var left = e.clientX + pad;
        var top = e.clientY + pad;
        if (left + w > window.innerWidth - 10) left = e.clientX - w - pad;
        if (top + h > window.innerHeight - 10) top = e.clientY - h - pad;
        tip.style.left = Math.max(8, left) + "px";
        tip.style.top = Math.max(8, top) + "px";
      }}

      function hideTip() {{
        tip.classList.remove("is-visible");
        tip.setAttribute("aria-hidden", "true");
      }}

      for (var i = 0; i < targets.length; i++) {{
        (function (el) {{
          el.addEventListener("mouseenter", function (e) {{ showTip(el, e); }});
          el.addEventListener("mousemove", moveTip);
          el.addEventListener("mouseleave", hideTip);
        }})(targets[i]);
      }}

      // 2. Interactive Bear / Base / Bull sensitivity switcher on Exhibit 04
      var SCENARIOS = {scenarios_js};
      var btns = document.querySelectorAll(".seg-btn[data-sc]");
      var X0 = 152.0;
      var MAX_TN = 2.60;
      var MAX_W = 340.0;
      function bw(tn) {{ return Math.min(MAX_W, (tn / MAX_TN) * MAX_W); }}

      function applyScenario(key) {{
        var s = SCENARIOS[key];
        if (!s) return;
        for (var j = 0; j < btns.length; j++) {{
          btns[j].setAttribute("aria-pressed", btns[j].getAttribute("data-sc") === key ? "true" : "false");
        }}
        var wCasa = bw(s.casaTn);
        var wFee = bw(s.feeTn);
        var wOps = Math.max(6.0, bw(s.opsTn));

        document.getElementById("bar-casa").setAttribute("width", wCasa.toFixed(1));
        var lblCasa = document.getElementById("lbl-casa");
        lblCasa.setAttribute("x", (X0 + wCasa + 8).toFixed(1));
        lblCasa.textContent = "Rp" + s.casaTn.toFixed(2) + "T (" + s.casaShare.toFixed(1) + "%)";

        document.getElementById("bar-fee").setAttribute("width", wFee.toFixed(1));
        var lblFee = document.getElementById("lbl-fee");
        lblFee.setAttribute("x", (X0 + wFee + 8).toFixed(1));
        lblFee.textContent = "Rp" + s.feeTn.toFixed(2) + "T (" + s.feeShare.toFixed(1) + "%)";

        document.getElementById("bar-ops").setAttribute("width", wOps.toFixed(1));
        var lblOps = document.getElementById("lbl-ops");
        lblOps.setAttribute("x", (X0 + wOps + 8).toFixed(1));
        lblOps.textContent = "Rp" + s.opsTn.toFixed(2) + "T (Rp" + s.opsBn.toFixed(1) + "B \\u00b7 " + s.opsShare.toFixed(1) + "%)";

        // Total stacked bar (clipped safely inside viewBox for Bull 3.24T)
        var totMax = Math.max(MAX_TN, s.totTn * 1.15);
        var scaleTot = function (tn) {{ return (tn / totMax) * MAX_W; }};
        var wtC = scaleTot(s.casaTn);
        var wtF = scaleTot(s.feeTn);
        var wtO = Math.max(4.0, scaleTot(s.opsTn));
        var btC = document.getElementById("bar-tot-casa");
        var btF = document.getElementById("bar-tot-fee");
        var btO = document.getElementById("bar-tot-ops");
        btC.setAttribute("width", wtC.toFixed(1));
        btF.setAttribute("x", (X0 + wtC).toFixed(1));
        btF.setAttribute("width", wtF.toFixed(1));
        btO.setAttribute("x", (X0 + wtC + wtF).toFixed(1));
        btO.setAttribute("width", wtO.toFixed(1));
        var lblTot = document.getElementById("lbl-tot");
        lblTot.setAttribute("x", (X0 + wtC + wtF + wtO + 8).toFixed(1));
        lblTot.textContent = "Rp" + s.totTn.toFixed(2) + "T (" + s.profitPct.toFixed(1) + "% FY24 profit)";

        // Formula table updates
        document.getElementById("eq-casa").textContent =
          "12.2M \\u00d7 " + s.actPct + "% \\u00d7 Rp" + s.casaDeltaM.toFixed(1) + "M delta \\u00d7 " + s.nimPct.toFixed(2) + "% NIM";
        document.getElementById("td-casa-val").innerHTML = "<strong>Rp" + s.casaTn.toFixed(2) + "T</strong>";
        document.getElementById("td-casa-sh").textContent = s.casaShare.toFixed(1) + "%";

        document.getElementById("eq-fee").textContent =
          "12.2M \\u00d7 " + s.actPct + "% \\u00d7 " + s.feeRampPct + "% ramp \\u00d7 Rp{fee_per_active:,.0f}/yr";
        document.getElementById("td-fee-val").innerHTML = "<strong>Rp" + s.feeTn.toFixed(2) + "T</strong>";
        document.getElementById("td-fee-sh").textContent = s.feeShare.toFixed(1) + "%";

        document.getElementById("td-ops-sh").textContent = s.opsShare.toFixed(1) + "%";
        document.getElementById("td-tot-val").textContent = "Rp" + s.totTn.toFixed(2) + "T";
        document.getElementById("td-tot-sh").innerHTML = s.profitPct.toFixed(1) + '%<br><span class="eq-src">of profit</span>';
        document.getElementById("eq-tot").textContent =
          s.label + ": " + s.reactM.toFixed(2) + "M reactivated \\u00b7 Rp" + s.totTn.toFixed(2) + "T \\u00f7 Rp55.1T FY24 profit";
      }}

      for (var k = 0; k < btns.length; k++) {{
        btns[k].addEventListener("click", function () {{
          applyScenario(this.getAttribute("data-sc"));
        }});
      }}
    }})();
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
