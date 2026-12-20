"""Offline bank Naive Bayes; legacy inference retained for reproducible audits only.

The artifact contains data only: no pickle loading or training dependencies at runtime.
Ambiguous source labels, unseen text and uncertain predictions abstain.
"""

import json
import logging
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.config import settings
from app.models.category import CATEGORIES
from app.services.categorization.normalization import clean
from app.services.categorization.suggestion_text import prepared_text

ARTIFACT = Path(__file__).resolve().parents[3] / "ml" / "wallet_text_model.json"
logger = logging.getLogger(__name__)
TOKEN = re.compile(r"(?u)\b\w\w+\b")
# Frozen using validation only; see ml/refinement/selection.json.
BANK_ACCEPT_THRESHOLD = 0.99


@lru_cache(maxsize=1)
def load_bank_model():
    try:
        model = json.loads(
            ARTIFACT.with_name("bank_text_model.json").read_text(encoding="utf-8")
        )
        if model["format_version"] != 2:
            raise ValueError("Unsupported bank model")
        model["coef"] = np.asarray(model["coef"], dtype=float)
        model["intercept"] = np.asarray(model["intercept"], dtype=float)
        dimensions = sum(len(b["vocabulary"]) for b in model["blocks"])
        if (
            model["coef"].shape != (len(model["classes"]), dimensions)
            or not np.isfinite(model["coef"]).all()
        ):
            raise ValueError("Invalid bank model weights")
        return model
    except Exception:
        logger.exception("Bank classifier unavailable; abstaining")
        return None


def predict_bank_probabilities(text: str, model: dict) -> np.ndarray | None:
    text = (
        prepared_text(text)
        if model.get("normalization") == "review_context_v1"
        else clean(text)
    )
    scores = model["intercept"].copy()
    offset, found = 0, False
    for block in model["blocks"]:
        lo, hi = block["ngram_range"]
        if block["analyzer"] == "word":
            tokens = TOKEN.findall(text)
            terms = [
                " ".join(tokens[i : i + n])
                for n in range(lo, hi + 1)
                for i in range(len(tokens) - n + 1)
            ]
        else:
            terms = []
            for token in text.split():
                padded = " " + token + " "
                for n in range(lo, hi + 1):
                    terms.extend(
                        padded[i : i + n] for i in range(max(1, len(padded) - n + 1))
                    )
                    if n >= len(padded):
                        break
        counts = Counter(terms)
        values = {
            block["vocabulary"][t]: (1 + math.log(c) if block["sublinear_tf"] else c)
            * block["idf"][block["vocabulary"][t]]
            for t, c in counts.items()
            if t in block["vocabulary"]
        }
        norm = math.sqrt(sum(v * v for v in values.values()))
        if norm:
            found = True
            for i, v in values.items():
                scores += model["coef"][:, offset + i] * (v / norm)
        offset += len(block["vocabulary"])
    if not found:
        return None
    probs = np.exp(scores - scores.max())
    return probs / probs.sum()


@lru_cache(maxsize=1)
def load_suggestion_model():
    try:
        model = json.loads(
            ARTIFACT.with_name("suggestion_text_model.json").read_text(encoding="utf-8")
        )
        if (
            model["format_version"] != 2
            or model["normalization"] != "review_context_v1"
        ):
            raise ValueError("Unsupported review model")
        model["coef"] = np.asarray(model["coef"], dtype=float)
        model["intercept"] = np.asarray(model["intercept"], dtype=float)
        dimensions = sum(len(b["vocabulary"]) for b in model["blocks"])
        if model["coef"].shape != (len(model["classes"]), dimensions) or model[
            "intercept"
        ].shape != (len(model["classes"]),):
            raise ValueError("Invalid review model dimensions")
        if (
            not np.isfinite(model["coef"]).all()
            or not np.isfinite(model["intercept"]).all()
        ):
            raise ValueError("Invalid review model weights")
        return model
    except Exception:
        logger.exception("Review suggestions unavailable")
        return None


def suggest_categories(
    description: str, transaction_type: str = "expense"
) -> list[str]:
    """Review hints only. Never save a category, train, use memory or call an API."""
    from app.services.categorization.indian import ambiguous_refund, income_category

    if (
        not settings.ML_CATEGORIZATION_ENABLED
        or not description.strip()
        or ambiguous_refund(description)
    ):
        return []
    if transaction_type == "income":
        return ["Income"] if income_category(description) else []
    model = load_suggestion_model()
    if model is None:
        return []
    try:
        probabilities = predict_bank_probabilities(description, model)
        if probabilities is None or not np.isfinite(probabilities).all():
            return []
        indices = np.argsort(-probabilities, kind="stable")[:3]
        if float(probabilities[indices].sum()) < 0.5:
            return []
        return [
            model["classes"][int(i)]
            for i in indices
            if model["classes"][int(i)] in CATEGORIES
        ]
    except Exception:
        logger.exception("Review suggestion failed")
        return []


@lru_cache(maxsize=1)
def load_model():
    try:
        model = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        if model["format_version"] != 1:
            raise ValueError("Unsupported model format")
        model["coef"] = np.asarray(model["coef"], dtype=float)
        model["intercept"] = np.asarray(model["intercept"], dtype=float)
        if model["coef"].shape != (len(model["classes"]), len(model["vocabulary"])):
            raise ValueError("Invalid coefficient dimensions")
        if (
            not np.isfinite(model["coef"]).all()
            or not np.isfinite(model["intercept"]).all()
        ):
            raise ValueError("Non-finite model weights")
        return model
    except Exception:
        logger.exception("Local classifier unavailable; using existing fallbacks")
        return None


def predict_probabilities(text: str, model: dict) -> np.ndarray | None:
    """Match sklearn's default word unigram/bigram TF-IDF and softmax."""
    tokens = TOKEN.findall(text.lower())
    terms = tokens + [a + " " + b for a, b in zip(tokens, tokens[1:])]
    counts = Counter(terms)
    features = {
        model["vocabulary"][term]: count * model["idf"][model["vocabulary"][term]]
        for term, count in counts.items()
        if term in model["vocabulary"]
    }
    norm = math.sqrt(sum(value * value for value in features.values()))
    if not norm:
        return None
    scores = model["intercept"].copy()
    for index, value in features.items():
        scores += model["coef"][:, index] * (value / norm)
    probabilities = np.exp(scores - scores.max())
    return probabilities / probabilities.sum()


def categorize_with_model(description: str) -> str | None:
    if not settings.ML_CATEGORIZATION_ENABLED or not description.strip():
        return None
    bank = load_bank_model()
    if bank is not None:
        try:
            probabilities = predict_bank_probabilities(description, bank)
            if probabilities is not None:
                index = int(probabilities.argmax())
                category = bank["classes"][index]
                if (
                    probabilities[index] >= BANK_ACCEPT_THRESHOLD
                    and category in CATEGORIES
                ):
                    return category
        except Exception:
            logger.exception("Bank prediction failed; abstaining")
    return None


def categorize_with_legacy_model(description: str) -> str | None:
    model = load_model()
    if model is None:
        return None
    try:
        probabilities = predict_probabilities(description, model)
        if probabilities is None:
            return None
        index = int(probabilities.argmax())
        category = model["category_mapping"].get(model["classes"][index])
        if category not in CATEGORIES or probabilities[index] < model["threshold"]:
            return None
        return category
    except Exception:
        logger.exception("Local classifier prediction failed; using existing fallbacks")
        return None
