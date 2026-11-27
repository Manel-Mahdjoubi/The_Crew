"""
Quality checks for the processed SATIM datasets.

Re-derives facts from the original files and compares them with
data/processed/. Prints PASS/FAIL per check, writes the result to
data/processed/quality_checks.txt and exits with code 1 if any check fails.

Run from the repository root, after prepare_data.py:

    python backend/data/quality_checks.py
"""

import json
import re
import sys

import numpy as np
import pandas as pd

from prepare_data import (
    CHANNEL_COLUMNS, DATE_FORMAT, DATE_TIME_FORMAT, OUT_DIR, RAW_FILES, STATUSES,
    TRANSACTION_COLUMNS, add_history_features, sha256_of,
)

KEYS = ["merchant_id", "date"]
LABEL_ONLY_COLUMNS = ["is_anomaly", "anomaly_type"]
HISTORY_COLUMNS = [
    "history_days", "prev_day_count", "count_change_pct", "hist_mean_count_7d",
    "hist_mean_count_28d", "hist_std_count_28d", "hist_median_count_28d",
    "count_zscore_28d", "same_weekday_mean_count", "hist_rejection_rate_28d",
    "hist_mean_total_amount_28d", "hist_mean_unique_cards_28d",
]
# Shape of a masked card number, e.g. "1234 56** **** 7890".
PAN_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")

results = []


def check(name, passed, detail=""):
    results.append((name, bool(passed), detail))


def read(name):
    return pd.read_csv(OUT_DIR / name, dtype={"merchant_id": "string", "date": "string"})


def main():
    stats = json.loads((OUT_DIR / "cleaning_stats.json").read_text())
    clean = {"train": read("clean_train_transactions.csv"), "test": read("clean_test_transactions.csv")}
    md = {"train": read("train_merchant_day.csv"), "test": read("test_merchant_day.csv")}
    labels = read("clean_train_labels.csv")
    raw = {"train": pd.read_csv(RAW_FILES["train_transactions"], dtype=str),
           "test": pd.read_csv(RAW_FILES["test_transactions"], dtype=str)}

    # 1. Original files unchanged.
    for key, path in RAW_FILES.items():
        check(f"original {path.name} unchanged",
              sha256_of(path) == stats["raw_file_sha256_before"][key])

    for split in ("train", "test"):
        tx, r = clean[split], raw[split]

        # 2. Duplicates: exactly the raw exact-duplicate lines were removed.
        raw_lines = pd.Series(r.index + 2)
        dup_lines = set(raw_lines[r.duplicated(subset=TRANSACTION_COLUMNS, keep="first")])
        expected_lines = set(raw_lines) - dup_lines
        check(f"{split}: removed rows are exactly the {len(dup_lines)} exact duplicates",
              set(tx["source_line"]) == expected_lines and len(tx) == len(expected_lines))
        check(f"{split}: no duplicate transaction_id", tx["transaction_id"].is_unique)
        content = [c for c in tx.columns if c not in ("transaction_id", "source_line")]
        check(f"{split}: no duplicate rows in cleaned transactions",
              not tx.duplicated(subset=content).any(),
              f"{tx.duplicated(subset=content).sum()} rows identical apart from id")

        # 3. Nothing was silently dropped or invented.
        kept = r.loc[[l - 2 for l in sorted(expected_lines)]].reset_index(drop=True)
        tx_sorted = tx.sort_values("source_line").reset_index(drop=True)
        original = pd.to_numeric(kept["amount"])
        cleaned = tx_sorted["amount"]
        # D-030: amount = |original amount|; missing stays missing, 0 stays 0.
        same_amount = (original.isna().equals(cleaned.isna())
                       and np.allclose(original.abs().dropna(), cleaned.dropna(), rtol=0, atol=1e-9))
        check(f"{split}: amounts equal the absolute original amounts (missing kept missing)", same_amount)
        check(f"{split}: amount_is_negative marks exactly the originally negative amounts",
              ((original < 0).astype(int).values == tx_sorted["amount_is_negative"].values).all(),
              f"{int((original < 0).sum())} converted")
        check(f"{split}: amount_is_zero and amount_is_missing match the originals",
              ((original == 0).astype(int).values == tx_sorted["amount_is_zero"].values).all()
              and (original.isna().astype(int).values == tx_sorted["amount_is_missing"].values).all())
        check(f"{split}: no negative amount remains in cleaned transactions",
              not (cleaned < 0).any(), f"{int((cleaned < 0).sum())} negative")
        check(f"{split}: statuses identical to originals",
              (kept["transaction_status"].values == tx_sorted["transaction_status"].values).all())
        channel_ok = (kept["payment_channel"].fillna("Unknown").values == tx_sorted["payment_channel"].values).all()
        check(f"{split}: channels identical to originals (missing -> Unknown)", channel_ok)
        orig_cat = kept["merchant_category"]
        check(f"{split}: non-missing categories unchanged",
              (orig_cat.dropna().values == tx_sorted.loc[orig_cat.notna(), "merchant_category"].values).all())

        # 4. Dates valid.
        ts = pd.to_datetime(tx["transaction_date"], format=DATE_TIME_FORMAT, errors="coerce")
        check(f"{split}: all transaction_date values valid", ts.notna().all())
        check(f"{split}: date column matches transaction_date",
              (ts.dt.strftime(DATE_FORMAT) == tx["date"]).all())
        md_dates = pd.to_datetime(md[split]["date"], format=DATE_FORMAT, errors="coerce")
        check(f"{split}: all merchant-day dates valid", md_dates.notna().all())

        # 5. Merchant-day keys unique.
        check(f"{split}: merchant-day keys unique", not md[split].duplicated(KEYS).any())

        # 6. Zero-activity days preserved and calendar complete.
        m = md[split]
        complete = True
        for merchant, g in m.groupby("merchant_id"):
            d = pd.to_datetime(g["date"]).sort_values()
            if not (d.diff().dropna() == pd.Timedelta(days=1)).all() or d.max() != md_dates.max():
                complete = False
        check(f"{split}: calendar has every day per merchant up to period end", complete)
        active_keys = set(zip(tx["merchant_id"], tx["date"]))
        zero_keys = set(zip(m["merchant_id"], m["date"])) - active_keys
        flagged_zero = set(zip(m.loc[m["has_activity"] == 0, "merchant_id"],
                               m.loc[m["has_activity"] == 0, "date"]))
        check(f"{split}: zero-activity days preserved ({len(zero_keys)})",
              zero_keys == flagged_zero and (m.loc[m["has_activity"] == 0, "transaction_count"] == 0).all())
        check(f"{split}: every merchant-day with transactions is present",
              active_keys <= set(zip(m["merchant_id"], m["date"])))

        # 7. Aggregates reconcile with transactions.
        check(f"{split}: sum of transaction_count equals cleaned rows",
              m["transaction_count"].sum() == len(tx))
        status_sum = sum(m[f"{s.lower()}_count"] for s in STATUSES)
        check(f"{split}: status counts add up to transaction_count",
              (status_sum == m["transaction_count"]).all())
        channel_sum = sum(m[c] for c in CHANNEL_COLUMNS.values())
        check(f"{split}: channel counts add up to transaction_count",
              (channel_sum == m["transaction_count"]).all())
        check(f"{split}: total_amount reconciles with transaction amounts",
              abs(m["total_amount"].sum() - tx["amount"].sum()) < 0.05,
              f"{m['total_amount'].sum():.2f} vs {tx['amount'].sum():.2f}")
        accepted_tx = tx[tx["transaction_status"] == "Accepted"]
        check(f"{split}: accepted_amount reconciles with Accepted transaction amounts",
              abs(m["accepted_amount"].sum() - accepted_tx["amount"].sum()) < 0.05,
              f"{m['accepted_amount'].sum():.2f} vs {accepted_tx['amount'].sum():.2f}")
        amount_columns = ["total_amount", "accepted_amount", "average_amount", "median_amount",
                          "min_amount", "max_amount", "hist_mean_total_amount_28d"]
        negative_md = int((m[amount_columns] < 0).sum().sum())
        check(f"{split}: no negative merchant-day amount figures", negative_md == 0, f"{negative_md} negative")
        check(f"{split}: negative_amount_count reconciles with amount_is_negative",
              m["negative_amount_count"].sum() == tx["amount_is_negative"].sum(),
              f"{int(tx['amount_is_negative'].sum())} transactions")
        no_activity = m["has_activity"] == 0
        check(f"{split}: rates are empty (not 0) on zero-activity days",
              m.loc[no_activity, ["rejection_rate", "cancellation_rate", "refund_rate"]].isna().all().all())

    # 8. No masked_pan anywhere in processed outputs.
    leaked = []
    for path in OUT_DIR.iterdir():
        if path.suffix in (".csv", ".json", ".txt"):
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".csv" and "masked_pan" in text.splitlines()[0]:
                leaked.append(f"{path.name}: column header")
            if PAN_PATTERN.search(text):
                leaked.append(f"{path.name}: card-number pattern")
    check("no masked_pan column or card numbers in processed files", not leaked, "; ".join(leaked))

    # 9. Train/test schema compatibility.
    check("clean transactions: train and test have identical columns",
          list(clean["train"].columns) == list(clean["test"].columns))
    train_feature_cols = [c for c in md["train"].columns if c not in LABEL_ONLY_COLUMNS]
    check("merchant-day: test columns = train columns minus label columns",
          list(md["test"].columns) == train_feature_cols)
    kind = lambda s: "number" if pd.api.types.is_numeric_dtype(s) else "text"
    mismatched = [c for c in train_feature_cols if kind(md["train"][c]) != kind(md["test"][c])]
    check("merchant-day: train and test column types compatible", not mismatched, ", ".join(mismatched))
    check("merchant-day: test file has no label columns",
          not set(LABEL_ONLY_COLUMNS) & set(md["test"].columns))

    # 10. Labels correctly joined.
    raw_labels = pd.read_csv(RAW_FILES["train_labels"], dtype={"merchant_id": "string", "date": "string"})
    check("clean labels identical to original labels", raw_labels.equals(labels))
    joined = md["train"][KEYS + LABEL_ONLY_COLUMNS].merge(
        labels, on=KEYS, how="outer", suffixes=("_md", "_lab"), indicator=True)
    check("labels: every label key matches exactly one merchant-day (and vice versa)",
          (joined["_merge"] == "both").all() and len(joined) == len(labels))
    check("labels: is_anomaly and anomaly_type match after join",
          (joined["is_anomaly_md"] == joined["is_anomaly_lab"]).all()
          and (joined["anomaly_type_md"] == joined["anomaly_type_lab"]).all(),
          f"{int(md['train']['is_anomaly'].sum())} anomaly days")

    # 11. Test template unchanged and matches the test merchant-day keys.
    check("clean_test_template.csv byte-identical to y_pred_template.csv",
          sha256_of(OUT_DIR / "clean_test_template.csv") == sha256_of(RAW_FILES["test_template"]))
    template = read("clean_test_template.csv")
    check("test merchant-day keys = template keys",
          set(zip(template["merchant_id"], template["date"])) == set(zip(md["test"]["merchant_id"], md["test"]["date"]))
          and len(template) == len(md["test"]), f"{len(template)} template rows")

    # 12. No future leakage: recomputing history with data cut at day d gives
    #     the same values on day d as the full files.
    full = pd.concat([md["train"].drop(columns=LABEL_ONLY_COLUMNS), md["test"]], ignore_index=True)
    base = full.drop(columns=HISTORY_COLUMNS)
    all_dates = sorted(full["date"].unique())
    cutoffs = [all_dates[10], all_dates[45], all_dates[53], all_dates[54], all_dates[62], all_dates[-1]]
    leak_free = True
    for cutoff in cutoffs:
        truncated = add_history_features(base[base["date"] <= cutoff].copy())
        a = truncated[truncated["date"] == cutoff].set_index("merchant_id")[HISTORY_COLUMNS].round(4)
        b = full[full["date"] == cutoff].set_index("merchant_id")[HISTORY_COLUMNS].sort_index()
        a = a.sort_index()
        if not np.allclose(a.to_numpy(float), b.to_numpy(float), equal_nan=True, atol=1e-3):
            leak_free = False
    check("history features use past data only (recomputed at 6 cut-off dates)", leak_free,
          ", ".join(cutoffs))

    # 13. Baselines exclude the current day itself: changing day d's values must
    #     not change its historical references. (count_change_pct and
    #     count_zscore_28d intentionally compare day d with its baseline.)
    baseline_columns = [c for c in HISTORY_COLUMNS if c not in ("count_change_pct", "count_zscore_28d")]
    cutoff = all_dates[40]
    truncated = base[base["date"] <= cutoff].copy()
    before = add_history_features(truncated.copy())
    today = truncated["date"] == cutoff
    truncated.loc[today, ["transaction_count", "declined_count", "total_amount", "unique_cards"]] *= 10
    after = add_history_features(truncated)
    sel = lambda df: df[df["date"] == cutoff].sort_values("merchant_id")[baseline_columns].to_numpy(float)
    check("historical baselines do not use the current day's values",
          np.allclose(sel(before), sel(after), equal_nan=True), cutoff)

    # ---- Report ----
    lines = [f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else "")
             for name, ok, detail in results]
    passed = sum(ok for _, ok, _ in results)
    lines.append(f"\n{passed}/{len(results)} checks passed")
    report = "\n".join(lines)
    print(report)
    (OUT_DIR / "quality_checks.txt").write_text(report + "\n", encoding="utf-8")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
