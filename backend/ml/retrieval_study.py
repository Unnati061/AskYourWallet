"""New hypothesis: local public-example neighbor purity, validation only, no service."""

import hashlib
import json
import os
import sys
import time
import tracemalloc
from pathlib import Path
import numpy as np
from sklearn.neighbors import NearestNeighbors
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1]),
    str(Path(__file__).resolve().parent),
]
from refine_pipeline import prepare
from experiment import group, metrics
from app.services.categorization.rules import categorize_safely
from app.services.categorization.indian import indian_category, ambiguous_refund


def main():
    path = Path(sys.argv[1])
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert (
        digest == "0424aed6e76f74a5b3b1ff61ccec43bc321622e6806da353b910b3b2c8108f6e"
    ), "Use the recorded PUBLIC dataset only"
    df = prepare(path)
    tv, _ = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(
            df, groups=df.description.map(group)
        )
    )
    tr, va = next(
        GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=43).split(
            df.iloc[tv], groups=df.iloc[tv].description.map(group)
        )
    )
    train, val = tv[tr], tv[va]
    cache = Path(os.environ["TEMP"]) / "wallet-minilm-public-cache.npy"
    if not cache.exists():
        raise RuntimeError(
            "Public embedding cache unavailable; do not download or use a paid service automatically."
        )
    e = np.load(cache)
    assert e.shape == (len(df), 384)
    tracemalloc.start()
    start = time.perf_counter()
    index = NearestNeighbors(
        n_neighbors=5, metric="cosine", algorithm="brute", n_jobs=2
    ).fit(e[train])
    distances = []
    neighbors = []
    for i in range(0, len(val), 128):
        d, n = index.kneighbors(e[val[i : i + 128]])
        distances.extend(d)
        neighbors.extend(n)
    elapsed = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    similarities = 1 - np.asarray(distances)
    neighbor_labels = df.iloc[train].label.to_numpy()[np.asarray(neighbors)]
    truth = df.iloc[val].label.to_numpy()
    rules = [
        None if ambiguous_refund(t) else indian_category(t) or categorize_safely(t)
        for t in df.iloc[val].description
    ]
    tuning, confirmation = next(
        GroupShuffleSplit(n_splits=1, test_size=0.5, random_state=97).split(
            df.iloc[val], groups=df.iloc[val].description.map(group)
        )
    )

    def evaluate(threshold, k, ids, detailed=False):
        predictions = []
        for i in ids:
            labels = neighbor_labels[i, :k]
            accept = similarities[i, 0] >= threshold and len(set(labels)) == 1
            predictions.append(rules[i] or (labels[0] if accept else "Other"))
        result = dict(
            **metrics(truth[ids], predictions),
            incorrect=int(
                sum(a != "Other" and a != b for a, b in zip(predictions, truth[ids]))
            )
        )
        if detailed:
            result["per_category"] = classification_report(
                truth[ids], predictions, labels=sorted(set(truth[ids])),
                output_dict=True, zero_division=0,
            )
        return result

    candidates = []
    for k in [1, 3, 5]:
        for threshold in [0.7, 0.8, 0.85, 0.9, 0.95]:
            candidates.append(
                dict(
                    k=k,
                    minimum_similarity=threshold,
                    tuning=evaluate(threshold, k, tuning),
                )
            )
    eligible = [
        r
        for r in candidates
        if r["tuning"]["accepted_accuracy"] is not None
        and r["tuning"]["accepted_accuracy"] >= 0.95
    ]
    selected = (
        max(eligible, key=lambda r: r["tuning"]["coverage"]) if eligible else None
    )
    if selected:
        selected = dict(
            selected,
            confirmation=evaluate(
                selected["minimum_similarity"], selected["k"], confirmation, detailed=True
            ),
        )
    out = Path(__file__).resolve().parent / "product"
    out.mkdir(exist_ok=True)
    report = dict(
        dataset_sha256=digest,
        embedding_cache_sha256=hashlib.sha256(cache.read_bytes()).hexdigest(),
        train_rows=len(train),
        validation_rows=len(val),
        candidates=candidates,
        selected=selected,
        resources=dict(
            validation_retrieval_seconds=elapsed,
            ms_per_row=elapsed * 1000 / len(val),
            embedding_index_bytes=int(e[train].nbytes),
            python_peak_bytes=peak,
        ),
        limitations=[
            "Reused synthetic validation, not final or real Indian performance.",
            "Cached public MiniLM rows follow the recorded dataset/order; no private examples used.",
            "Neighbor source labels are not independently human-verified.",
            "First-token proxy does not ensure alias separation.",
            "tracemalloc excludes native allocations.",
        ],
    )
    (out / "retrieval.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
