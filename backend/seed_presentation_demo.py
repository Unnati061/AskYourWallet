"""Additive, repeatable synthetic fixtures for the 2 December 2026 local demo.

Does not run seed.py (which replaces data), call AI, fabricate feedback or train
models. Writes only demo@askyourwallet.app. Local SQLite is the default; an
explicit --hosted flag permits seeding the configured Render Postgres database.
"""
import asyncio
import argparse
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, func
from sqlalchemy.engine import make_url

from app.config import settings
from app.database import async_session
from app.models.budget import Budget
from app.models.transaction import Transaction
from app.models.user import User
from app.services.auth import hash_password
from app.services.dashboard import get_dashboard_data

MARKER = "PRESENTATION-DEMO-2026-12-02"
ROOT = Path(__file__).resolve().parent

# Categories below are known synthetic fixture labels, not model predictions.
DECEMBER = [
    (1, "NEFT Salary - Northstar Technologies", "75000", "income", "Income"),
    (1, "IMPS Freelance website project", "8500", "income", "Income"),
    (1, "NEFT Apartment rent December", "18000", "expense", "Housing"),
    (1, "BSES electricity bill", "2300", "expense", "Utilities"),
    (1, "Airtel broadband monthly bill", "799", "expense", "Utilities"),
    (1, "Jio mobile recharge", "349", "expense", "Utilities"),
    (1, "UPI/BIGBASKET/grocery delivery", "2450", "expense", "Groceries"),
    (2, "DMart groceries and household essentials", "1550", "expense", "Groceries"),
    (2, "UPI/BLINKIT/vegetables", "625", "expense", "Groceries"),
    (1, "UPI/SWIGGY/restaurant lunch", "345", "expense", "Dining"),
    (1, "UPI/ZOMATO/dinner", "480", "expense", "Dining"),
    (2, "Restaurant family dinner", "1450", "expense", "Dining"),
    (2, "Cafe coffee and snacks", "320", "expense", "Dining"),
    (1, "UPI/UBER/office cab", "185", "expense", "Transport"),
    (2, "UPI/OLA/cab ride", "145", "expense", "Transport"),
    (1, "IndianOil petrol", "1800", "expense", "Transport"),
    (2, "Delhi Metro smart card", "60", "expense", "Transport"),
    (1, "AMAZON ELECTRONICS headphones", "4999", "expense", "Shopping"),
    (2, "Myntra clothing purchase", "1299", "expense", "Shopping"),
    (1, "Apollo Pharmacy medicine", "875", "expense", "Healthcare"),
    (2, "Clinic consultation", "1200", "expense", "Healthcare"),
    (1, "Netflix monthly subscription", "649", "expense", "Subscriptions"),
    (1, "Spotify Premium subscription", "119", "expense", "Subscriptions"),
    (1, "Health insurance premium", "1850", "expense", "Insurance"),
    (2, "Udemy Python course", "999", "expense", "Education"),
    (2, "Salon haircut", "450", "expense", "Personal Care"),
    (1, "Donation to community kitchen", "500", "expense", "Gifts & Donations"),
    (2, "PVR cinema tickets", "700", "expense", "Entertainment"),
    (2, "IRCTC intercity train booking", "1850", "expense", "Travel"),
    (1, "NEFT self transfer to savings account", "5000", "expense", "Transfer"),
    (1, "Annual debit card fee", "249", "expense", "Other"),
    (2, "UPI/182736/RAVI@oksbi", "450", "expense", None),
    (2, "AMAZON MARKETPLACE order", "1599", "expense", None),
    (2, "Refund for cancelled order", "799", "income", None),
    (2, "IMPS reference 827361 beneficiary payment", "2500", "expense", None),
    (2, "PAYPAL PAYMENT reference 783612", "850", "expense", None),
]

LIMITS = {
    "Groceries": "6500", "Dining": "2200", "Transport": "2500",
    "Housing": "20000", "Utilities": "4000", "Shopping": "5000",
    "Healthcare": "3000", "Subscriptions": "1000", "Insurance": "2500",
    "Education": "2000", "Personal Care": "1000", "Gifts & Donations": "1000",
    "Entertainment": "1500", "Travel": "3000",
}


def historical(month):
    return [
        (1, "NEFT Salary - Northstar Technologies", "75000", "income", "Income"),
        (1, "Apartment rent", "18000", "expense", "Housing"),
        (4, "BigBasket monthly groceries", "6100" if month == 10 else "5800", "expense", "Groceries"),
        (6, "Airtel broadband and electricity bills", "3400", "expense", "Utilities"),
        (8, "Restaurant and cafe visits", "2100" if month == 10 else "2700", "expense", "Dining"),
        (10, "Metro cab and petrol", "2350", "expense", "Transport"),
        (12, "Netflix and Spotify subscriptions", "768", "expense", "Subscriptions"),
        (14, "Clothing and electronics", "7000" if month == 10 else "2900", "expense", "Shopping"),
        (17, "Apollo Pharmacy medicine", "1150", "expense", "Healthcare"),
        (20, "Health insurance premium", "1850", "expense", "Insurance"),
        (22, "Cinema and weekend outing", "1200", "expense", "Entertainment"),
        (24, "UPI online course fee", "1499", "expense", "Education"),
        (26, "Community kitchen donation", "500", "expense", "Gifts & Donations"),
        (28, "IMPS Freelance website project", "6500" if month == 10 else "8500", "income", "Income"),
    ]


async def seed(*, allow_hosted=False):
    url = make_url(settings.DATABASE_URL)
    if allow_hosted:
        assert url.drivername == "postgresql+asyncpg", "Hosted seeding requires PostgreSQL"
        assert re.fullmatch(r"askyourwallet(?:_[a-z0-9]+)?", url.database or ""), "Unexpected hosted database name"
        assert url.host and url.host.startswith("dpg-"), "Expected an explicitly configured Render database"
    else:
        assert url.drivername == "sqlite+aiosqlite", "Use --hosted explicitly for hosted demo seeding"
        assert Path(url.database).resolve() == ROOT / "askyourwallet.db", "Unexpected local DB target"
        assert (ROOT / "askyourwallet.db").is_file(), "Run local migrations before adding demo fixtures"
    async with async_session() as db:
        user = (await db.execute(select(User).where(User.email == "demo@askyourwallet.app"))).scalar_one_or_none()
        if user is None:
            user = User(email="demo@askyourwallet.app", full_name="Demo User",
                        hashed_password=hash_password("demo12345"))
            db.add(user)
            await db.flush()
        before = (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id))).scalar_one()
        notes = set((await db.execute(select(Transaction.notes).where(Transaction.user_id == user.id,
                     Transaction.notes.startswith(MARKER)))).scalars())
        added = 0
        for month, rows in [(10, historical(10)), (11, historical(11)), (12, DECEMBER)]:
            for i, (day, desc, amount, direction, category) in enumerate(rows):
                note = f"{MARKER}:{month}:{i} | Fictitious presentation data; supplied category is a demo label, not measured model output."
                if note in notes:
                    continue
                db.add(Transaction(user_id=user.id, date=date(2026, month, day),
                                   description=desc, amount=Decimal(amount), type=direction,
                                   category=category, merchant=None, notes=note))
                added += 1
        added_budgets = 0
        existing = set((await db.execute(select(Budget.category, Budget.month, Budget.year)
                       .where(Budget.user_id == user.id))).all())
        for month in [11, 12]:
            for category, limit in LIMITS.items():
                if (category, month, 2026) not in existing:
                    db.add(Budget(user_id=user.id, category=category, monthly_limit=Decimal(limit),
                                  month=month, year=2026))
                    added_budgets += 1
        await db.commit()
        dashboard = await get_dashboard_data(db, user.id, 12, 2026)
        after = (await db.execute(select(func.count()).select_from(Transaction).where(Transaction.user_id == user.id))).scalar_one()
        assert after == before + added
        review = sum(r.amount for r in dashboard.category_breakdown if r.category == "Needs Review")
        result = dict(account=user.email, transactions_added=added, budgets_added=added_budgets,
                      preserved_existing_transactions=before, december=dashboard.model_dump(mode="json"),
                      december_unresolved_expense=str(review))
        # Summarize synthetic demo data only; never print credentials or other accounts.
        print(json.dumps({k: v for k, v in result.items() if k != "december"}, indent=2))
        print(json.dumps({"summary": result["december"]["summary"],
                          "over_budget": [r["category"] for r in result["december"]["budget_status"]
                                          if r["is_over_budget"]]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hosted", action="store_true", help="Explicitly seed the configured Render Postgres demo account")
    args = parser.parse_args()
    asyncio.run(seed(allow_hosted=args.hosted))
