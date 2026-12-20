"""Recreate the historical test split; score only unambiguously mapped labels."""
import argparse
import json
import sys
from pathlib import Path
import pandas as pd
from sklearn.model_selection import train_test_split
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.categorization.ml import categorize_with_model, categorize_with_legacy_model
from app.services.categorization.rules import categorize_by_rules
from experiment import metrics
from train import MAPPING

p = argparse.ArgumentParser()
p.add_argument("--csv", type=Path, required=True)
p.add_argument("--output", type=Path, required=True)
p.add_argument("--current", action="store_true")
a = p.parse_args()
df = pd.read_csv(a.csv).drop_duplicates()
df["Category"] = df.Category.str.strip()
df = df[df["Income/Expense"] == "Expense"]
counts = df.Category.value_counts()
df = df[df.Category.isin(counts[counts >= 15].index)].copy()
_, test = train_test_split(df.index, test_size=.2, random_state=42, stratify=df.Category)
df = df.loc[test].copy()
df["text"] = df.Note.fillna("").str.lower().str.strip()
model = categorize_with_model if a.current else categorize_with_legacy_model
df["prediction"] = [categorize_by_rules(t) or model(t) or "Other" for t in df.text]
scorable = df[df.Category.isin(MAPPING)].copy()
report = dict(all_test_rows=len(df), non_other_coverage=float(df.prediction.ne("Other").mean()), other_rate=float(df.prediction.eq("Other").mean()), unambiguously_mapped_rows=len(scorable), mapped_subset=metrics(scorable.Category.map(MAPPING), scorable.prediction), limitations="Full app-category accuracy cannot be inferred: ambiguous source labels must be independently relabelled. No LLM calls made. Historical random split contains repeated texts.")
a.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
