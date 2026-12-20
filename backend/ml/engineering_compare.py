"""Compare practical models on reused group-separated development data.

No private user data. Test results are exploratory (previously inspected).
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
import numpy as np
from scipy.special import expit
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.svm import LinearSVC
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1]),
    str(Path(__file__).resolve().parent),
]
from refine_pipeline import prepare
from experiment import group, metrics
from app.services.categorization.rules import categorize_safely
from app.services.categorization.ml import load_bank_model, predict_bank_probabilities


def calibrate(scores, truth, classes):
    models = [
        LogisticRegression(C=1).fit(scores[:, i : i + 1], (truth == c).astype(int))
        for i, c in enumerate(classes)
    ]
    return np.asarray([m.coef_[0, 0] for m in models]), np.asarray(
        [m.intercept_[0] for m in models]
    )


def probabilities(scores, a, b):
    p = expit(scores * a + b)
    return p / p.sum(axis=1, keepdims=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", type=Path, required=True)
    p.add_argument("--embeddings", action="store_true")
    args = p.parse_args()
    df = prepare(args.csv)
    tv, test = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(
            df, groups=df.description.map(group)
        )
    )
    ti, vi = next(
        GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=43).split(
            df.iloc[tv], groups=df.iloc[tv].description.map(group)
        )
    )
    train, val = tv[ti], tv[vi]
    fit, cal = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=81).split(
            df.iloc[train], groups=df.iloc[train].description.map(group)
        )
    )
    fit, cal = train[fit], train[cal]
    out = Path(__file__).resolve().parent / "engineering"
    out.mkdir(exist_ok=True)
    results = []
    artifacts = {}
    predictions = {}

    def assess(name, classes, predprobs, artifact=None):
        truth = df.label.to_numpy()
        classes = np.asarray(classes)
        labels = classes[predprobs.argmax(axis=1)]
        score = predprobs.max(axis=1)
        rules = np.asarray([categorize_safely(t) for t in df.description])

        def pred(ids, threshold):
            return [
                rules[i] or (labels[i] if score[i] >= threshold else "Other")
                for i in ids
            ]

        candidates = [
            dict(threshold=t, **metrics(truth[val], pred(val, t)))
            for t in [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99]
        ]
        eligible = [
            r
            for r in candidates
            if r["accepted_accuracy"] is not None and r["accepted_accuracy"] >= 0.95
        ]
        selected = max(eligible, key=lambda x: x["coverage"]) if eligible else None
        threshold = selected["threshold"] if selected else 1.01
        report = dict(
            name=name,
            raw_validation=metrics(truth[val], labels[val]),
            candidates=candidates,
            selected=selected,
            exploratory_test=metrics(truth[test], pred(test, threshold)),
            test_incorrect=int(
                sum(
                    a != "Other" and a != b
                    for a, b in zip(pred(test, threshold), truth[test])
                )
            ),
            per_category=classification_report(
                truth[test],
                pred(test, threshold),
                labels=sorted(set(truth[test])),
                output_dict=True,
                zero_division=0,
            ),
        )
        results.append(report)
        predictions[name] = predprobs
        if artifact and selected:
            artifact["threshold"] = threshold
            artifacts[name] = artifact
        print(
            json.dumps(
                {
                    k: v
                    for k, v in report.items()
                    if k not in ["candidates", "per_category"]
                }
            ),
            flush=True,
        )

    bank = load_bank_model()
    probs = np.asarray(
        [
            (
                p
                if (p := predict_bank_probabilities(t, bank)) is not None
                else np.ones(len(bank["classes"])) / len(bank["classes"])
            )
            for t in df.description
        ]
    )
    assess("existing_nb", bank["classes"], probs)
    for kind in ["word", "word_char"]:
        word = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=20000
        )
        v = (
            word
            if kind == "word"
            else FeatureUnion(
                [
                    ("word", word),
                    (
                        "char",
                        TfidfVectorizer(
                            analyzer="char_wb",
                            ngram_range=(3, 5),
                            sublinear_tf=True,
                            min_df=3,
                            max_features=25000,
                        ),
                    ),
                ]
            )
        )
        x = v.fit_transform(df.iloc[fit].text)
        clf = LinearSVC(C=1).fit(x, df.iloc[fit].label)
        a, b = calibrate(
            clf.decision_function(v.transform(df.iloc[cal].text)),
            df.iloc[cal].label.to_numpy(),
            clf.classes_,
        )
        q = probabilities(clf.decision_function(v.transform(df.text)), a, b)
        blocks = v.transformer_list if isinstance(v, FeatureUnion) else [("word", v)]
        artifact = dict(
            format_version=3,
            classes=clf.classes_.tolist(),
            coef=clf.coef_.tolist(),
            intercept=clf.intercept_.tolist(),
            calibration_a=a.tolist(),
            calibration_b=b.tolist(),
            blocks=[],
        )
        for _, block in blocks:
            artifact["blocks"].append(
                dict(
                    analyzer=block.analyzer,
                    ngram_range=list(block.ngram_range),
                    sublinear_tf=block.sublinear_tf,
                    vocabulary={k: int(i) for k, i in block.vocabulary_.items()},
                    idf=block.idf_.tolist(),
                )
            )
        assess("svm_" + kind, clf.classes_, q, artifact)
        if kind == "word_char":
            nb = predictions["existing_nb"]
            agreement = nb.argmax(axis=1) == q.argmax(axis=1)
            hybrid = (nb + q) / 2
            hybrid[~agreement] = 1 / len(clf.classes_)
            assess("nb_svm_agreement", clf.classes_, hybrid)
    embedding_status = "not requested"
    if args.embeddings:
        try:
            from fastembed import TextEmbedding

            data_hash = hashlib.sha256("\n".join(df.text).encode()).hexdigest()[:16]
            cache = Path(os.environ["TEMP"]) / ("wallet-minilm-" + data_hash + ".npy")
            if cache.exists():
                e = np.load(cache)
                assert len(e) == len(df)
            else:
                encoder = TextEmbedding(
                    model_name="sentence-transformers/all-MiniLM-L6-v2",
                    threads=2,
                    cache_dir=str(Path(os.environ["TEMP"]) / "wallet-model-cache"),
                )
                e = np.asarray(list(encoder.embed(df.text.tolist(), batch_size=128)))
                np.save(cache, e)
            clf = LogisticRegression(C=5, max_iter=600).fit(e[fit], df.iloc[fit].label)
            a, b = calibrate(
                clf.decision_function(e[cal]),
                df.iloc[cal].label.to_numpy(),
                clf.classes_,
            )
            q = probabilities(clf.decision_function(e), a, b)
            assess("minilm_logistic", clf.classes_, q)
            # Agreement ensemble uses no test-fitted weights.
            svm = predictions["svm_word_char"]
            agree = svm.argmax(axis=1) == q.argmax(axis=1)
            hybrid = (svm + q) / 2
            hybrid[~agree] = 1 / len(clf.classes_)
            assess("svm_minilm_agreement", clf.classes_, hybrid)
            embedding_status = "completed"
        except Exception as exc:
            embedding_status = f"{type(exc).__name__}: {exc}"
            print(embedding_status, flush=True)
    eligible = [r for r in results if r["selected"] is not None]
    winner = max(eligible, key=lambda r: r["selected"]["coverage"])["name"]
    report = dict(
        dataset_sha256=hashlib.sha256(args.csv.read_bytes()).hexdigest(),
        split=dict(
            fit=len(fit),
            calibration=len(cal),
            validation=len(val),
            exploratory_test=len(test),
        ),
        embedding_status=embedding_status,
        models=results,
        winner=winner,
        limitations=[
            "Reused synthetic US development data; no independent final or Indian real-world claim.",
            "Merchant grouping uses first-token proxy and may not separate aliases.",
            "Public model pretraining contamination is unknown.",
        ],
    )
    (out / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    # Candidate weights are scratch outputs, not shipped runtime artifacts.
    # Export remains reproducible without adding unused models to the repository.
    scratch = Path(os.environ["TEMP"]) / "wallet-candidate-models"
    scratch.mkdir(exist_ok=True)
    for name, artifact in artifacts.items():
        (scratch / (name + ".json")).write_text(
            json.dumps(artifact, separators=(",", ":")), encoding="utf-8"
        )
    print("WINNER", winner)


if __name__ == "__main__":
    main()
