"""Conservative numerical support check, not semantic/hallucination proof."""

import re
from decimal import Decimal, InvalidOperation

NUMBER = re.compile(r"(?<!\w)[+-]?\d[\d,]*(?:\.\d+)?(?!\w)")


def numeric_tokens(text):
    result = set()
    for match in NUMBER.finditer(str(text)):
        try:
            result.add(Decimal(match.group().replace(",", "")))
        except InvalidOperation:
            pass
    return result


def supported_numbers(answer, results):
    allowed = set()

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key not in {"description", "merchant", "note", "error"}:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, (str, int, float, Decimal)) and not isinstance(
            value, bool
        ):
            allowed.update(numeric_tokens(value))

    for result in results:
        walk(result)
    allowed |= {abs(number) for number in allowed}
    return numeric_tokens(answer) <= allowed


def deterministic_answer(results):
    """Only render available results; do not improvise calculations in prose."""
    if not results:
        return "I could not verify an answer from your ledger. Please try a specific month, category or merchant."
    r = results[-1]
    money = lambda n: f"₹{Decimal(str(n)):,.2f}"
    if "categories" in r:
        if not r["categories"]:
            return f"No spending data was found for {r['month']}."
        lines = [f"Total spent in {r['month']}: {money(r['total_spent'])}."]
        lines += [f"- {v['category']}: {money(v['amount'])}" for v in r["categories"]]
        return "\n".join(lines)
    if "transactions" in r:
        suffix = (
            "This is a limited page, not the total of all matching transactions."
            if r["truncated"]
            else "This total covers the returned rows."
        )
        return f"Returned {r['count']} transactions totaling {money(r['total_amount'])}. {suffix}"
    if "budgets" in r:
        if not r["budgets"]:
            return f"No budgets are set for {r['month']}."
        return "\n".join(
            f"- {v['category']}: {money(v['spent'])} spent of {money(v['monthly_limit'])}; {money(v['remaining'])} remaining."
            for v in r["budgets"]
        )
    if "trend" in r:
        return "\n".join(
            f"- {v['month']}: income {money(v['income'])}, expenses {money(v['expenses'])}, net {money(v['net'])}."
            for v in r["trend"]
        )
    return "The lookup completed, but I could not verify a financial summary. Please try a more specific question."
