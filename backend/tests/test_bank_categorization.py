from unittest.mock import AsyncMock, patch
import numpy as np
from app.services.categorization.ml import categorize_with_model, load_bank_model, predict_bank_probabilities
from app.services.categorization.normalization import clean
from app.services.categorization import llm

def test_normalization_removes_processors_and_reference_numbers():
    assert clean("[debit] PYPL*SAFEWAY #123456") == "safeway"
    assert clean("[debit] SQ *CAFETERIA #123") == "cafeteria"

def test_bank_unknown_abstains_and_disabled_skips_both_models():
    model = load_bank_model()
    assert model is not None
    assert predict_bank_probabilities("zzzzunseen123", model) is None
    with patch("app.services.categorization.ml.settings.ML_CATEGORIZATION_ENABLED", False):
        assert categorize_with_model("hair cut") is None

def test_bank_threshold_and_missing_artifact_abstains():
    model = load_bank_model()
    probs = np.zeros(len(model["classes"]))
    probs[model["classes"].index("Utilities")] = .995
    with patch("app.services.categorization.ml.predict_bank_probabilities", return_value=probs):
        assert categorize_with_model("unknown") == "Utilities"
    with patch("app.services.categorization.ml.load_bank_model", return_value=None):
        assert categorize_with_model("hair cut") is None

async def test_successful_llm_cache_avoids_duplicate_calls():
    llm._CACHE.clear()
    client = AsyncMock()
    response = AsyncMock()
    response.choices = [AsyncMock()]
    response.choices[0].message.content = '{"category":"Dining"}'
    client.chat.completions.create.return_value = response
    with patch.object(llm, "client", client):
        assert await llm.categorize_merchant_with_llm("Unique Cafe") == "Dining"
        assert await llm.categorize_merchant_with_llm(" unique   cafe ") == "Dining"
    client.chat.completions.create.assert_awaited_once()
    llm._CACHE.clear()

async def test_llm_failure_is_retried_on_next_request():
    llm._CACHE.clear()
    client = AsyncMock()
    client.chat.completions.create.side_effect = TimeoutError()
    with patch.object(llm, "client", client):
        assert await llm.categorize_merchant_with_llm("unrecognized") == "Other"
        assert await llm.categorize_merchant_with_llm("unrecognized") == "Other"
    assert client.chat.completions.create.await_count == 2
