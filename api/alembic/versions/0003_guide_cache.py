"""Persist versioned study guide stages."""

from alembic import op
import sqlalchemy as sa

revision = "0003_guide_cache"
down_revision = "0002_chapters"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guide_cache",
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("stage", sa.Text(), primary_key=True),
        sa.Column("input_hash", sa.String(64), primary_key=True),
        sa.Column("result", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("guide_cache")
