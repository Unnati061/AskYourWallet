"""Evaluate the actual CSV and manual resolution paths, without DB or API calls."""
import asyncio
import csv
import io
import json
import sys
import time
from pathlib import Path
from unittest.mock import patch, AsyncMock
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import clean, group, MAPPING, metrics
from app.services.transaction import parse_csv_statement, resolve_category

async def main():
    df = pd.read_csv(sys.argv[1])
    df["text"] = df.description.map(clean)
    df["label"] = df.category.replace(MAPPING)
    df = df[~df.category.isin(["Fees", "Income"]) & df.text.ne("")].copy()
    conflicts = df.groupby("text").label.nunique()
    df = df[~df.text.isin(conflicts[conflicts > 1].index)].drop_duplicates(["text", "label"]).reset_index(drop=True)
    _, test = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42).split(df, groups=df.description.map(group)))
    df = df.iloc[test]
    content = io.StringIO()
    writer = csv.writer(content)
    writer.writerow(["Date", "Description", "Amount"])
    for text in df.description:
        writer.writerow(["2026-01-01", text, "-100"])
    start = time.perf_counter()
    rows = parse_csv_statement(content.getvalue().encode())
    elapsed = time.perf_counter() - start
    with patch("app.services.transaction.categorize_merchant_with_llm", new=AsyncMock(return_value="Other")) as llm:
        manual = [await resolve_category(t) for t in df.description]
        calls = llm.await_count
    # Historic metric label Other represents abstention; runtime now stores NULL.
    pred = [r["category"] or "Other" for r in rows]
    manual = [c or "Other" for c in manual]
    assert len(rows) == len(df)
    assert pred == manual
    report = dict(csv=metrics(df.label, pred), manual_no_key=metrics(df.label, manual), csv_rows_per_second=len(rows)/elapsed, csv_total_seconds=elapsed, manual_llm_eligible_rows=calls, live_llm_evaluated=False)
    Path(sys.argv[2]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

asyncio.run(main())
