"""Review-only text preparation; automatic model preprocessing stays frozen."""

import re


def prepared_text(text: str) -> str:
    text = text.lower()
    text = re.sub(
        r"\b\d+\s+(?:[a-z]+\s+){0,5}(?:street|st|avenue|ave|blvd|boulevard|road|rd|lane|ln|drive|dr|court|ct|pkwy|parkway)\b.*$",
        " ",
        text,
    )
    text = re.sub(r"\b(?:ppd|web|ref|reference|id)\s*[:#]?\s*[a-z0-9]+", " ", text)
    text = re.sub(r"\b\d{3,}\b", " ", text)
    text = re.sub(r"\b(?=\w*[0-9])\w{8,}\b", " ", text)
    text = re.sub(
        r"\b(?:debit|credit|payment|purchase|authorized|pos|sq|tst|clv|pypl|paypal|pp|from|to)\b",
        " ",
        text,
    )
    return " ".join(re.findall(r"\b[a-z0-9]+\b", text))
