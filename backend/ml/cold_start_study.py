"""Preparation/top-3 study: only training/validation labels affect fitting or metrics."""

import hashlib
import asyncio
import json
import sys
from unittest.mock import AsyncMock, patch
from pathlib import Path
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB, ComplementNB
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1]),
    str(Path(__file__).resolve().parent),
]
from refine_pipeline import prepare
from experiment import group, metrics
from app.services.categorization.ml import load_bank_model, predict_bank_probabilities
from app.services.categorization.rules import categorize_safely
from app.services.categorization.indian import indian_category, ambiguous_refund
from app.services.categorization.suggestion_text import prepared_text


def main():
    path = Path(sys.argv[1])
    df = prepare(path)
    tv, _ = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(
            df, groups=df.description.map(group)
        )
    )
    ti, vi = next(
        GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=43).split(
            df.iloc[tv], groups=df.iloc[tv].description.map(group)
        )
    )
    train, val = df.iloc[tv[ti]].copy(), df.iloc[tv[vi]].copy()
    # Only train and validation are used below. No previously inspected test replay.
    truth = val.label.to_numpy()
    rules = [
        None if ambiguous_refund(t) else indian_category(t) or categorize_safely(t)
        for t in val.description
    ]
    model = load_bank_model()
    classes = np.asarray(model["classes"])
    known = []
    p = []
    for text in val.description:
        probs = predict_bank_probabilities(text, model)
        known.append(probs is not None)
        p.append(probs if probs is not None else np.ones(len(classes)) / len(classes))
    baseline = np.asarray(p)
    baseline_known = np.asarray(known)
    results = []
    review_mask = None
    suggestion_predictions = {}

    def assess(name, prob, available):
        nonlocal review_mask
        top = np.argsort(-prob, axis=1, kind="stable")[:, :3]
        labels = classes[top[:, 0]]
        predicted = [
            rules[i]
            or (labels[i] if available[i] and prob[i, top[i, 0]] >= 0.99 else "Other")
            for i in range(len(val))
        ]
        if review_mask is None:
            review_mask = np.asarray([c == "Other" for c in predicted])
        pending = review_mask
        has = available & pending
        hit = np.asarray([truth[i] in classes[top[i]] for i in range(len(val))])
        gates = []
        for mass in [0, 0.5, 0.7]:
            offered = has & (np.take_along_axis(prob, top, axis=1).sum(axis=1) >= mass)
            gates.append(
                dict(
                    min_top3_mass=mass,
                    offered=int(offered.sum()),
                    uncertain_rows=int(pending.sum()),
                    offer_rate=float(offered.sum() / pending.sum()),
                    top3_recall_all_uncertain=float(
                        (offered & hit).sum() / pending.sum()
                    ),
                    conditional_hit_rate=(
                        float(hit[offered].mean()) if offered.any() else None
                    ),
                )
            )
        per_category = {}
        for category in classes:
            mask = truth == category
            per_category[str(category)] = dict(
                rows=int(mask.sum()),
                no_known_features=int((mask & ~available).sum()),
                raw_top1_correct=int((mask & (labels == truth) & available).sum()),
                top3_correct=int((mask & hit & available).sum()),
                assigned=int(
                    sum(predicted[i] != "Other" for i in np.flatnonzero(mask))
                ),
            )
        report = dict(
            name=name,
            automatic=metrics(truth, predicted),
            incorrect=int(
                sum(a != "Other" and a != b for a, b in zip(predicted, truth))
            ),
            raw_model_accuracy=float((labels == truth).mean()),
            suggestions=gates,
            category_diagnostics=per_category,
            per_category=classification_report(
                truth,
                predicted,
                labels=sorted(set(truth)),
                output_dict=True,
                zero_division=0,
            ),
        )
        suggestion_predictions[name] = (top, prob, available)
        results.append(report)
        return report

    assess("existing_nb", baseline, baseline_known)
    from app.services.transaction import resolve_category

    async def replay():
        with patch(
            "app.services.transaction.categorize_merchant_with_llm",
            new=AsyncMock(return_value="Other"),
        ):
            return [await resolve_category(t) or "Other" for t in val.description]

    actual = asyncio.run(replay())
    actual_metrics = metrics(truth, actual)
    assert (
        actual_metrics == results[0]["automatic"]
    ), "Actual resolver differs from study baseline"
    train["prepared"] = train.description.map(prepared_text)
    val["prepared"] = val.description.map(prepared_text)
    conflicts = train.groupby("prepared").label.nunique()
    train = train[
        ~train.prepared.isin(conflicts[conflicts > 1].index) & train.prepared.ne("")
    ].drop_duplicates(["prepared", "label"])
    # Remove normalization-induced cross-partition duplicate texts from validation
    # features: no point in calling a repeated training phrase unseen evidence.
    overlap = val.prepared.isin(set(train.prepared)).to_numpy()
    for name, clf in [
        ("address_clean_nb", MultinomialNB(alpha=0.1)),
        ("address_clean_complement_nb", ComplementNB(alpha=0.5)),
    ]:
        vec = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=20000
        )
        x = vec.fit_transform(train.prepared)
        clf.fit(x, train.label)
        assert list(clf.classes_) == list(classes)
        features = vec.transform(val.prepared)
        q = clf.predict_proba(features)
        available = (np.asarray(features.getnnz(axis=1)) > 0) & ~overlap
        assess(name, q, available)
        if name == "address_clean_nb":
            artifact = dict(
                format_version=2,
                normalization="review_context_v1",
                classes=clf.classes_.tolist(),
                coef=clf.feature_log_prob_.tolist(),
                intercept=clf.class_log_prior_.tolist(),
                blocks=[
                    dict(
                        analyzer="word",
                        ngram_range=[1, 2],
                        sublinear_tf=True,
                        vocabulary={k: int(v) for k, v in vec.vocabulary_.items()},
                        idf=vec.idf_.tolist(),
                    )
                ],
            )
            runtime = dict(
                artifact, coef=clf.feature_log_prob_, intercept=clf.class_log_prior_
            )
            errors = [
                float(np.max(np.abs(actual - expected)))
                for text, expected in zip(val.description, q)
                if (actual := predict_bank_probabilities(text, runtime)) is not None
            ]
            assert max(errors) < 1e-10, max(errors)
            results[-1]["export_max_probability_error"] = max(errors)
            (Path(__file__).resolve().parent / "suggestion_text_model.json").write_text(
                json.dumps(artifact, separators=(",", ":")), encoding="utf-8"
            )
    suggestion_by_category = {}
    top, prob, available = suggestion_predictions["address_clean_nb"]
    offered = (
        available
        & review_mask
        & (np.take_along_axis(prob, top, axis=1).sum(axis=1) >= 0.5)
    )
    hit = np.asarray([truth[i] in classes[top[i]] for i in range(len(val))])
    from app.services.categorization.ml import load_suggestion_model, suggest_categories

    load_suggestion_model.cache_clear()
    actual_suggestions = [suggest_categories(t) for t in val.description]
    expected = [list(classes[top[i]]) if offered[i] else [] for i in range(len(val))]
    assert all(
        actual_suggestions[i] == expected[i] for i in range(len(val)) if review_mask[i]
    ), "Runtime suggestions differ from validation ranking"
    for category in classes:
        mask = (truth == category) & review_mask
        suggestion_by_category[str(category)] = dict(
            uncertain_rows=int(mask.sum()),
            offered=int((mask & offered).sum()),
            hits=int((mask & offered & hit).sum()),
            top3_recall=(
                float((mask & offered & hit).sum() / mask.sum()) if mask.any() else None
            ),
        )
    # New preparation changes the score scale: check thresholds on a tuning half
    # and confirm on disjoint validation groups, never on the inspected test set.
    tuning, confirmation = next(
        GroupShuffleSplit(n_splits=1, test_size=0.5, random_state=97).split(
            val, groups=val.description.map(group)
        )
    )
    threshold_checks = []

    def policy_metrics(name, default, thresholds, ids):
        top, q, available = suggestion_predictions[name]
        labels = classes[top[:, 0]]
        predicted = [
            rules[i]
            or (
                labels[i]
                if available[i]
                and q[i, top[i, 0]] >= thresholds.get(labels[i], default)
                else "Other"
            )
            for i in ids
        ]
        return dict(
            **metrics(truth[ids], predicted),
            incorrect=int(
                sum(a != "Other" and a != b for a, b in zip(predicted, truth[ids]))
            ),
        )

    for name in ["address_clean_nb", "address_clean_complement_nb"]:
        candidates = []
        for threshold in [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99]:
            candidates.append(
                dict(
                    threshold=threshold,
                    tuning=policy_metrics(name, threshold, {}, tuning),
                    confirmation=policy_metrics(name, threshold, {}, confirmation),
                )
            )
        eligible = [
            c
            for c in candidates
            if c["tuning"]["accepted_accuracy"] is not None
            and c["tuning"]["accepted_accuracy"] >= 0.95
        ]
        chosen = (
            max(eligible, key=lambda c: c["tuning"]["coverage"]) if eligible else None
        )
        top, q, available = suggestion_predictions[name]
        labels = classes[top[:, 0]]
        thresholds = {}
        for category in classes:
            options = []
            for threshold in [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99]:
                accepted = [
                    i
                    for i in tuning
                    if not rules[i]
                    and available[i]
                    and labels[i] == category
                    and q[i, top[i, 0]] >= threshold
                ]
                if len(accepted) >= 25 and np.mean(truth[accepted] == category) >= 0.95:
                    options.append((threshold, len(accepted)))
            thresholds[str(category)] = (
                max(options, key=lambda p: p[1])[0] if options else 1.01
            )
        threshold_checks.append(
            dict(
                model=name,
                global_candidates=candidates,
                tuning_selected_global=chosen,
                category_thresholds=thresholds,
                category_tuning=policy_metrics(name, 1.01, thresholds, tuning),
                category_confirmation=policy_metrics(
                    name, 1.01, thresholds, confirmation
                ),
            )
        )
    report = dict(
        dataset_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        train_rows=len(train),
        validation_rows=len(val),
        new_normalization_cross_partition_overlaps_suppressed=int(overlap.sum()),
        models=results,
        runtime_automatic_parity=True,
        runtime_suggestion_parity=True,
        suggestion_per_category=suggestion_by_category,
        new_preparation_threshold_checks=threshold_checks,
        decision="Do not change automatic model unless new preparation improves coverage by >=2pp at >=95% assigned accuracy. Suggestions require user confirmation and do not count as automatic coverage.",
        limitations=[
            "Reused synthetic validation only, not independent final or real Indian performance.",
            "Top-3 hit rate is not a measured reduction in review time.",
            "No amount/MCC features available; adding these without labels would not be supported.",
        ],
    )
    out = Path(__file__).resolve().parent / "cold_start"
    out.mkdir(exist_ok=True)
    (out / "validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                r["name"]: {
                    k: v
                    for k, v in r.items()
                    if k not in ["per_category", "category_diagnostics", "name"]
                }
                for r in results
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
