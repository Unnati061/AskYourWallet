"""Leakage-aware experiments. Raw data is supplied locally, never user databases.

python backend/ml/experiment.py --csv PATH --output DIRECTORY
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupShuffleSplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.categorization.ml import categorize_with_legacy_model as categorize_with_model, predict_bank_probabilities
from app.services.categorization.rules import categorize_by_rules
from app.services.categorization.normalization import clean

MAPPING = {"Restaurants": "Dining", "Transportation": "Transport",
           "Subscription": "Subscriptions", "Mortgage": "Housing", "Rent": "Housing"}
def group(text):
    # Conservative first-token proxy: combines many unrelated merchants rather
    # than leaking numeric/POS variants. Not a verified merchant identifier.
    tokens = clean(text).split()
    return tokens[0] if tokens else "empty"

def metrics(y, pred):
    y, pred = np.asarray(y), np.asarray(pred)
    accepted = pred != "Other"
    return dict(rows=len(y), accuracy=float(accuracy_score(y, pred)),
                macro_f1=float(f1_score(y, pred, labels=sorted(set(y)), average="macro", zero_division=0)),
                coverage=float(accepted.mean()), other_rate=float((~accepted).mean()),
                accepted_accuracy=float((y[accepted] == pred[accepted]).mean()) if accepted.any() else None)

def features(kind):
    word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=20000)
    char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=3, max_features=25000)
    return word if kind == "word" else char if kind == "char" else FeatureUnion([("word", word), ("char", char)])

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    df = pd.read_csv(a.csv)
    raw_count = len(df)
    df["text"] = df.description.map(clean)
    df["label"] = df.category.replace(MAPPING)
    # Fees have no app equivalent; Income is handled using transaction direction.
    df = df[~df.category.isin(["Fees", "Income"]) & df.text.ne("")].copy()
    conflicts = df.groupby("text").label.nunique()
    conflicting = set(conflicts[conflicts > 1].index)
    df = df[~df.text.isin(conflicting)].drop_duplicates(["text", "label"]).reset_index(drop=True)
    df["group"] = df.description.map(group)
    trainval, test = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42).split(df, groups=df.group))
    tr, va = next(GroupShuffleSplit(n_splits=1, test_size=.25, random_state=43).split(df.iloc[trainval], groups=df.iloc[trainval].group))
    train, val = trainval[tr], trainval[va]
    assert not (set(df.iloc[train].group) & set(df.iloc[test].group))
    assert not (set(df.iloc[val].group) & set(df.iloc[test].group))
    baseline = {}
    for name, ids in [("validation", val), ("test", test)]:
        rows = df.iloc[ids]
        rules = [categorize_by_rules(t) for t in rows.description]
        old = [r or categorize_with_model(t) or "Other" for r, t in zip(rules, rows.description)]
        baseline[name] = {"rules": metrics(rows.label, [r or "Other" for r in rules]), "old_offline_pipeline": metrics(rows.label, old)}
    experiments, fitted = [], []
    for kind, algorithm in [("word", "lr"), ("char", "lr"), ("union", "lr"), ("word", "nb")]:
        vec = features(kind)
        x = vec.fit_transform(df.iloc[train].text)
        clf = (LogisticRegression(C=4, max_iter=600) if algorithm == "lr" else MultinomialNB(alpha=.1)).fit(x, df.iloc[train].label)
        probs = clf.predict_proba(vec.transform(df.iloc[val].text))
        labels = clf.classes_[probs.argmax(axis=1)]
        candidates = []
        for threshold in [.2, .3, .4, .5, .6, .7, .8, .9]:
            pred = np.where(probs.max(axis=1) >= threshold, labels, "Other")
            m = metrics(df.iloc[val].label, pred)
            candidates.append(dict(threshold=threshold, **m))
        eligible = [c for c in candidates if c["accepted_accuracy"] is not None and c["accepted_accuracy"] >= .9]
        choice = max(eligible, key=lambda c: c["coverage"]) if eligible else dict(threshold=1.01, coverage=0)
        experiments.append(dict(features=kind, classifier=algorithm, raw_validation=metrics(df.iloc[val].label, labels), candidates=candidates, selected=choice))
        fitted.append((vec, clf))
        print(json.dumps(experiments[-1]), flush=True)
    # Selection exclusively on validation coverage subject to 90% precision.
    winner = max(range(len(experiments)), key=lambda i: experiments[i]["selected"]["coverage"])
    vec, clf = fitted[winner]
    threshold = experiments[winner]["selected"]["threshold"]
    results = {}
    for name, ids in [("validation", val), ("test", test)]:
        rows = df.iloc[ids]
        start = time.perf_counter()
        probs = clf.predict_proba(vec.transform(rows.text))
        labels = clf.classes_[probs.argmax(axis=1)]
        selective = np.where(probs.max(axis=1) >= threshold, labels, "Other")
        pipeline = [categorize_by_rules(t) or categorize_with_model(t) or m for t, m in zip(rows.description, selective)]
        results[name] = dict(raw_model=metrics(rows.label, labels), selective_model=metrics(rows.label, selective), offline_pipeline=metrics(rows.label, pipeline), batch_model_ms_per_row=(time.perf_counter()-start)*1000/len(rows))
    blocks = vec.transformer_list if isinstance(vec, FeatureUnion) else [(experiments[winner]["features"], vec)]
    artifact = dict(format_version=2, classes=clf.classes_.tolist(), category_mapping={c:c for c in clf.classes_}, threshold=threshold, normalization="bank_v2", blocks=[], coef=(clf.coef_ if hasattr(clf, "coef_") else clf.feature_log_prob_).tolist(), intercept=(clf.intercept_ if hasattr(clf, "intercept_") else clf.class_log_prior_).tolist())
    if artifact:
        for _, v in blocks:
            artifact["blocks"].append(dict(analyzer=v.analyzer, ngram_range=list(v.ngram_range), sublinear_tf=v.sublinear_tf, vocabulary={k:int(i) for k,i in v.vocabulary_.items()}, idf=v.idf_.tolist()))
        runtime = dict(artifact, coef=np.asarray(artifact["coef"]), intercept=np.asarray(artifact["intercept"]))
        probes = df.iloc[test].description.tolist() + ["hair cut", "mobile recharge", "", "unseenxyz"]
        expected = clf.predict_proba(vec.transform([clean(t) for t in probes]))
        errors = [float(np.max(np.abs(actual-p))) for t,p in zip(probes, expected) if (actual := predict_bank_probabilities(t, runtime)) is not None]
        assert max(errors) < 1e-10, max(errors)
        results["export_max_probability_error"] = max(errors)
    report = dict(dataset="https://huggingface.co/datasets/DoDataThings/us-bank-transaction-categories-v2", sha256=hashlib.sha256(a.csv.read_bytes()).hexdigest(), raw_rows=raw_count, retained_unique_rows=len(df), conflicting_texts_excluded=len(conflicting), split={n:dict(rows=len(ids), groups=df.iloc[ids].group.nunique(), labels=df.iloc[ids].label.value_counts().to_dict()) for n,ids in [("train",train),("validation",val),("test",test)]}, split_method="First normalized token group proxy, GroupShuffleSplit seeds 42/43, no refit", baseline=baseline, experiments=experiments, winner=winner, results=results, limitations=["Synthetic US data; not evidence of accuracy on real Indian statements.", "Merchant grouping is a conservative first-token proxy, not verified entities; alias leakage remains possible.", "No live LLM calls: measured offline CSV/no-key pipeline only.", "No Gifts & Donations training examples; fees excluded because no canonical equivalent.", "Existing rules differ from dataset taxonomy (e.g. Netflix Entertainment versus Subscriptions).", "Confidence is not a calibrated probability of correctness."])
    a.output.mkdir(parents=True, exist_ok=True)
    (a.output / "experiment.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if artifact:
        (a.output.parent / "bank_text_model.json").write_text(json.dumps(artifact, separators=(",", ":")), encoding="utf-8")
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    main()
