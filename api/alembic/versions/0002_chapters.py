"""Track chapter parsing and preserve extracted blocks and corrections."""

from alembic import op
import sqlalchemy as sa

revision = "0002_chapters"
down_revision = "0001_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("subject", sa.Text(), nullable=False, server_default="other"))
    op.add_column("documents", sa.Column("status", sa.Text(), nullable=False, server_default="failed"))
    op.add_column("documents", sa.Column("error", sa.Text()))
    op.add_column("documents", sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("documents", sa.Column("page_count", sa.Integer()))
    op.add_column("documents", sa.Column("source_etag", sa.Text()))
    op.add_column("documents", sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ))
    op.execute("UPDATE documents SET error = 'This chapter has not been parsed. Select Retry parsing.'")
    op.create_check_constraint(
        "documents_status", "documents", "status IN ('queued', 'parsing', 'ready', 'failed')"
    )
    op.create_table(
        "document_blocks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reading_order", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("regions", sa.JSON(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("source_label", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("table_data", sa.JSON()),
        sa.Column("crop_key", sa.Text()),
        sa.Column("corrected_text", sa.Text()),
        sa.UniqueConstraint("document_id", "reading_order"),
    )


def downgrade() -> None:
    op.drop_table("document_blocks")
    op.drop_constraint("documents_status", "documents", type_="check")
    for column in ("updated_at", "source_etag", "page_count", "attempt", "error", "status", "subject"):
        op.drop_column("documents", column)
