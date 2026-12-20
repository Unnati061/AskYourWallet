"""Sequential oracle-feedback simulation on PUBLIC synthetic data only.

Predict first, then reveal that row's label to private memory. Never count a
human-corrected current row as an automatic success. Input order is not time.
"""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1]),
    str(Path(__file__).resolve().parent),
]
from refine_pipeline import prepare
from experiment import group, metrics, MAPPING
from app.services.categorization.memory import context_key
from app.services.transaction import resolve_category
from app.services.categorization.rules import categorize_safely
from app.services.categorization.ml import categorize_with_model


async def main():
    path = Path(sys.argv[1])
    df = prepare(path)
    _, test = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(
            df, groups=df.description.map(group)
        )
    )
    groups = set(df.iloc[test].description.map(group))
    raw = pd.read_csv(path)
    raw["label"] = raw.category.replace(MAPPING)
    raw = raw[
        ~raw.category.isin(["Fees", "Income"]) & raw.description.map(group).isin(groups)
    ]
    # Duplicates are deliberately retained within this sequential stream: repeat
    # purchases are what memory handles. Groups never cross the training split.
    memory = {}
    base = []
    previous = []
    personal = []
    truth = []
    hits = 0
    corrections = 0
    with patch(
        "app.services.transaction.categorize_merchant_with_llm",
        new=AsyncMock(return_value="Other"),
    ):
        for text, label in zip(raw.description, raw.label):
            original = await resolve_category(text)
            previous.append(
                categorize_safely(text) or categorize_with_model(text) or "Other"
            )
            key = context_key(text, "expense")
            predicted = await resolve_category(text, memory=memory)
            hits += bool(key and key in memory)
            base.append(original or "Other")
            personal.append(predicted or "Other")
            truth.append(label)
            if predicted != label:
                corrections += 1
                if key:
                    memory[key] = label

    def score(p):
        return dict(
            **metrics(truth, p),
            incorrect=sum(a != "Other" and a != b for a, b in zip(p, truth))
        )

    report = dict(
        dataset_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        rows=len(truth),
        merchant_prefix_groups=len(groups),
        previous_pipeline_same_stream=score(previous),
        cold_start=score(base),
        with_sequential_feedback=score(personal),
        memory_hits=hits,
        memory_keys=len(memory),
        human_corrections=corrections,
        per_category=classification_report(
            truth,
            personal,
            labels=sorted(set(truth)),
            output_dict=True,
            zero_division=0,
        ),
        limitations=[
            "Exploratory, previously inspected synthetic source; not an independent final result.",
            "Perfect oracle corrections are simulated, not real user feedback or measured Indian performance.",
            "Raw repeats remain in this stream; do not compare its scores directly with deduplicated model tests.",
            "CSV row order is random, not real chronology; no future labels are available at prediction time.",
            "Memory mechanics use the actual resolver and context keys; SQL persistence/isolation tested separately.",
        ],
    )
    out = (
        Path(__file__).resolve().parent / "engineering" / "personalization_replay.json"
    )
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps({k: v for k, v in report.items() if k != "per_category"}, indent=2)
    )


if __name__ == "__main__":
    asyncio.run(main())
