"""Select pipeline policy on validation; evaluate sealed external file afterwards.

No fitting or threshold selection uses final/test labels. Evaluation is offline.
"""
import argparse
import asyncio
import csv
import io
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch
import numpy as np
import pandas as pd
from sklearn.metrics import classification_report
from sklearn.model_selection import GroupShuffleSplit
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from experiment import clean, group, MAPPING, metrics
from app.services.categorization.rules import categorize_by_rules, categorize_safely
from app.services.categorization.ml import categorize_with_legacy_model, load_bank_model, predict_bank_probabilities

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "refinement"
old = {}
exec(subprocess.check_output(["git", "show", "e20a886:backend/app/services/categorization/rules.py"], cwd=ROOT).decode(), old)

def prepare(path):
    df = pd.read_csv(path)
    df["text"] = df.description.map(clean)
    df["label"] = df.category.replace(MAPPING)
    df = df[~df.category.isin(["Fees", "Income"]) & df.text.ne("")].copy()
    conflicts = df.groupby("text").label.nunique()
    return df[~df.text.isin(conflicts[conflicts > 1].index)].drop_duplicates(["text", "label"]).reset_index(drop=True)

def strict_rule(text):
    result = categorize_by_rules(text)
    # Multi-purpose retailers do not identify basket contents. Generic category
    # words and ambiguous processor references should go to the model/review.
    if result == "Groceries" and any(w in text.lower() for w in ["walmart", "wal-mart", "target", "costco"]):
        return None
    return result

def safe_rule(text):
    return categorize_safely(text)

def records(df):
    bank = load_bank_model()
    rows = []
    for text in df.description:
        prob = predict_bank_probabilities(text, bank)
        rows.append(dict(old_rule=old["categorize_by_rules"](text), rule=categorize_by_rules(text), strict=strict_rule(text), safe=safe_rule(text),
                         legacy=categorize_with_legacy_model(text), short=categorize_with_legacy_model(text) if len(clean(text).split()) <= 3 and not any(c in text for c in "[]*/") else None,
                         bank=bank["classes"][int(prob.argmax())] if prob is not None else None,
                         confidence=float(prob.max()) if prob is not None else 0))
    return rows

def predictions(rows, order, threshold):
    result = []
    for row in rows:
        votes = dict(row, bank=row["bank"] if row["confidence"] >= threshold else None)
        result.append(next((votes[k] for k in order if votes[k]), "Other"))
    return result

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path, required=True)
    p.add_argument("--final", type=Path)
    a = p.parse_args()
    OUT.mkdir(exist_ok=True)
    df = prepare(a.csv)
    tv, test = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42).split(df, groups=df.description.map(group)))
    tr, va = next(GroupShuffleSplit(n_splits=1, test_size=.25, random_state=43).split(df.iloc[tv], groups=df.iloc[tv].description.map(group)))
    validation = df.iloc[tv[va]]
    if not a.final:
        rows = records(validation)
        candidates = []
        for order in [("rule",), ("bank",), ("safe", "bank"), ("bank", "safe"), ("bank", "strict"), ("rule", "bank"), ("strict", "bank"), ("bank", "rule"), ("rule", "bank", "short"), ("rule", "short", "bank"), ("rule", "legacy", "bank")]:
            for threshold in ([.9] if "bank" not in order else [.8, .9, .95, .98, .99]):
                candidates.append(dict(order=order, threshold=threshold, **metrics(validation.label, predictions(rows, order, threshold))))
        eligible = [c for c in candidates if c["accepted_accuracy"] is not None and c["accepted_accuracy"] >= .95]
        # Reliability target first, then useful coverage; no test-driven selection.
        selected = max(eligible, key=lambda c:(c["coverage"], -len(c["order"]))) if eligible else max(candidates, key=lambda c:(c["accepted_accuracy"] or 0, c["coverage"]))
        report = dict(target_assigned_accuracy=.95, target_met=bool(eligible), selected=selected, candidates=candidates, final_evaluated=False, development_sha256=hashlib.sha256(a.csv.read_bytes()).hexdigest())
        (OUT / "selection.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
    else:
        selection = json.loads((OUT / "selection.json").read_text())
        assert selection["development_sha256"] == hashlib.sha256(a.csv.read_bytes()).hexdigest()
        # Entire external file remained unopened until validation policy was frozen.
        final = prepare(a.final)
        count = len(final)
        train_groups = set(df.iloc[tv[tr]].description.map(group))
        final = final[~final.text.isin(set(df.text)) & ~final.description.map(group).isin(train_groups)]
        assert len(final) > 0
        rows = records(final)
        chosen = selection["selected"]
        before = predictions(rows, ["old_rule", "legacy", "bank"], .9)
        after = predictions(rows, chosen["order"], chosen["threshold"])
        from app.services.transaction import parse_csv_statement, resolve_category
        content = io.StringIO()
        writer = csv.writer(content)
        writer.writerow(["Date", "Description", "Amount"])
        writer.writerows(["2026-01-01", t, "-100"] for t in final.description)
        actual_csv = [r["category"] for r in parse_csv_statement(content.getvalue().encode())]
        async def manual_replay():
            with patch("app.services.transaction.categorize_merchant_with_llm", new=AsyncMock(return_value="Other")):
                return [await resolve_category(t) for t in final.description]
        assert after == [c or "Other" for c in actual_csv] == [c or "Other" for c in asyncio.run(manual_replay())], "Runtime policy differs from selected policy"
        # Reviewed old test is reported separately and never called untouched.
        reviewed = df.iloc[test]
        reviewed_rows = records(reviewed)
        report = dict(final_sha256=hashlib.sha256(a.final.read_bytes()).hexdigest(), external_unique_before_exclusions=count,
                      external_evaluation_rows=len(final), final_group_count=final.description.map(group).nunique(),
                      before=metrics(final.label, before), after=metrics(final.label, after),
                      runtime_csv_manual_parity=True,
                      per_category=classification_report(final.label, after, labels=sorted(set(final.label)), output_dict=True, zero_division=0),
                      reviewed_test_before=metrics(reviewed.label, predictions(reviewed_rows,["old_rule","legacy","bank"],.9)),
                      reviewed_test_after=metrics(reviewed.label,predictions(reviewed_rows,chosen["order"],chosen["threshold"])),
                      reviewed_per_category=classification_report(reviewed.label,predictions(reviewed_rows,chosen["order"],chosen["threshold"]),labels=sorted(set(reviewed.label)),output_dict=True,zero_division=0),
                      limitations=["External file is synthetic v1, same publisher/generator family as v2; not independent real-world evidence.","First-token grouping does not guarantee merchant alias separation.","Final file is now consumed; subsequent tuning requires new final data.","Expense-only, no live LLM evaluation."])
        (OUT / "final_evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
