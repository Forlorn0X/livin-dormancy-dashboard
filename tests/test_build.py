"""TDD test suite for build.py validation gates, cost model, IRR, and dashboard generation.

Written BEFORE build.py exists to verify RED -> GREEN for every gate required
by implementation_plan_billions_dashboard.md Section 3.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pandas as pd
import pytest

import build

ROOT = Path(__file__).resolve().parent.parent
CODING_CSV = ROOT / "data" / "coding.csv"
ASSUMPTIONS_JSON = ROOT / "data" / "assumptions.json"


# ---------------------------------------------------------------------------
# Gate 1: Real data passes all validation checks cleanly
# ---------------------------------------------------------------------------

def test_real_coding_csv_passes_all_gates() -> None:
    df = build.load_and_validate_coding(CODING_CSV, ASSUMPTIONS_JSON)
    assert len(df) == 623
    neg = df[df["score"].isin([1, 2])]
    assert len(neg) == 309
    layer_shares = build.compute_layer_shares(df)
    assert abs(sum(v["share_pct"] for v in layer_shares.values()) - 100.0) < 1e-6


def test_real_cost_model_reproduces_rp1_86t_and_3_4_pct() -> None:
    assumptions = build.load_assumptions(ASSUMPTIONS_JSON)
    result = build.compute_cost_model(assumptions)
    assert round(result["base"]["total_loss_tn"], 2) == 1.86
    assert round(result["base"]["pct_fy2024_profit"], 1) == 3.4
    assert round(result["base"]["channels"]["casa_float"]["idr_tn"], 2) == 1.37
    assert round(result["base"]["channels"]["fee_income"]["idr_tn"], 2) == 0.45
    assert round(result["base"]["channels"]["ops_overhead"]["idr_tn"], 2) == 0.04
    assert round(result["base"]["channels"]["ops_overhead"]["idr_bn"], 1) == 44.2


# ---------------------------------------------------------------------------
# Gate 2: Fails loudly on broken coding rows
# ---------------------------------------------------------------------------

def test_fails_loudly_on_wrong_row_count(tmp_path: Path) -> None:
    df = pd.read_csv(CODING_CSV).iloc[:-1]
    bad_csv = tmp_path / "bad_rows.csv"
    df.to_csv(bad_csv, index=False)
    with pytest.raises(build.ValidationError, match="623"):
        build.load_and_validate_coding(bad_csv, ASSUMPTIONS_JSON)


def test_fails_loudly_on_invalid_score(tmp_path: Path) -> None:
    df = pd.read_csv(CODING_CSV)
    df.loc[0, "score"] = 6
    bad_csv = tmp_path / "bad_score.csv"
    df.to_csv(bad_csv, index=False)
    with pytest.raises(build.ValidationError, match="score"):
        build.load_and_validate_coding(bad_csv, ASSUMPTIONS_JSON)


def test_fails_loudly_when_negative_review_missing_cause_code(tmp_path: Path) -> None:
    df = pd.read_csv(CODING_CSV)
    neg_idx = df[df["score"].isin([1, 2])].index[0]
    df.loc[neg_idx, "cause_code"] = ""
    bad_csv = tmp_path / "missing_cause.csv"
    df.to_csv(bad_csv, index=False)
    with pytest.raises(build.ValidationError, match="cause_code"):
        build.load_and_validate_coding(bad_csv, ASSUMPTIONS_JSON)


def test_fails_loudly_when_negative_review_has_multiple_cause_codes(tmp_path: Path) -> None:
    df = pd.read_csv(CODING_CSV)
    neg_idx = df[df["score"].isin([1, 2])].index[0]
    df.loc[neg_idx, "cause_code"] = "C1,C7"
    bad_csv = tmp_path / "multi_cause.csv"
    df.to_csv(bad_csv, index=False)
    with pytest.raises(build.ValidationError, match="cause_code"):
        build.load_and_validate_coding(bad_csv, ASSUMPTIONS_JSON)


def test_fails_loudly_when_layer_mismatches_cause_code(tmp_path: Path) -> None:
    df = pd.read_csv(CODING_CSV)
    c1_idx = df[df["cause_code"] == "C1"].index[0]
    df.loc[c1_idx, "layer"] = 3  # C1 belongs to Layer 1, not Layer 3
    bad_csv = tmp_path / "bad_layer.csv"
    df.to_csv(bad_csv, index=False)
    with pytest.raises(build.ValidationError, match="layer"):
        build.load_and_validate_coding(bad_csv, ASSUMPTIONS_JSON)


def test_fails_loudly_when_cost_model_drifts_from_rp1_86t(tmp_path: Path) -> None:
    assumptions = json.loads(ASSUMPTIONS_JSON.read_text(encoding="utf-8"))
    broken = copy.deepcopy(assumptions)
    broken["cost_model"]["parameters"]["activation_rate_base"]["value"] = 0.10
    bad_json = tmp_path / "bad_assumptions.json"
    bad_json.write_text(json.dumps(broken), encoding="utf-8")
    with pytest.raises(build.ValidationError, match="1.86"):
        build.validate_cost_model(build.load_assumptions(bad_json))


# ---------------------------------------------------------------------------
# Gate 3: Inter-rater agreement calculator
# ---------------------------------------------------------------------------

def test_cohens_kappa_perfect_and_partial_agreement() -> None:
    r1 = ["C1", "C1", "C4", "C6", "C8"]
    r2 = ["C1", "C1", "C4", "C6", "C8"]
    res_perfect = build.compute_irr_metrics(r1, r2)
    assert res_perfect["agreement_pct"] == 100.0
    assert res_perfect["cohens_kappa"] == 1.0

    r2_partial = ["C1", "C7", "C4", "C6", "C8"]
    res_partial = build.compute_irr_metrics(r1, r2_partial)
    assert res_partial["agreement_pct"] == 80.0
    assert 0.0 < res_partial["cohens_kappa"] < 1.0


# ---------------------------------------------------------------------------
# Gate 4: Generated HTML dashboard is self-contained (zero CDN) with all 6 visuals
# ---------------------------------------------------------------------------

def test_generated_dashboard_has_no_cdn_and_all_six_visuals(tmp_path: Path) -> None:
    out_html = tmp_path / "dashboard.html"
    out_summary = tmp_path / "summary.json"
    build.build_all(
        coding_path=CODING_CSV,
        assumptions_path=ASSUMPTIONS_JSON,
        output_html=out_html,
        output_summary=out_summary,
    )
    html = out_html.read_text(encoding="utf-8")
    assert "Livin' dormancy is an access problem, not a feature problem" in html
    assert "https://fonts.googleapis.com" not in html
    assert "cdn.jsdelivr.net" not in html
    assert "cdnjs.cloudflare.com" not in html
    assert "unpkg.com" not in html
    # All 6 required visuals present
    for marker in [
        'id="sec-kpis"',
        'id="exhibit-layers"',
        'id="exhibit-severity"',
        'id="exhibit-funnel"',
        'id="exhibit-cost"',
        'id="exhibit-roadmap"',
    ]:
        assert marker in html, f"Missing visual container {marker}"
    # Exact key numbers embedded from verified data
    for expected in ["30.7M", "18.5M", "12.2M", "Rp1.86T", "9.8", "55.0%"]:
        assert expected in html, f"Missing expected number {expected}"
    # Verified blinded IRR metrics embedded when irr_summary.json exists
    if (ROOT / "data" / "irr_summary.json").exists():
        assert "94.0%" in html
        assert "0.899" in html
    # Pure LF line endings on generated outputs
    assert b"\r\n" not in out_html.read_bytes()
    assert b"\r\n" not in out_summary.read_bytes()


def test_exhibit_registry_is_derived_from_single_source_of_truth() -> None:
    assumptions = build.load_assumptions(ASSUMPTIONS_JSON)
    df = build.load_and_validate_coding(CODING_CSV, ASSUMPTIONS_JSON)
    cost = build.validate_cost_model(assumptions)
    irr = build.load_irr_summary()

    registry = build.build_exhibit_registry(assumptions, df, cost, irr)
    assert len(registry) == 5
    assert [e["code"] for e in registry] == ["01", "02", "03", "04", "05"]
    assert [e["id"] for e in registry] == [
        "exhibit-funnel",
        "exhibit-layers",
        "exhibit-severity",
        "exhibit-cost",
        "exhibit-roadmap",
    ]
    assert set(registry[0]["items"].keys()) == {"funnel-reg", "funnel-mau", "funnel-ar24", "funnel-target"}
    assert set(registry[1]["items"].keys()) == {"L1", "L2", "L3"}
    assert set(registry[2]["items"].keys()) == {f"C{i}" for i in range(1, 13)}
    assert set(registry[3]["items"].keys()) == {"cost-casa", "cost-fee", "cost-ops"}
    assert set(registry[4]["items"].keys()) == {"P0", "P1", "P2"}

    # Verify C1 item pulls exact primary count from coding.csv (115) and quote from assumptions.json
    c1 = registry[2]["items"]["C1"]
    assert "9.8 / 10" in c1["metric"]
    assert any("115" in b for b in c1["bullets"])
    assert c1["quote"]["reviewId"] == "REV-590"

    # Every exhibit carries structured sources & caveats
    for ex in registry:
        assert ex["defaultInfo"]["heading"]
        assert len(ex["sources"]["citations"]) >= 3
        assert len(ex["sources"]["caveats"]) >= 1
