"""Compute real Inter-Rater Reliability (IRR) on the stratified 50-review blind sample.

Compares Primary Coding (Rater A: data/coding.csv) against Independent Blinded
Rater B (assigned solely from docs/CODING_RUBRIC.md + raw review text without
access to coding.csv). Outputs:
- data/irr_audit_50.csv (row-by-row comparison + disagreement flags)
- data/irr_summary.json (exact raw agreement %, chance agreement %, Cohen's kappa)
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import build
CODING_CSV = ROOT / "data" / "coding.csv"
ASSUMPTIONS_JSON = ROOT / "data" / "assumptions.json"
HUMAN_SHEET_CSV = ROOT / "data" / "irr_human_review_sheet.csv"
OUT_AUDIT_CSV = ROOT / "data" / "irr_audit_50.csv"
OUT_SUMMARY_JSON = ROOT / "data" / "irr_summary.json"

# Blinded Rater B assignments returned without viewing data/coding.csv
RATER_B_CODES: dict[str, str] = {
    "REV-003": "C6",
    "REV-012": "C1",
    "REV-031": "C6",
    "REV-103": "C8",
    "REV-107": "C1",
    "REV-130": "C1",
    "REV-131": "C1",
    "REV-134": "C10",
    "REV-140": "C1",
    "REV-141": "C12",
    "REV-163": "C1",
    "REV-216": "C8",
    "REV-230": "C11",
    "REV-236": "C8",
    "REV-253": "C1",
    "REV-273": "C1",
    "REV-297": "C1",
    "REV-329": "C2",
    "REV-331": "C6",
    "REV-366": "C3",
    "REV-381": "C12",
    "REV-400": "C4",
    "REV-406": "C4",
    "REV-413": "C1",
    "REV-424": "C6",
    "REV-427": "C4",
    "REV-428": "C10",
    "REV-437": "C10",
    "REV-443": "C7",
    "REV-444": "C10",
    "REV-465": "C1",
    "REV-475": "C1",
    "REV-484": "C4",
    "REV-501": "C8",
    "REV-505": "C4",
    "REV-506": "C1",
    "REV-516": "C1",
    "REV-520": "C11",
    "REV-527": "C11",
    "REV-540": "C4",
    "REV-543": "C1",
    "REV-551": "C8",
    "REV-553": "C1",
    "REV-571": "C1",
    "REV-579": "C1",
    "REV-586": "C7",
    "REV-590": "C1",
    "REV-595": "C1",
    "REV-604": "C4",
    "REV-615": "C1",
}


def main() -> None:
    assumptions = build.load_assumptions(ASSUMPTIONS_JSON)
    cause_to_layer = {c["code"]: str(c["layer"]) for c in assumptions["cause_codes"]}

    with CODING_CSV.open("r", encoding="utf-8") as f:
        coding_by_id = {row["review_id"]: row for row in csv.DictReader(f)}

    text_by_id: dict[str, str] = {}
    with HUMAN_SHEET_CSV.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            text_by_id[row["review_id"]] = row["review_text"]

    assert len(RATER_B_CODES) == 50, f"Expected 50 rated reviews, got {len(RATER_B_CODES)}"
    assert set(RATER_B_CODES.keys()) == set(text_by_id.keys()), "Sample ID mismatch"

    a_codes, b_codes = [], []
    a_layers, b_layers = [], []
    disagreements = []

    rows_out = []
    for rid in sorted(RATER_B_CODES.keys()):
        a_code = coding_by_id[rid]["cause_code"]
        b_code = RATER_B_CODES[rid]
        a_lyr = cause_to_layer[a_code]
        b_lyr = cause_to_layer[b_code]

        a_codes.append(a_code)
        b_codes.append(b_code)
        a_layers.append(a_lyr)
        b_layers.append(b_lyr)

        code_match = int(a_code == b_code)
        layer_match = int(a_lyr == b_lyr)
        if not code_match:
            disagreements.append(
                {
                    "review_id": rid,
                    "rater_a_code": a_code,
                    "rater_b_code": b_code,
                    "rater_a_layer": int(a_lyr),
                    "rater_b_layer": int(b_lyr),
                    "layer_match": bool(layer_match),
                    "review_excerpt": text_by_id[rid][:120],
                }
            )

        rows_out.append(
            {
                "review_id": rid,
                "score": coding_by_id[rid]["score"],
                "date": coding_by_id[rid]["date"],
                "rater_a_code": a_code,
                "rater_b_code": b_code,
                "code_match": code_match,
                "rater_a_layer": a_lyr,
                "rater_b_layer": b_lyr,
                "layer_match": layer_match,
                "review_text": text_by_id[rid],
            }
        )

    with OUT_AUDIT_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "review_id",
                "score",
                "date",
                "rater_a_code",
                "rater_b_code",
                "code_match",
                "rater_a_layer",
                "rater_b_layer",
                "layer_match",
                "review_text",
            ],
        )
        writer.writeheader()
        writer.writerows(rows_out)

    code_irr = build.compute_irr_metrics(a_codes, b_codes)
    layer_irr = build.compute_irr_metrics(a_layers, b_layers)

    summary = {
        "method": "Stratified blind dual-pass audit (seed=2026, n=50 of 309 negative reviews: 28 L1, 14 L2, 8 L3). Rater B was blinded to data/coding.csv and worked solely from docs/CODING_RUBRIC.md.",
        "human_signoff_status": "Pending 2-person human review (blind rating sheet ready at data/irr_human_review_sheet.csv)",
        "cause_code_irr": code_irr,
        "layer_irr": layer_irr,
        "disagreement_count": len(disagreements),
        "disagreements": disagreements,
    }
    OUT_SUMMARY_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(
        f"IRR Computed (n=50): "
        f"Layer agreement = {layer_irr['agreement_pct']}% (kappa = {layer_irr['cohens_kappa']}), "
        f"12-code agreement = {code_irr['agreement_pct']}% (kappa = {code_irr['cohens_kappa']})"
    )
    print(f"Disagreements ({len(disagreements)}):")
    for d in disagreements:
        print(f"  {d['review_id']}: A={d['rater_a_code']}(L{d['rater_a_layer']}) vs B={d['rater_b_code']}(L{d['rater_b_layer']}) | {d['review_excerpt']}")


if __name__ == "__main__":
    main()
