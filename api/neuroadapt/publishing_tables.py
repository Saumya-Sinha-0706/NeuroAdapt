from sqlalchemy import DateTime, Integer, JSON, String, Uuid, column, table

drafts = table(
    "guide_drafts", column("document_id", Uuid()), column("revision", String()), column("state", JSON()),
)
publications = table(
    "guide_publications", column("id", Uuid()), column("document_id", Uuid()),
    column("version", Integer()), column("snapshot", JSON()), column("manifest", JSON()),
    column("created_at", DateTime(timezone=True)),
)
links = table(
    "student_links", column("id", Uuid()), column("publication_id", Uuid()), column("token_hash", String()),
    column("revoked_at", DateTime(timezone=True)), column("created_at", DateTime(timezone=True)),
)
reports = table(
    "guide_reports", column("id", Uuid()), column("publication_id", Uuid()), column("item_id", String()),
    column("message", String()), column("created_at", DateTime(timezone=True)), column("resolved_at", DateTime(timezone=True)),
)
