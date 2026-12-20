"""Exact normalized context memory, never a cross-user merchant lookup."""

import hashlib
import re
import uuid
from sqlalchemy import select, delete, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.models.categorization_feedback import CategoryFeedback, MerchantPreference
from app.models.category import CATEGORIES


def normalized_context(description: str) -> str:
    text = description.lower().strip()
    # Retain merchant/purpose words, remove varying references and bank wrappers.
    text = re.sub(r"@[a-z0-9.]+", "", text)
    text = re.sub(
        r"\b(?:upi|imps|neft|rtgs|pos|debit|credit|ref|reference|txn|payment|purchase|hdfc|icici|sbi|axis|ybl|oksbi|okaxis)\b",
        " ",
        text,
    )
    text = re.sub(r"\b\w*\d\w*\b", " ", text)
    tokens = re.findall(r"[a-z]+", text)
    tokens = list(dict.fromkeys(tokens))
    return " ".join(tokens)


def context_key(description: str, transaction_type: str) -> str | None:
    tokens = normalized_context(description).split()
    if not tokens or len(tokens) > 20:
        return None
    multi = {
        "amazon",
        "flipkart",
        "walmart",
        "costco",
        "target",
        "reliance",
        "mall",
        "marketplace",
        "paytm",
    }
    purpose = {
        "pharmacy",
        "gas",
        "petrol",
        "groceries",
        "grocery",
        "vegetables",
        "electronics",
        "clothing",
        "tuition",
        "rent",
        "fuel",
        "restaurant",
        "dinner",
        "subscription",
        "insurance",
        "medicine",
    }
    if multi.intersection(tokens) and not purpose.intersection(tokens):
        return None
    # Bare person/payment references lack purchase-purpose evidence.
    if len(tokens) < 2 and not set(tokens).intersection(
        {"swiggy", "zomato", "zepto", "blinkit", "uber", "ola", "netflix", "spotify"}
    ):
        return None
    canonical = transaction_type + "|" + " ".join(tokens)
    return hashlib.sha256(canonical.encode()).hexdigest()


async def preferences(db: AsyncSession, user_id: uuid.UUID) -> dict[str, str]:
    rows = (
        await db.execute(
            select(MerchantPreference.context_key, MerchantPreference.category).where(
                MerchantPreference.user_id == user_id
            )
        )
    ).all()
    return {key: category for key, category in rows if category in CATEGORIES}


async def matching_preference(db, user_id, description, transaction_type):
    key = context_key(description, transaction_type)
    if key is None:
        return {}
    category = (
        await db.execute(
            select(MerchantPreference.category).where(
                MerchantPreference.user_id == user_id,
                MerchantPreference.context_key == key,
            )
        )
    ).scalar_one_or_none()
    return {key: category} if category in CATEGORIES else {}


async def annotate_preference_conflicts(db, user_id, rows):
    for tx in rows:
        tx.preferred_category = None
        tx.category_warning = None
    keys = {context_key(tx.description, tx.type) for tx in rows}
    keys.discard(None)
    if not keys:
        return
    matches = (
        await db.execute(
            select(MerchantPreference.context_key, MerchantPreference.category).where(
                MerchantPreference.user_id == user_id,
                MerchantPreference.context_key.in_(keys),
            )
        )
    ).all()
    mapping = dict(matches)
    for tx in rows:
        preferred = mapping.get(context_key(tx.description, tx.type))
        if tx.category and preferred in CATEGORIES and preferred != tx.category:
            tx.preferred_category = preferred
            tx.category_warning = f"Your saved preference for this purchase context is {preferred}; this row is {tx.category}. Review before changing."


async def remember(
    db, tx, previous_category, remember_category=True, training_consent=False
):
    if tx.category not in CATEGORIES:
        return
    key = context_key(tx.description, tx.type)
    if key and remember_category:
        insert = sqlite_insert if db.bind.dialect.name == "sqlite" else pg_insert
        stmt = insert(MerchantPreference).values(
            id=uuid.uuid4(),
            user_id=tx.user_id,
            context_key=key,
            category=tx.category,
            source_transaction_id=tx.id,
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["user_id", "context_key"],
                set_={
                    "category": tx.category,
                    "source_transaction_id": tx.id,
                    "updated_at": func.now(),
                },
            )
        )
    elif key:
        # An opt-out correction must not leave an older contradictory preference.
        await db.execute(
            delete(MerchantPreference).where(
                MerchantPreference.user_id == tx.user_id,
                MerchantPreference.context_key == key,
            )
        )
    db.add(
        CategoryFeedback(
            user_id=tx.user_id,
            transaction_id=tx.id,
            previous_category=previous_category,
            confirmed_category=tx.category,
            description_snapshot=normalized_context(tx.description),
            transaction_type=tx.type,
            memory_saved=bool(key and remember_category),
            training_consent=training_consent,
        )
    )
