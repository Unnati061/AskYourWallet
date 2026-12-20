"""Fail-closed validation before any model-selected database query."""

from datetime import date, datetime
from typing import Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)
from app.models.category import CATEGORIES


class ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TransactionArguments(ToolArguments):
    start_date: date | None = None
    end_date: date | None = None
    type: Literal["income", "expense"] | None = None
    category: str | None = None
    search: str | None = Field(default=None, max_length=200)
    limit: StrictInt | None = Field(default=None, ge=1)

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def iso_dates_only(cls, value):
        if value is not None:
            if not isinstance(value, str) or len(value) != 10:
                raise ValueError("Use YYYY-MM-DD")
            date.fromisoformat(value)
        return value

    @field_validator("category")
    @classmethod
    def canonical_category(cls, value):
        if value is not None and value not in [*CATEGORIES, "Needs Review"]:
            raise ValueError("Unknown category")
        return value

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not follow end_date")
        return self


class MonthArguments(ToolArguments):
    month: str | None = None

    @field_validator("month")
    @classmethod
    def valid_month(cls, value):
        if value is None:
            return value
        for fmt in ["%Y-%m", "%Y-%m-%d", "%Y/%m"]:
            try:
                parsed = datetime.strptime(value, fmt)
                if not 2000 <= parsed.year <= 2100:
                    raise ValueError("Month outside supported range")
                return parsed.strftime("%Y-%m")
            except ValueError:
                pass
        raise ValueError("Use a valid YYYY-MM month")


class TrendArguments(ToolArguments):
    months: StrictInt | None = Field(default=None, ge=1)


ARGUMENT_MODELS = {
    "get_transactions": TransactionArguments,
    "get_spending_by_category": MonthArguments,
    "get_budget_status": MonthArguments,
    "get_monthly_trend": TrendArguments,
}
