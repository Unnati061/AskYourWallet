"""Reproducible synthetic-only profile; uses a disposable in-memory SQLite DB."""

import argparse
import asyncio
import cProfile
import hashlib
import json
import platform
import pstats
import statistics
import sys
import time
import tracemalloc
import uuid
from datetime import date
from pathlib import Path
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.database import Base
from app import models  # noqa: F401 -- register tables for disposable schema
from app.models.user import User
from app.models.transaction import Transaction
from app.models.categorization_feedback import MerchantPreference
from app.services.transaction import parse_csv_statement
from app.services.dashboard import get_dashboard_data
from app.services.categorization.memory import preferences, context_key


async def measure(fn):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        value = await fn()
        times.append((time.perf_counter() - start) * 1000)
    tracemalloc.start()
    value = await fn()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return dict(
        median_ms=statistics.median(times), runs_ms=times, python_peak_bytes=peak
    )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    descriptions = [
        "Costco Pharmacy",
        "SWIGGY INSTAMART",
        "PAYPAL PAYMENT TO JOHN SMITH",
        "AMAZON GROCERIES",
        "unknown zzzzz",
    ]
    content = (
        "Date,Description,Amount\n"
        + "".join(f"2026-06-01,{descriptions[i%5]},-100.25\n" for i in range(5000))
    ).encode()

    async def csv():
        return parse_csv_statement(content)

    await csv()  # warm model/rule caches
    csv_result = await measure(csv)
    profiler = cProfile.Profile()
    profiler.enable()
    await csv()
    profiler.disable()
    profile = [
        dict(function=k[2], calls=v[1], self_seconds=v[2], cumulative_seconds=v[3])
        for k, v in sorted(
            pstats.Stats(profiler).stats.items(),
            key=lambda p: p[1][3],
            reverse=True,
        )[:12]
    ]
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    owner = uuid.uuid4()
    source = uuid.uuid4()
    key = context_key("AMAZON GROCERIES", "expense")
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        await db.execute(
            insert(User),
            [
                dict(
                    id=owner,
                    email="benchmark@example.invalid",
                    full_name="Synthetic benchmark",
                    hashed_password="unused",
                )
            ],
        )
        txs = [
            dict(
                id=source if i == 0 else uuid.uuid4(),
                user_id=owner,
                date=date(2026, 1 + i % 6, 1),
                description="Synthetic performance fixture",
                amount="100.25",
                type="expense",
                category="Groceries",
            )
            for i in range(20000)
        ]
        await db.execute(insert(Transaction), txs)
        await db.execute(
            insert(MerchantPreference),
            [
                dict(
                    id=uuid.uuid4(),
                    user_id=owner,
                    source_transaction_id=source,
                    context_key=(
                        key
                        if i == 4999
                        else hashlib.sha256(str(i).encode()).hexdigest()
                    ),
                    category="Groceries",
                )
                for i in range(5000)
            ],
        )
        await db.commit()

        async def dashboard():
            return await get_dashboard_data(db, owner, 6, 2026)

        async def memory():
            try:
                from app.services.categorization.memory import matching_preference

                return await matching_preference(
                    db, owner, "AMAZON GROCERIES", "expense"
                )
            except ImportError:
                return (await preferences(db, owner)).get(key)

        await dashboard()
        await memory()
        dashboard_result = await measure(dashboard)
        memory_result = await measure(memory)
    await engine.dispose()
    report = dict(
        label=args.label,
        python=platform.python_version(),
        fixture=dict(
            csv_rows=5000,
            distinct_csv_descriptions=5,
            transactions=20000,
            preferences=5000,
        ),
        csv=csv_result,
        dashboard=dashboard_result,
        manual_memory_lookup=memory_result,
        csv_profile=profile,
        limitations=[
            "Synthetic warm-cache microbenchmark, three timed runs, not production latency or API SLA.",
            "Python tracemalloc excludes NumPy/native memory; no network/production database used.",
        ],
    )
    out = Path(__file__).resolve().parent / "results"
    out.mkdir(exist_ok=True)
    (out / (args.label + ".json")).write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
