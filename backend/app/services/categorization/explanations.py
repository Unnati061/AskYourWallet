"""Discriminative text evidence for review, not a confidence guarantee."""

from app.services.categorization.ml import load_suggestion_model, TOKEN
from app.services.categorization.suggestion_text import prepared_text


def suggestion_explanations(description, categories):
    if not categories:
        return {}
    if categories == ["Income"]:
        return {
            "Income": "The description contains an earnings term such as salary or interest credit. Verify the purpose before saving."
        }
    model = load_suggestion_model()
    if model is None:
        return {}
    tokens = TOKEN.findall(prepared_text(description))
    terms = tokens + [a + " " + b for a, b in zip(tokens, tokens[1:])]
    vocab = model["blocks"][0]["vocabulary"]
    explanations = {}
    for category in categories:
        index = model["classes"].index(category)
        candidates = []
        for term in set(terms):
            if term in vocab:
                j = vocab[term]
                # Only call a term evidence when it favors this class over every
                # alternative, not merely over the average (which over-explains
                # weak runner-up suggestions such as Healthcare for groceries).
                alternative = max(
                    float(row[j])
                    for i, row in enumerate(model["coef"])
                    if i != index
                )
                weight = float(model["coef"][index, j]) - alternative
                if weight > 0:
                    candidates.append((weight, term))
        strongest = [term for _, term in sorted(candidates, reverse=True)[:3]]
        explanations[category] = (
            f"Text evidence: {', '.join(strongest)}. "
            if strongest
            else "Limited text evidence. "
        ) + "Based on public training patterns, not verified purchase contents."
    return explanations
