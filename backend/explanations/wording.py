"""
Wording rules for explanations: a draft of the B4 Explanation Standard,
enforced by code.

Rules
-----
1. Operational vocabulary only: activity drop, unusual surge, rejection
   increase, interruption, atypical behaviour, possible shared incident.
   FORBIDDEN_TERMS can never appear; `check_wording` raises if they do.
2. Every number comes from the data. Each one is shown next to its normal
   reference and says how that reference was calculated.
3. No proven cause is claimed. Causes use "may indicate", "is consistent
   with" or "a possible explanation is". `check_wording` rejects
   "caused by" and "because of".
4. Say when evidence is weak: few payments, a new merchant, a public holiday.
5. End with one concrete next step.
6. No card data (only the aggregate count of distinct cards), and no
   currency symbol, since the data does not state the currency.
"""

import re

import pandas as pd

FORBIDDEN_TERMS = [
    "fraud", "fraudulent", "fraudster", "scam", "theft", "stolen", "criminal",
    "suspicious", "attack", "hacked", "hacker", "laundering", "masked_pan",
]
FORBIDDEN_CLAIMS = ["caused by", "because of", "the cause is", "root cause is", "proves", "definitely"]
_PATTERN = re.compile(r"\b(" + "|".join(map(re.escape, FORBIDDEN_TERMS + FORBIDDEN_CLAIMS)) + r")\b", re.IGNORECASE)

SIGNAL_LABELS = {
    "S1": "activity drop",
    "S2": "unusual surge",
    "S3": "rejection increase",
    "S4": "activity interruption",
    "S5": "atypical behaviour",
}


def check_wording(text: str) -> str:
    match = _PATTERN.search(text)
    if match:
        raise ValueError(f"explanation uses a forbidden term or claim: '{match.group(0)}'")
    return text


# --- formatting -------------------------------------------------------------

def day(date) -> str:
    """'Sunday 18 October 2026'"""
    d = pd.Timestamp(date)
    return f"{d:%A} {d.day} {d:%B %Y}"


def short_day(date) -> str:
    d = pd.Timestamp(date)
    return f"{d.day} {d:%b}"


def count(x) -> str:
    """Whole numbers as-is; references to one decimal below 10, else rounded."""
    if x is None or pd.isna(x):
        return "n/a"
    if float(x).is_integer():
        return f"{int(x):,}"
    return f"{x:.1f}" if abs(x) < 10 else f"{round(x):,}"


def amount(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:,.0f}"


def pct(rate) -> str:
    """A rate (0-1) as a percentage."""
    if rate is None or pd.isna(rate):
        return "n/a"
    value = 100 * rate
    return f"{value:.1f}%" if 0 < value < 10 else f"{value:.0f}%"


def change(observed, reference) -> str:
    """'-60%', '+150%' or '3.5 times the usual level'."""
    if reference is None or pd.isna(reference) or reference == 0:
        return ""
    ratio = observed / reference
    if ratio >= 2.5:
        return f"{ratio:.1f} times the usual level"
    return f"{100 * (ratio - 1):+.0f}%"


def points(observed, reference) -> str:
    return f"{100 * (observed - reference):+.0f} percentage points"


def n(k, noun) -> str:
    """'1 payment', '3 payments'"""
    k = int(k)
    return f"{k:,} {noun}" if k == 1 else f"{k:,} {noun}s"


def join(items) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
