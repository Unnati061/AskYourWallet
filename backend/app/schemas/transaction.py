from __future__ import annotations
import uuid
from datetime import date as date_type, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field
from pydantic import field_validator, model_validator
from app.models.category import CATEGORIES


class TransactionBase(BaseModel):
    date: date_type
    description: str = Field(min_length=1, max_length=500)
    amount: Decimal = Field(gt=0, decimal_places=2)
    type: Literal["income", "expense"] = "expense"
    # None means "decide for me": the service runs the rules engine and, if that
    # misses, the LLM fallback. Sending "Other" explicitly is treated as a
    # deliberate choice and is never overwritten. In responses, None indicates
    # an unresolved category (Needs Review), not a confirmed Other category.
    category: Optional[str] = Field(default=None, max_length=100)
    merchant: Optional[str] = Field(default=None, max_length=255)
    notes: Optional[str] = None


class TransactionCreate(TransactionBase):
    remember_category: bool = True
    training_consent: bool = False


class CategorySuggestionRequest(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    type: Literal["income", "expense"] = "expense"


class CategorySuggestions(BaseModel):
    categories: list[str]
    requires_confirmation: bool = True
    explanations: dict[str, str] = Field(default_factory=dict)


class ReviewItem(BaseModel):
    id: uuid.UUID
    category: str

    @field_validator("category")
    @classmethod
    def canonical(cls, value):
        if value not in CATEGORIES:
            raise ValueError("Choose a canonical category")
        return value


class BulkReviewRequest(BaseModel):
    items: list[ReviewItem] = Field(min_length=1, max_length=100)
    remember_category: bool = True
    training_consent: bool = False

    @model_validator(mode="after")
    def unique_ids(self):
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate transaction ids")
        return self


class TransactionUpdate(BaseModel):
    # The alias matters here: with postponed annotations (PEP 563) the string
    # "Optional[date]" is resolved against the class namespace too, where the
    # field's own `= None` default shadows the imported `date` type. That made
    # the annotation collapse to Optional[None], so every PUT with a real date
    # was rejected with "date: Input should be None".
    date: Optional[date_type] = None
    description: Optional[str] = Field(default=None, min_length=1, max_length=500)
    amount: Optional[Decimal] = Field(default=None, gt=0, decimal_places=2)
    type: Optional[Literal["income", "expense"]] = None
    category: Optional[str] = Field(default=None, max_length=100)
    merchant: Optional[str] = Field(default=None, max_length=255)
    notes: Optional[str] = None
    remember_category: bool = True
    training_consent: bool = False


class TransactionResponse(TransactionBase):
    id: uuid.UUID
    user_id: uuid.UUID
    created_at: datetime
    category_warning: str | None = None
    preferred_category: str | None = None

    model_config = {"from_attributes": True}


class TransactionSummary(BaseModel):
    total_income: Decimal
    total_expenses: Decimal
    net_savings: Decimal
    savings_rate: float


class TransactionPage(BaseModel):
    """Paginated envelope so the table can render page controls."""

    items: list[TransactionResponse]
    total: int
    page: int
    size: int
    pages: int


class ImportResult(BaseModel):
    imported_count: int
    message: str
    needs_review_count: int = 0
