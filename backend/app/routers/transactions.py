import math
import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from pydantic import BaseModel
from app.models.categorization_feedback import CategoryFeedback, MerchantPreference

from app.database import get_db
from app.deps import get_current_user
from app.models.user import User
from app.schemas.transaction import (
    ImportResult,
    TransactionCreate,
    TransactionPage,
    TransactionResponse,
    TransactionUpdate,
    CategorySuggestionRequest,
    CategorySuggestions,
    BulkReviewRequest,
)
from app.services.transaction import (
    bulk_create_transactions,
    count_transactions,
    create_transaction,
    delete_transaction,
    get_transaction,
    get_transactions,
    parse_csv_statement,
    update_transaction,
    bulk_confirm_review,
)
from app.services.categorization.memory import annotate_preference_conflicts

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB is generous for a CSV statement


@router.post("/category-suggestions", response_model=CategorySuggestions)
async def category_suggestions(
    data: CategorySuggestionRequest, current_user: User = Depends(get_current_user)
):
    """Local, non-persisting hints. No LLM or financial-history lookup."""
    from app.services.categorization.ml import suggest_categories
    from app.services.categorization.explanations import suggestion_explanations

    categories = suggest_categories(data.description, data.type)
    return CategorySuggestions(
        categories=categories,
        explanations=suggestion_explanations(data.description, categories),
    )


@router.post("/bulk-review")
async def bulk_review(
    data: BulkReviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return {"updated_count": await bulk_confirm_review(db, current_user.id, data)}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


class TrainingConsent(BaseModel):
    training_consent: bool


@router.get("/category-feedback")
async def category_feedback(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    rows = (
        (
            await db.execute(
                select(CategoryFeedback)
                .where(CategoryFeedback.user_id == current_user.id)
                .order_by(CategoryFeedback.created_at.desc())
                .limit(100)
            )
        )
        .scalars()
        .all()
    )
    return [
        dict(
            id=r.id,
            transaction_id=r.transaction_id,
            previous_category=r.previous_category,
            confirmed_category=r.confirmed_category,
            memory_saved=r.memory_saved,
            training_consent=r.training_consent,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.put("/category-feedback/{feedback_id}/consent")
async def feedback_consent(
    feedback_id: uuid.UUID,
    data: TrainingConsent,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(CategoryFeedback).where(
                CategoryFeedback.id == feedback_id,
                CategoryFeedback.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Feedback not found")
    row.training_consent = data.training_consent
    await db.commit()
    return {"training_consent": row.training_consent}


@router.delete("/category-memory", status_code=204)
async def forget_category_memory(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    await db.execute(
        delete(MerchantPreference).where(MerchantPreference.user_id == current_user.id)
    )
    await db.execute(
        delete(CategoryFeedback).where(CategoryFeedback.user_id == current_user.id)
    )
    await db.commit()


@router.get("", response_model=TransactionPage)
async def read_transactions(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    type: Optional[str] = Query(default=None, pattern="^(income|expense)$"),
    category: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=25, ge=1, le=200),
    needs_review: Optional[bool] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List the user's transactions, filtered and paginated."""
    offset = (page - 1) * size
    filters = {
        "start_date": start_date,
        "end_date": end_date,
        "type_": type,
        "category": category,
        "search": search,
        "needs_review": needs_review,
    }

    items = await get_transactions(
        db, current_user.id, limit=size, offset=offset, **filters
    )
    await annotate_preference_conflicts(db, current_user.id, items)
    total = await count_transactions(db, current_user.id, **filters)

    return TransactionPage(
        items=[TransactionResponse.model_validate(tx) for tx in items],
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.post(
    "", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED
)
async def add_transaction(
    data: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add a transaction manually. Category is auto-derived when omitted."""
    return await create_transaction(db, data, current_user.id)


@router.post(
    "/import", response_model=ImportResult, status_code=status.HTTP_201_CREATED
)
async def import_transactions(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Import transactions from a CSV bank statement."""
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are supported.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File is larger than the 5 MB limit.",
        )

    try:
        parsed = await run_in_threadpool(parse_csv_statement, content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 -- malformed CSV shapes surface here
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not parse the CSV file: {exc}",
        )

    if not parsed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No importable rows found. Check that the file has date, description and amount columns.",
        )

    count = await bulk_create_transactions(db, parsed, current_user.id)
    return ImportResult(
        imported_count=count,
        needs_review_count=sum(tx["category"] is None for tx in parsed),
        message=f"Imported {count} transaction{'s' if count != 1 else ''}. "
        f"{sum(tx['category'] is None for tx in parsed)} need category review.",
    )


# Declared after /import so the literal path is not swallowed by the UUID route.
@router.get("/{transaction_id}", response_model=TransactionResponse)
async def read_transaction(
    transaction_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single transaction by ID."""
    tx = await get_transaction(db, transaction_id, current_user.id)
    if not tx:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found"
        )
    return tx


@router.put("/{transaction_id}", response_model=TransactionResponse)
async def edit_transaction(
    transaction_id: uuid.UUID,
    data: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Modify an existing transaction."""
    tx = await update_transaction(db, transaction_id, current_user.id, data)
    if not tx:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found"
        )
    return tx


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_transaction(
    transaction_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a transaction."""
    if not await delete_transaction(db, transaction_id, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found"
        )
    return None
