"""Add teacher ownership, draft approvals, and private publishing."""

from alembic import op
import sqlalchemy as sa

revision = "0004_teacher_publishing"
down_revision = "0003_guide_cache"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "teachers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(120), unique=True, nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
    )
    op.add_column("documents", sa.Column("teacher_id", sa.Uuid()))
    op.create_foreign_key("documents_teacher_fk", "documents", "teachers", ["teacher_id"], ["id"])
    op.create_index("documents_teacher_idx", "documents", ["teacher_id"])
    op.create_table(
        "teacher_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("teacher_id", sa.Uuid(), sa.ForeignKey("teachers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "guide_drafts",
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.String(64), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
    )
    op.create_table(
        "guide_publications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("document_id", "version"),
    )
    op.create_table(
        "student_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("publication_id", sa.Uuid(), sa.ForeignKey("guide_publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("student_links_publication_idx", "student_links", ["publication_id"])
    op.create_table(
        "guide_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("publication_id", sa.Uuid(), sa.ForeignKey("guide_publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_id", sa.String(80)),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )
    op.create_index("guide_reports_publication_idx", "guide_reports", ["publication_id"])


def downgrade():
    for name in ("guide_reports", "student_links", "guide_publications", "guide_drafts", "teacher_sessions"):
        op.drop_table(name)
    op.drop_index("documents_teacher_idx", table_name="documents")
    op.drop_constraint("documents_teacher_fk", "documents", type_="foreignkey")
    op.drop_column("documents", "teacher_id")
    op.drop_table("teachers")
