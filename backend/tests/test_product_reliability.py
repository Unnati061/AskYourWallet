"""Adversarial chat/tool and atomic review tests; no live provider or user data."""

import uuid
from unittest.mock import patch, AsyncMock
import pytest
from tests.test_chat import (
    FakeGroq,
    FakeMessage,
    FakeToolCall,
    seed_month,
    CURRENT_MONTH,
    enable_groq,
)
from app.tools.executor import execute_tool
from app.services.answer_verification import supported_numbers, numeric_tokens
from app.services.transaction import parse_csv_statement


@pytest.mark.parametrize(
    "name,args",
    [
        ("get_transactions", {"start_date": "not-a-date"}),
        ("get_transactions", {"start_date": 0}),
        ("get_transactions", {"start_date": "2026-12-01", "end_date": "2026-01-01"}),
        ("get_transactions", {"type": "admin"}),
        ("get_transactions", {"limit": True}),
        ("get_transactions", {"user_id": str(uuid.uuid4())}),
        ("get_budget_status", {"month": "2026-99"}),
        ("get_monthly_trend", {"months": -2}),
    ],
)
async def test_invalid_tools_fail_before_sql(db_session, name, args):
    with patch.object(db_session, "execute", new=AsyncMock()) as query:
        assert "error" in await execute_tool(name, args, db_session, uuid.uuid4())
        query.assert_not_awaited()


def test_numerical_check_handles_currency_punctuation_and_ignores_reference_ids():
    results = [
        {
            "total_spent": 123456.50,
            "transactions": [
                {"description": "REF 99999", "merchant": "store 88888", "amount": 20}
            ],
        }
    ]
    assert supported_numbers("You spent ₹1,23,456.50.", results)
    assert not supported_numbers("You spent ₹99999.", results)
    assert not supported_numbers("You spent 9,999.99.", results)
    assert numeric_tokens("₹0.25.")


async def test_invented_number_becomes_deterministic_ledger_summary(
    auth_client, enable_groq
):
    await seed_month(auth_client)
    fake = FakeGroq(
        [
            FakeMessage(
                tool_calls=[
                    FakeToolCall("get_spending_by_category", {"month": CURRENT_MONTH})
                ]
            ),
            FakeMessage(content="You spent ₹9999.99."),
        ]
    )
    with patch("app.services.chat.client", fake):
        r = await auth_client.post("/api/chat", json={"message": "What did I spend?"})
    assert r.status_code == 200, r.text
    assert r.json()["verification"] == "fallback"
    assert "9999" not in r.json()["response"]
    assert "200.00" in r.json()["response"]


async def test_only_failed_lookups_never_ground_an_answer(auth_client, enable_groq):
    fake = FakeGroq(
        [
            FakeMessage(
                tool_calls=[
                    FakeToolCall("get_spending_by_category", {"month": "garbage"})
                ]
            ),
            FakeMessage(content="You spent 999."),
            FakeMessage(content="You spent 999."),
        ]
    )
    with patch("app.services.chat.client", fake):
        r = await auth_client.post("/api/chat", json={"message": "What did I spend?"})
    assert r.status_code == 200
    assert r.json()["grounded"] is False
    assert "999" not in r.json()["response"]


async def test_malformed_json_never_defaults_to_unfiltered_query(
    auth_client, enable_groq
):
    call = FakeToolCall("get_transactions", {})
    call.function.arguments = "not JSON"
    fake = FakeGroq([FakeMessage(tool_calls=[call]), FakeMessage(content="done")])
    with patch("app.services.chat.client", fake), patch(
        "app.tools.executor.get_transactions", new=AsyncMock()
    ) as query:
        r = await auth_client.post("/api/chat", json={"message": "hello"})
    assert r.json()["grounded"] is False
    query.assert_not_awaited()


async def test_repeated_tools_are_cached_only_within_turn(auth_client, enable_groq):
    fake = FakeGroq(
        [
            FakeMessage(
                tool_calls=[
                    FakeToolCall("get_transactions", {}, "first"),
                    FakeToolCall("get_transactions", {}, "second"),
                ]
            ),
            FakeMessage(content="No transactions."),
        ]
    )
    with patch("app.services.chat.client", fake), patch(
        "app.services.chat.execute_tool",
        new=AsyncMock(
            return_value={
                "count": 0,
                "total_amount": 0,
                "truncated": False,
                "transactions": [],
            }
        ),
    ) as query:
        r = await auth_client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 200
    assert query.await_count == 1
    assert len(r.json()["tool_calls"]) == 2


def test_currency_csv_and_repeated_rows_preserve_decimals():
    data = "Date,Description,Amount\n2026-06-01,Costco Pharmacy,₹-50.25\n2026-06-01,Costco Pharmacy,(Rs. 50.25)\n2026-06-01,Costco Pharmacy,Infinity\n".encode()
    rows = parse_csv_statement(data)
    assert len(rows) == 2
    assert all(
        str(tx["amount"]) == "50.25" and tx["category"] == "Healthcare" for tx in rows
    )


async def pending(auth_client, description="zzzzunknown123"):
    with patch(
        "app.services.transaction.categorize_merchant_with_llm",
        new=AsyncMock(return_value="Other"),
    ):
        r = await auth_client.post(
            "/api/transactions",
            json={
                "date": "2026-06-01",
                "description": description,
                "amount": "10",
                "type": "expense",
            },
        )
    assert r.status_code == 201, r.text
    assert r.json()["category"] is None
    return r.json()["id"]


async def test_bulk_review_is_atomic_on_stale_row(auth_client):
    a = await pending(auth_client)
    b = await pending(auth_client)
    await auth_client.put(f"/api/transactions/{b}", json={"category": "Other"})
    r = await auth_client.post(
        "/api/transactions/bulk-review",
        json={
            "items": [
                {"id": a, "category": "Groceries"},
                {"id": b, "category": "Groceries"},
            ]
        },
    )
    assert r.status_code == 409, r.text
    assert (await auth_client.get(f"/api/transactions/{a}")).json()["category"] is None


async def test_bulk_review_owner_isolation_and_explicit_confirmation(auth_client):
    a = await pending(auth_client, "AMAZON GROCERIES")
    invalid = await auth_client.post(
        "/api/transactions/bulk-review",
        json={
            "items": [
                {"id": a, "category": "Groceries"},
                {"id": str(uuid.uuid4()), "category": "Groceries"},
            ]
        },
    )
    assert invalid.status_code == 404
    assert (await auth_client.get(f"/api/transactions/{a}")).json()["category"] is None
    r = await auth_client.post(
        "/api/transactions/bulk-review",
        json={"items": [{"id": a, "category": "Groceries"}]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["updated_count"] == 1
    assert (await auth_client.get("/api/transactions/category-feedback")).json()[0][
        "training_consent"
    ] is False


async def test_conflicting_bulk_contexts_not_memorized(auth_client):
    a = await pending(auth_client, "AMAZON GROCERIES")
    b = await pending(auth_client, "AMAZON GROCERIES")
    r = await auth_client.post(
        "/api/transactions/bulk-review",
        json={
            "items": [
                {"id": a, "category": "Groceries"},
                {"id": b, "category": "Shopping"},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert all(
        not v["memory_saved"]
        for v in (await auth_client.get("/api/transactions/category-feedback")).json()
    )


async def test_preference_difference_is_advisory_not_auto_correction(auth_client):
    a = await pending(auth_client, "AMAZON GROCERIES")
    await auth_client.put(f"/api/transactions/{a}", json={"category": "Groceries"})
    b = await auth_client.post(
        "/api/transactions",
        json={
            "date": "2026-06-01",
            "description": "AMAZON GROCERIES",
            "amount": "20",
            "category": "Shopping",
        },
    )
    assert b.status_code == 201
    rows = (await auth_client.get("/api/transactions")).json()["items"]
    first = next(row for row in rows if row["id"] == a)
    assert first["category"] == "Groceries"
    assert first["preferred_category"] == "Shopping"
    assert first["category_warning"]


async def test_monthly_query_compiles_for_postgres_and_keeps_owner_filter():
    from datetime import date
    from types import SimpleNamespace
    from sqlalchemy.dialects import postgresql
    from app.services.monthly_aggregate import monthly_buckets

    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [])))
    owner = uuid.uuid4()
    assert await monthly_buckets(db, owner, date(2026, 1, 1), date(2026, 7, 1)) == {}
    statement = db.execute.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "EXTRACT(year FROM transactions.date)" in str(compiled)
    assert "GROUP BY" in str(compiled)
    assert owner in compiled.params.values()


def test_suggestion_evidence_does_not_misattribute_grocery_terms():
    from app.services.categorization.explanations import suggestion_explanations

    explanations = suggestion_explanations(
        "grocery supermarket", ["Groceries", "Healthcare"]
    )
    assert "grocery" in explanations["Groceries"]
    assert "Limited text evidence" in explanations["Healthcare"]


async def test_provider_timeout_returns_sanitized_service_unavailable(
    auth_client, enable_groq
):
    fake = FakeGroq()
    fake.completions.error = TimeoutError("secret provider details")
    with patch("app.services.chat.client", fake):
        response = await auth_client.post("/api/chat", json={"message": "What did I spend?"})
    assert response.status_code == 503
    assert "secret" not in response.text
