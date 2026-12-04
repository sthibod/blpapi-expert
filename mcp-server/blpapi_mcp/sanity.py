"""Cheap plausibility flags on a bdp result. No extra Bloomberg calls.

These are prompts to look closer, not verdicts. Two checks:

1. Peer outliers on ratio-like fields: with three or more securities in
   one call, a value under half or over double the group median is
   flagged, as is a negative or zero P/E.
2. Mixed units on money-like fields: Bloomberg returns some fields in
   raw currency units (CUR_MKT_CAP) and others in millions
   (CRNCY_ADJ_MKT_CAP, most fundamentals). When two money-like fields
   for the same security differ by 10,000x or more, the call is flagged.
"""

from __future__ import annotations

import re
from statistics import median

RATIO_LIKE = re.compile(r"(RATIO|_PE\b|^PE_|P_E|YIELD|MARGIN|EV_TO|PX_TO|_TO_|ROE|ROA|ROIC)")
PE_LIKE = re.compile(r"(PE_RATIO|_PE\b|^PE_|P_E)")
MONEY_LIKE = re.compile(r"(MKT_CAP|ENTERPRISE_VALUE|SALES|REV|EBITDA|EBIT\b|INCOME|CASH|DEBT|ASSETS)")


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def check(rows: list[dict], fields: list[str]) -> list[str]:
    flags: list[str] = []

    for f in fields:
        if not RATIO_LIKE.search(f.upper()):
            continue
        vals = {r["security"]: _num(r.get(f)) for r in rows}
        vals = {s: v for s, v in vals.items() if v is not None}
        if PE_LIKE.search(f.upper()):
            for s, v in vals.items():
                if v <= 0:
                    flags.append(f"{s} {f} = {v:g}: zero or negative P/E usually means "
                                 f"negative earnings; it is not a cheap valuation.")
        positives = [v for v in vals.values() if v > 0]
        if len(positives) >= 3:
            med = median(positives)
            for s, v in vals.items():
                if v > 0 and (v < med / 2 or v > med * 2):
                    how = ("pull BEST_EPS and PX_LAST and recompute"
                           if PE_LIKE.search(f.upper()) else "recompute it from its inputs")
                    flags.append(f"{s} {f} = {v:.4g} vs a peer median of {med:.4g} in this "
                                 f"request: an outlier. Check it ({how}) or cross-check "
                                 f"another source before relying on it.")

    money = [f for f in fields if MONEY_LIKE.search(f.upper())]
    if len(money) >= 2:
        for r in rows:
            vals = {f: abs(_num(r.get(f))) for f in money if _num(r.get(f))}
            if len(vals) >= 2 and max(vals.values()) / min(vals.values()) >= 1e4:
                big = max(vals, key=vals.get)
                small = min(vals, key=vals.get)
                flags.append(f"{r['security']}: {big} and {small} differ by "
                             f"{vals[big] / vals[small]:,.0f}x. Bloomberg reports some fields in "
                             f"raw units and others in millions; confirm the scale before "
                             f"comparing them.")
    return flags
