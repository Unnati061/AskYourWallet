"""Shared bank-description normalization for training and offline inference."""
import re

PREFIX = re.compile(r"^(?:\[(?:debit|credit)\]\s*|preapproved payment(?: bill user payment)?\s*:?\s*|express checkout payment\s*:?\s*|withdrawal from\s*|preauthorized deposit from\s*|paypal inst xfer\s*|paypal\s*\*?\s*|pypl\s*\*?\s*|pp\s*\*\s*|sq\s*\*\s*|tst\s*\*\s*|clv\s*\*\s*)", re.I)

def clean(text: str) -> str:
    text = str(text).lower().strip()
    while True:
        stripped = PREFIX.sub("", text).strip()
        if stripped == text:
            break
        text = stripped
    text = re.sub(r"\b\w*\d\w*\b", " ", text)
    return " ".join(re.findall(r"[a-z]+", text))
