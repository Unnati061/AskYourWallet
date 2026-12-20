"""Purpose-specific Indian narration rules; a UPI reference alone is not a category."""

import re


def ambiguous_refund(description: str) -> bool:
    return bool(re.search(r"\b(?:refund|reversal|reversed)\b", description, re.I))


def income_category(description: str) -> str | None:
    """A receipt is not earnings without purpose evidence. Never infer from CR/UPI."""
    if ambiguous_refund(description):
        return None
    if re.search(r"\b(?:salary|payroll|paycheck|pension|dividends?|interest\s+credit(?:ed)?)\b", description, re.I):
        return "Income"
    return None


def indian_category(description: str) -> str | None:
    if ambiguous_refund(description):
        return None
    text = " ".join(re.findall(r"[a-z]+", description.lower()))
    rules = [
        (r"\b(?:swiggy instamart|instamart|bigbasket|blinkit|zepto)\b", "Groceries"),
        (r"\b(?:swiggy|zomato|uber eats)\b", "Dining"),
        (
            r"\b(?:uber trip|ola cabs|rapido ride|metro recharge|petrol pump|hp petrol|indian oil|bharat petroleum)\b",
            "Transport",
        ),
        (
            r"\b(?:electricity bill|bescom|bses rajdhani|mahadiscom|airtel postpaid|jio recharge|water bill)\b",
            "Utilities",
        ),
        (r"\b(?:pharmeasy|apollo pharmacy|netmeds)\b", "Healthcare"),
        (r"\b(?:hdfc life|lic premium|bajaj allianz|icici prudential)\b", "Insurance"),
        (r"\b(?:school fees|college tuition|exam fee)\b", "Education"),
        (
            r"\b(?:own account transfer|self transfer|transfer to savings|transfer from savings)\b",
            "Transfer",
        ),
    ]
    for pattern, category in rules:
        if re.search(pattern, text):
            return category
    return None
