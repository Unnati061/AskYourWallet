"""Private contextual preferences and consented correction history.

Revision ID: d4e5f6a7b890
Revises: b1f2a7d94c10
"""

from alembic import op
import sqlalchemy as sa

revision = "d4e5f6a7b890"
down_revision = "b1f2a7d94c10"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "merchant_preferences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("context_key", sa.String(64), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column(
            "source_transaction_id",
            sa.Uuid(),
            sa.ForeignKey("transactions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "user_id", "context_key", name="uq_merchant_preference_owner_key"
        ),
    )
    op.create_index(
        "ix_merchant_preferences_user_id", "merchant_preferences", ["user_id"]
    )
    op.create_table(
        "category_feedback",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "transaction_id",
            sa.Uuid(),
            sa.ForeignKey("transactions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_category", sa.String(100), nullable=True),
        sa.Column("confirmed_category", sa.String(100), nullable=False),
        sa.Column("description_snapshot", sa.Text(), nullable=False),
        sa.Column("transaction_type", sa.String(10), nullable=False),
        sa.Column(
            "memory_saved", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "training_consent", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_category_feedback_user_id", "category_feedback", ["user_id"])
    op.create_index(
        "ix_category_feedback_transaction_id", "category_feedback", ["transaction_id"]
    )


def downgrade():
    op.drop_table("category_feedback")
    op.drop_table("merchant_preferences")
