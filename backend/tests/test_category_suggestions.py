"""Review suggestions never auto-save categories, memory or training feedback."""

from unittest.mock import patch, AsyncMock
import numpy as np
from app.services.categorization.ml import suggest_categories, load_suggestion_model
from app.services.categorization.suggestion_text import prepared_text


def test_review_preparation_preserves_alphanumeric_merchants_and_removes_address():
    text = prepared_text("POS 7ELEVEN #123 800 University Blvd Ref: XYZ123456")
    assert "7eleven" in text
    assert "university" not in text
    assert "xyz123456" not in text


def test_top3_canonical_order_without_confidence_claims():
    model = load_suggestion_model()
    probs = np.zeros(len(model["classes"]))
    order = ["Shopping", "Groceries", "Dining"]
    for cat, score in zip(order, [0.6, 0.25, 0.1]):
        probs[model["classes"].index(cat)] = score
    with patch(
        "app.services.categorization.ml.predict_bank_probabilities", return_value=probs
    ):
        assert suggest_categories("ambiguous purchase") == order


def test_missing_disabled_unknown_and_refund_suggestions():
    assert suggest_categories("zzzzunseen123") == []
    assert suggest_categories("Amazon refund") == []
    assert suggest_categories("") == []
    assert suggest_categories("salary credit", "income") == ["Income"]
    with patch(
        "app.services.categorization.ml.settings.ML_CATEGORIZATION_ENABLED", False
    ):
        assert suggest_categories("grocery supermarket") == []
    with patch(
        "app.services.categorization.ml.load_suggestion_model", return_value=None
    ):
        assert suggest_categories("grocery supermarket") == []


def test_weak_suggestions_are_suppressed():
    model = load_suggestion_model()
    with patch(
        "app.services.categorization.ml.predict_bank_probabilities",
        return_value=np.ones(len(model["classes"])) / len(model["classes"]),
    ):
        assert suggest_categories("weak context") == []


async def test_suggestions_require_authentication(client):
    response = await client.post(
        "/api/transactions/category-suggestions",
        json={"description": "grocery purchase"},
    )
    assert response.status_code == 401


async def test_suggestions_are_non_persisting_and_do_not_call_llm(auth_client):
    before = (await auth_client.get("/api/transactions")).json()["total"]
    with patch(
        "app.services.transaction.categorize_merchant_with_llm", new=AsyncMock()
    ) as llm:
        response = await auth_client.post(
            "/api/transactions/category-suggestions",
            json={"description": "grocery supermarket", "type": "expense"},
        )
        llm.assert_not_called()
    assert response.status_code == 200, response.text
    assert response.json()["requires_confirmation"] is True
    assert len(response.json()["categories"]) <= 3
    assert (await auth_client.get("/api/transactions")).json()["total"] == before
    assert (await auth_client.get("/api/transactions/category-feedback")).json() == []
    invalid = await auth_client.post(
        "/api/transactions/category-suggestions", json={"description": "x" * 501}
    )
    assert invalid.status_code == 422
