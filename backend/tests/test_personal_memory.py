from unittest.mock import AsyncMock, patch
import pytest
from app.services.categorization.memory import context_key
from app.services.transaction import resolve_category, parse_csv_statement


async def add(client, description, **extra):
    with patch(
        "app.services.transaction.categorize_merchant_with_llm",
        new=AsyncMock(return_value="Other"),
    ):
        r = await client.post(
            "/api/transactions",
            json=dict(
                date="2026-01-01",
                description=description,
                amount="25",
                type="expense",
                **extra,
            ),
        )
    assert r.status_code == 201, r.text
    return r.json()


async def test_correction_memory_reuses_only_matching_context(auth_client):
    original = await add(auth_client, "UPI/123456/AMAZON GROCERIES")
    r = await auth_client.put(
        f"/api/transactions/{original['id']}", json={"category": "Groceries"}
    )
    assert r.status_code == 200, r.text
    match = await add(auth_client, "UPI/987654/AMAZON GROCERIES")
    assert match["category"] == "Groceries"
    other = await add(auth_client, "UPI/555555/AMAZON ELECTRONICS")
    assert other["category"] != "Groceries"
    history = (await auth_client.get("/api/transactions/category-feedback")).json()
    assert len(history) == 1
    assert history[0]["memory_saved"] is True
    assert history[0]["training_consent"] is False
    # No self-training from an automatically applied preference.
    assert match["id"] != original["id"]


async def test_bare_multipurpose_merchant_not_memorized(auth_client):
    await add(auth_client, "AMAZON", category="Groceries")
    event = (await auth_client.get("/api/transactions/category-feedback")).json()[0]
    assert event["memory_saved"] is False
    assert (await add(auth_client, "AMAZON"))["category"] is None


async def test_memory_private_and_consent_owner_scoped(auth_client):
    await add(
        auth_client, "AMAZON GROCERIES", category="Groceries", training_consent=True
    )
    feedback = (await auth_client.get("/api/transactions/category-feedback")).json()[0]
    other = await auth_client.post(
        "/api/auth/signup",
        json={
            "email": "private-memory@example.com",
            "password": "testpassword123",
            "full_name": "Other",
        },
    )
    headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    assert (
        await auth_client.get("/api/transactions/category-feedback", headers=headers)
    ).json() == []
    r = await auth_client.put(
        f"/api/transactions/category-feedback/{feedback['id']}/consent",
        json={"training_consent": False},
        headers=headers,
    )
    assert r.status_code == 404
    with patch(
        "app.services.transaction.categorize_merchant_with_llm",
        new=AsyncMock(return_value="Other"),
    ):
        r = await auth_client.post(
            "/api/transactions",
            headers=headers,
            json={
                "date": "2026-01-01",
                "description": "AMAZON GROCERIES",
                "amount": "10",
                "type": "expense",
            },
        )
    assert r.json()["category"] != "Groceries"
    r = await auth_client.put(
        f"/api/transactions/category-feedback/{feedback['id']}/consent",
        json={"training_consent": False},
    )
    assert r.status_code == 200
    assert r.json()["training_consent"] is False


async def test_csv_memory_and_forgetting(auth_client):
    source = await add(auth_client, "AMAZON GROCERIES", category="Groceries")
    content = b"Date,Description,Amount\n2026-01-01,UPI/12345/AMAZON GROCERIES,-25\n"
    r = await auth_client.post(
        "/api/transactions/import", files={"file": ("memory.csv", content, "text/csv")}
    )
    assert r.status_code == 201, r.text
    assert r.json()["needs_review_count"] == 0
    assert (
        await auth_client.delete("/api/transactions/category-memory")
    ).status_code == 204
    assert (await auth_client.get("/api/transactions/category-feedback")).json() == []
    assert (
        await auth_client.get(f"/api/transactions/{source['id']}")
    ).status_code == 200
    assert (await add(auth_client, "AMAZON GROCERIES"))["category"] != "Groceries"


async def test_opt_out_and_source_deletion_revoke_memory(auth_client):
    tx = await add(auth_client, "AMAZON GROCERIES", category="Groceries")
    await auth_client.put(
        f"/api/transactions/{tx['id']}",
        json={"category": "Shopping", "remember_category": False},
    )
    assert (await add(auth_client, "AMAZON GROCERIES"))["category"] != "Groceries"
    await auth_client.put(
        f"/api/transactions/{tx['id']}", json={"category": "Groceries"}
    )
    await auth_client.delete(f"/api/transactions/{tx['id']}")
    assert (await auth_client.get("/api/transactions/category-feedback")).json() == []
    assert (await add(auth_client, "AMAZON GROCERIES"))["category"] != "Groceries"


async def test_direction_change_does_not_reuse_expense_preference(auth_client):
    tx = await add(auth_client, "AMAZON GROCERIES", category="Groceries")
    r = await auth_client.put(f"/api/transactions/{tx['id']}", json={"type": "income"})
    assert r.status_code == 200
    assert r.json()["category"] is None  # Money arriving from a retailer does not establish earnings.
    assert (await add(auth_client, "AMAZON GROCERIES"))["category"] != "Groceries"


async def test_notes_only_edits_do_not_create_training_feedback(auth_client):
    tx = await add(auth_client, "BESCOM bill")
    await auth_client.put(
        f"/api/transactions/{tx['id']}",
        json={"notes": "keep receipt", "category": tx["category"]},
    )
    assert (await auth_client.get("/api/transactions/category-feedback")).json() == []


async def test_opt_out_same_category_removes_existing_preference(auth_client):
    tx = await add(auth_client, "AMAZON GROCERIES", category="Groceries")
    changed = await auth_client.put(
        f"/api/transactions/{tx['id']}",
        json={"category": "Groceries", "remember_category": False},
    )
    assert changed.status_code == 200
    assert (await add(auth_client, "AMAZON GROCERIES"))["category"] != "Groceries"


def test_context_keys_preserve_purpose_and_direction():
    assert context_key("UPI/123456/SWIGGY INSTAMART", "expense") == context_key(
        "UPI/987654/SWIGGY INSTAMART", "expense"
    )
    assert context_key("AMAZON GROCERIES", "expense") != context_key(
        "AMAZON ELECTRONICS", "expense"
    )
    assert context_key("AMAZON GROCERIES", "income") != context_key(
        "AMAZON GROCERIES", "expense"
    )
    assert context_key("AMAZON", "expense") is None


@pytest.mark.parametrize(
    "description,category",
    [
        ("UPI/123456/SWIGGY INSTAMART/swiggy@ybl", "Groceries"),
        ("UPI/987654/ZOMATO/zomato@paytm", "Dining"),
        ("NEFT/55555/SELF TRANSFER", "Transfer"),
        ("UPI/999999/APOLLO PHARMACY", "Healthcare"),
        ("BESCOM electricity bill 123456", "Utilities"),
        ("AMAZON refund 123456", None),
        ("UPI reversal 123456", None),
    ],
)
async def test_indian_narration_regression(description, category):
    assert await resolve_category(description) == category
    rows = parse_csv_statement(
        f"Date,Description,Amount\n2026-01-01,{description},-25\n".encode()
    )
    assert rows[0]["category"] == category
