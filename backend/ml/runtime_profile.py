"""Warm offline inference profile using recorded public descriptions only."""
import hashlib
import json
import platform
import sys
import time
import tracemalloc
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.categorization.indian import indian_category, ambiguous_refund
from app.services.categorization.rules import categorize_by_rules
from app.services.categorization.ml import categorize_with_model, suggest_categories


def main():
    source = Path(sys.argv[1])
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert digest == "0424aed6e76f74a5b3b1ff61ccec43bc321622e6806da353b910b3b2c8108f6e"
    texts = pd.read_csv(source).description.dropna().astype(str).iloc[:1000].tolist()

    def automatic(text):
        return None if ambiguous_refund(text) else (
            indian_category(text) or categorize_by_rules(text) or categorize_with_model(text)
        )

    def measure(fn):
        for text in texts[:50]:
            fn(text)
        times = []
        for text in texts:
            start = time.perf_counter_ns()
            fn(text)
            times.append((time.perf_counter_ns() - start) / 1e6)
        tracemalloc.start()
        for text in texts:
            fn(text)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return dict(rows=len(texts), median_ms=float(np.median(times)),
                    p95_ms=float(np.percentile(times, 95)), python_peak_bytes=peak)

    root = Path(__file__).resolve().parent
    report = dict(
        python=platform.python_version(), dataset_sha256=digest,
        artifacts={name: hashlib.sha256((root/name).read_bytes()).hexdigest()
                   for name in ["bank_text_model.json", "suggestion_text_model.json"]},
        automatic=measure(automatic), review_suggestions=measure(suggest_categories),
        limitations=["Warm single-process description inference, first 1000 public source rows; not accuracy evaluation or API latency.",
                     "No DB, personal memory, LLM, network, encoder or cold-load timing; Python peak excludes native memory/model loading."])
    out = root / "product" / "runtime_profile.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
