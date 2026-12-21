"""Generate data/coding.csv from a local Google Play review export.

Every 1-2 star review (n=309) has been individually read and assigned one mutually
exclusive primary root cause (C1-C12) mapped to its dormancy layer (1=Gate, 2=Wall,
3=Void). 3-star reviews (n=58) are coded NEUTRAL; 4-5 star reviews (n=256) are POS.
"""

from __future__ import annotations

import csv
import json
import os
from collections import Counter
from pathlib import Path

RAW_REVIEWS_PATH = Path(os.environ.get("LIVIN_REVIEWS_JSON", "RESEARCH/livin_reviews.json"))
OUT_CSV_PATH = Path(__file__).resolve().parent.parent / "data" / "coding.csv"

CAUSE_TO_LAYER: dict[str, int] = {
    # Layer 1: The Gate (Access & Reliability)
    "C1": 1,
    "C2": 1,
    "C7": 1,
    "C11": 1,
    # Layer 2: The Wall (Usability, Transactions, Onboarding & Recovery)
    "C4": 2,
    "C5": 2,
    "C9": 2,
    "C10": 2,
    "C12": 2,
    # Layer 3: The Void (Engagement, Footprint & Value/Fees)
    "C3": 3,
    "C6": 3,
    "C8": 3,
}

# Primary-cause manual coding of all 309 negative reviews (0-based index in livin_reviews.json)
# Format: idx -> (cause_code, persona, quote_flag)
NEGATIVE_CODING: dict[int, tuple[str, str, int]] = {
    2: ("C1", "", 0),
    3: ("C7", "", 0),
    7: ("C6", "", 0),
    11: ("C1", "", 0),
    12: ("C7", "", 0),
    13: ("C1", "", 0),
    15: ("C1", "", 0),
    18: ("C1", "", 0),
    19: ("C7", "", 0),
    20: ("C1", "", 0),
    21: ("C10", "", 0),
    24: ("C4", "", 0),
    30: ("C6", "", 0),
    33: ("C7", "", 0),
    36: ("C1", "", 0),
    42: ("C11", "Rural / Unstable Network", 1),
    43: ("C8", "", 0),
    52: ("C1", "", 0),
    55: ("C1", "", 0),
    60: ("C4", "", 0),
    61: ("C8", "", 0),
    64: ("C6", "", 0),
    65: ("C1", "Urban Professional", 1),
    69: ("C6", "", 0),
    70: ("C9", "Corporate Salary", 0),
    79: ("C8", "", 0),
    82: ("C12", "", 0),
    85: ("C1", "", 0),
    89: ("C1", "", 0),
    91: ("C1", "", 0),
    92: ("C2", "", 0),
    93: ("C8", "Corporate Salary", 0),
    95: ("C9", "", 0),
    96: ("C2", "", 1),
    98: ("C6", "", 0),
    102: ("C8", "", 0),
    103: ("C8", "", 0),
    105: ("C4", "SME Owner", 0),
    106: ("C1", "", 0),
    112: ("C4", "", 0),
    113: ("C1", "", 0),
    117: ("C10", "", 0),
    121: ("C2", "", 0),
    123: ("C1", "", 0),
    126: ("C1", "", 0),
    127: ("C8", "", 0),
    129: ("C1", "", 0),
    130: ("C1", "", 0),
    132: ("C1", "", 0),
    133: ("C10", "", 0),
    136: ("C12", "", 0),
    137: ("C3", "", 0),
    139: ("C1", "", 0),
    140: ("C12", "", 0),
    141: ("C9", "", 0),
    145: ("C6", "", 0),
    146: ("C4", "", 0),
    150: ("C12", "", 1),
    156: ("C1", "", 0),
    160: ("C3", "", 0),
    162: ("C1", "", 0),
    164: ("C1", "", 0),
    165: ("C5", "", 0),
    168: ("C1", "", 0),
    169: ("C2", "", 0),
    173: ("C6", "", 0),
    174: ("C8", "", 0),
    177: ("C7", "", 0),
    178: ("C1", "", 0),
    179: ("C8", "", 0),
    181: ("C10", "", 0),
    183: ("C5", "Gen Z / E-Wallet", 1),
    185: ("C1", "", 0),
    187: ("C7", "", 0),
    190: ("C1", "", 0),
    194: ("C1", "", 0),
    195: ("C8", "", 0),
    199: ("C7", "", 0),
    200: ("C4", "", 0),
    202: ("C1", "", 0),
    203: ("C1", "", 0),
    204: ("C7", "", 0),
    205: ("C1", "", 0),
    207: ("C7", "", 0),
    208: ("C1", "", 0),
    209: ("C1", "", 0),
    210: ("C10", "", 0),
    211: ("C7", "", 0),
    212: ("C1", "", 0),
    214: ("C1", "", 0),
    215: ("C8", "", 0),
    218: ("C9", "", 0),
    220: ("C1", "", 0),
    222: ("C8", "Corporate Salary", 0),
    226: ("C5", "", 0),
    228: ("C1", "", 0),
    229: ("C11", "Rural / Unstable Network", 1),
    230: ("C3", "", 0),
    232: ("C1", "", 0),
    233: ("C8", "", 0),
    235: ("C8", "", 0),
    237: ("C1", "", 0),
    239: ("C8", "", 0),
    242: ("C9", "Corporate Salary", 0),
    245: ("C1", "", 0),
    247: ("C9", "", 0),
    248: ("C8", "", 0),
    249: ("C10", "", 0),
    250: ("C6", "", 0),
    251: ("C3", "", 0),
    252: ("C1", "", 0),
    255: ("C2", "", 0),
    257: ("C8", "", 0),
    259: ("C7", "", 0),
    260: ("C8", "", 0),
    262: ("C8", "", 0),
    268: ("C1", "", 0),
    272: ("C1", "", 0),
    275: ("C4", "", 0),
    278: ("C7", "", 0),
    279: ("C1", "", 0),
    280: ("C1", "", 0),
    282: ("C6", "", 0),
    283: ("C8", "", 0),
    284: ("C1", "", 0),
    285: ("C1", "", 0),
    286: ("C7", "", 0),
    287: ("C1", "", 0),
    289: ("C10", "", 0),
    290: ("C1", "", 0),
    291: ("C11", "Rural / Unstable Network", 0),
    292: ("C1", "", 0),
    293: ("C1", "", 0),
    296: ("C1", "", 0),
    297: ("C2", "", 0),
    303: ("C1", "", 0),
    307: ("C12", "", 0),
    308: ("C10", "", 0),
    309: ("C2", "", 0),
    310: ("C1", "", 0),
    311: ("C10", "", 0),
    312: ("C3", "Urban Professional", 0),
    321: ("C2", "", 0),
    322: ("C7", "", 0),
    324: ("C6", "", 0),
    328: ("C1", "", 0),
    330: ("C1", "", 0),
    336: ("C10", "", 0),
    337: ("C1", "", 0),
    341: ("C11", "", 0),
    342: ("C8", "", 0),
    348: ("C1", "", 0),
    349: ("C1", "", 0),
    359: ("C7", "", 0),
    361: ("C1", "", 0),
    365: ("C3", "Rural / Low-End Device", 0),
    366: ("C7", "Urban Professional", 0),
    373: ("C1", "", 0),
    374: ("C7", "", 0),
    375: ("C9", "", 0),
    377: ("C2", "", 0),
    378: ("C1", "", 0),
    380: ("C12", "", 1),
    381: ("C6", "", 0),
    384: ("C7", "", 0),
    386: ("C4", "", 0),
    389: ("C8", "", 0),
    391: ("C1", "", 0),
    392: ("C10", "", 0),
    394: ("C1", "", 0),
    395: ("C12", "", 0),
    396: ("C8", "Gen Z Student", 0),
    397: ("C11", "", 0),
    398: ("C1", "", 0),
    399: ("C4", "", 0),
    400: ("C7", "Urban Professional", 0),
    401: ("C2", "", 0),
    404: ("C1", "", 0),
    405: ("C4", "", 0),
    406: ("C10", "", 0),
    407: ("C10", "Rural / Unstable Network", 0),
    412: ("C1", "", 0),
    413: ("C10", "", 0),
    414: ("C12", "", 0),
    415: ("C4", "", 0),
    417: ("C6", "", 0),
    420: ("C7", "", 0),
    423: ("C6", "", 0),
    426: ("C4", "", 0),
    427: ("C10", "", 0),
    429: ("C1", "", 0),
    431: ("C1", "", 0),
    435: ("C1", "", 0),
    436: ("C10", "", 0),
    437: ("C12", "", 1),
    438: ("C9", "", 0),
    440: ("C1", "", 0),
    441: ("C8", "", 0),
    442: ("C7", "", 0),
    443: ("C10", "", 0),
    447: ("C7", "", 1),
    449: ("C5", "", 0),
    450: ("C5", "", 0),
    451: ("C7", "", 0),
    455: ("C6", "", 0),
    457: ("C5", "", 0),
    458: ("C1", "", 0),
    461: ("C4", "", 0),
    463: ("C1", "", 0),
    464: ("C2", "", 0),
    466: ("C4", "", 0),
    467: ("C8", "", 0),
    468: ("C1", "", 0),
    471: ("C7", "", 0),
    473: ("C4", "", 0),
    474: ("C1", "", 0),
    477: ("C4", "", 0),
    478: ("C1", "", 0),
    479: ("C10", "", 0),
    480: ("C4", "", 0),
    482: ("C1", "", 0),
    483: ("C4", "Diaspora", 0),
    484: ("C1", "", 0),
    485: ("C4", "", 0),
    486: ("C7", "", 0),
    487: ("C1", "", 0),
    488: ("C1", "", 0),
    489: ("C4", "", 0),
    490: ("C9", "", 0),
    492: ("C1", "", 0),
    493: ("C4", "", 0),
    496: ("C10", "", 0),
    499: ("C1", "", 0),
    500: ("C8", "Corporate Salary", 0),
    502: ("C12", "", 0),
    503: ("C1", "", 0),
    504: ("C4", "", 0),
    505: ("C1", "", 0),
    506: ("C6", "", 1),
    509: ("C1", "", 0),
    511: ("C1", "", 0),
    512: ("C8", "Gen Z / E-Wallet", 1),
    514: ("C10", "", 0),
    515: ("C1", "", 0),
    517: ("C1", "", 0),
    518: ("C1", "", 0),
    519: ("C11", "", 0),
    521: ("C11", "", 0),
    523: ("C10", "", 0),
    525: ("C7", "", 0),
    526: ("C4", "", 0),
    527: ("C1", "", 0),
    529: ("C12", "", 0),
    531: ("C1", "", 0),
    533: ("C1", "", 0),
    534: ("C1", "", 0),
    537: ("C10", "", 0),
    538: ("C7", "", 0),
    539: ("C4", "", 0),
    540: ("C7", "", 0),
    542: ("C1", "", 0),
    544: ("C8", "", 0),
    546: ("C4", "", 0),
    549: ("C12", "Diaspora", 0),
    550: ("C8", "", 0),
    551: ("C1", "", 0),
    552: ("C1", "", 0),
    557: ("C7", "", 0),
    565: ("C2", "", 0),
    566: ("C4", "", 1),
    568: ("C1", "", 0),
    570: ("C1", "", 0),
    573: ("C6", "Rural / Low-End Device", 1),
    574: ("C1", "", 0),
    575: ("C2", "", 1),
    576: ("C1", "", 0),
    577: ("C8", "Corporate Salary", 0),
    578: ("C1", "", 0),
    580: ("C1", "", 0),
    581: ("C10", "", 0),
    582: ("C1", "", 0),
    583: ("C10", "", 0),
    584: ("C10", "", 0),
    585: ("C2", "Urban Professional", 0),
    586: ("C7", "", 0),
    587: ("C1", "", 0),
    588: ("C4", "", 0),
    589: ("C1", "Urban Professional", 1),
    590: ("C1", "", 0),
    593: ("C11", "", 0),
    594: ("C1", "", 0),
    596: ("C7", "", 0),
    598: ("C2", "", 0),
    600: ("C1", "", 0),
    601: ("C10", "", 0),
    602: ("C9", "", 0),
    603: ("C4", "SME Owner", 0),
    604: ("C1", "", 0),
    606: ("C9", "", 0),
    608: ("C10", "", 0),
    613: ("C1", "", 0),
    614: ("C1", "", 0),
    615: ("C2", "", 0),
    616: ("C1", "", 0),
    617: ("C4", "", 0),
    618: ("C5", "", 0),
    619: ("C9", "", 0),
    620: ("C1", "", 0),
    622: ("C1", "", 0),
}


def main() -> None:
    with RAW_REVIEWS_PATH.open("r", encoding="utf-8") as f:
        reviews = json.load(f)

    assert len(reviews) == 623, f"Expected 623 reviews, got {len(reviews)}"

    neg_indices = {i for i, r in enumerate(reviews) if r["score"] in (1, 2)}
    coded_indices = set(NEGATIVE_CODING.keys())
    missing = sorted(neg_indices - coded_indices)
    extra = sorted(coded_indices - neg_indices)
    assert not missing, f"Missing negative review indices: {missing}"
    assert not extra, f"Extra non-negative indices coded: {extra}"

    OUT_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "review_id",
        "score",
        "date",
        "thumbs",
        "cause_code",
        "layer",
        "persona",
        "quote_flag",
    ]

    cause_counts: Counter[str] = Counter()
    layer_counts: Counter[int] = Counter()

    with OUT_CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for i, r in enumerate(reviews):
            score = int(r["score"])
            review_id = f"REV-{i + 1:03d}"
            if score in (1, 2):
                cause_code, persona, quote_flag = NEGATIVE_CODING[i]
                layer = CAUSE_TO_LAYER[cause_code]
                cause_counts[cause_code] += 1
                layer_counts[layer] += 1
            elif score == 3:
                cause_code, layer, persona, quote_flag = "NEUTRAL", "", "", 0
            else:
                cause_code, layer, persona, quote_flag = "POS", "", "", 0

            writer.writerow(
                {
                    "review_id": review_id,
                    "score": score,
                    "date": r["date"],
                    "thumbs": int(r["thumbs"]),
                    "cause_code": cause_code,
                    "layer": layer,
                    "persona": persona,
                    "quote_flag": quote_flag,
                }
            )

    n_neg = sum(layer_counts.values())
    print(f"Wrote {len(reviews)} rows to {OUT_CSV_PATH} ({n_neg} negative reviews coded)")
    print("\n--- Layer Distribution (Single-Label Primary Coding, n=309) ---")
    for lyr in (1, 2, 3):
        cnt = layer_counts[lyr]
        print(f"  Layer {lyr}: {cnt:3d} ({cnt / n_neg * 100:5.2f}%)")
    print("\n--- Cause Code Distribution (Primary Coding, n=309) ---")
    for code in sorted(CAUSE_TO_LAYER.keys(), key=lambda c: -cause_counts[c]):
        cnt = cause_counts[code]
        print(f"  {code:3s} (L{CAUSE_TO_LAYER[code]}): {cnt:3d} ({cnt / n_neg * 100:5.1f}%)")


if __name__ == "__main__":
    main()
