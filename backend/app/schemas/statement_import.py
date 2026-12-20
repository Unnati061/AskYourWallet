from datetime import date
from decimal import Decimal
from pydantic import BaseModel, Field


class PreviewRow(BaseModel):
    date: date
    description: str
    amount: Decimal
    type: str
    category: str | None


class StatementPreview(BaseModel):
    rows: list[PreviewRow]
    transaction_count: int
    skipped_count: int
    ignored_count: int
    skipped_rows: list[dict]
    sheets: list[str]
    columns: list[str]
    options: dict
    password_protected: bool
    money_in: Decimal
    money_out: Decimal
    fingerprint: str
    warnings: list[str] = Field(default_factory=list)
