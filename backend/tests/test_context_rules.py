from unittest.mock import patch
import numpy as np
import pytest
from app.services.categorization.rules import categorize_by_rules, categorize_safely
from app.services.categorization.ml import categorize_with_model, load_bank_model
from app.services.transaction import parse_csv_statement, resolve_category

@pytest.mark.parametrize("text,category", [
    ("Costco Pharmacy #123", "Healthcare"),
    ("Costco Gas 821400", "Transport"),
    ("Walmart Pharmacy", "Healthcare"),
    ("PayPal transfer to savings", "Transfer"),
    ("PAYPAL *STARBUCKS", "Dining"),
    ("mobile recharge", "Utilities"),
])
def test_specific_context_overrides_merchant(text, category):
    assert categorize_safely(text) == category

@pytest.mark.parametrize("text", [
    "Tacos El Gordo 8678 University Blvd Indianapolis 46201 IN USA",
    "UNKNOWN SHOP 123 College Road London",
    "UNKNOWN SHOP University Blvd",
    "Walmart", "PayPal", "payment to unknown merchant",
])
def test_addresses_and_ambiguous_names_do_not_force_categories(text):
    assert categorize_safely(text) is None

def test_custom_rules_still_override_defaults():
    assert categorize_by_rules("Costco Pharmacy", {"costco": "Shopping"}) == "Shopping"

def test_bank_threshold_and_no_legacy_execution():
    m = load_bank_model()
    probs = np.zeros(len(m["classes"]))
    probs[m["classes"].index("Transfer")] = .98
    with patch("app.services.categorization.ml.categorize_with_legacy_model", side_effect=AssertionError("retired")), patch("app.services.categorization.ml.predict_bank_probabilities", return_value=probs):
        assert categorize_with_model("PAYPAL PAYMENT TO A PERSON") is None
        probs[m["classes"].index("Transfer")] = .995
        assert categorize_with_model("PAYPAL PAYMENT TO A PERSON") == "Transfer"

async def test_create_and_csv_share_context_policy():
    descriptions = ["Costco Pharmacy", "Costco Gas", "PayPal transfer to savings"]
    content = "Date,Description,Amount\n" + "".join(f"2026-01-01,{t},-10\n" for t in descriptions)
    assert [r["category"] for r in parse_csv_statement(content.encode())] == [await resolve_category(t) for t in descriptions]
