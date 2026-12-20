"""Portable SQL monthly aggregation, bounded by months rather than row count."""

from decimal import Decimal
from sqlalchemy import select, func, extract
from app.models.transaction import Transaction


async def monthly_buckets(db, user_id, start, end):
    year = extract("year", Transaction.date)
    month = extract("month", Transaction.date)
    rows = (
        await db.execute(
            select(year, month, Transaction.type, func.sum(Transaction.amount))
            .where(
                Transaction.user_id == user_id,
                Transaction.date >= start,
                Transaction.date < end,
            )
            .group_by(year, month, Transaction.type)
        )
    ).all()
    buckets = {}
    for y, m, direction, total in rows:
        b = buckets.setdefault(
            f"{int(y)}-{int(m):02d}",
            {"income": Decimal("0.00"), "expenses": Decimal("0.00")},
        )
        b["income" if direction == "income" else "expenses"] = Decimal(str(total or 0))
    return buckets
