from datetime import datetime, timedelta, timezone
import logging
from uuid import UUID, uuid4

from redis.exceptions import RedisError
from rq.exceptions import NoSuchJobError
from rq.job import Callback, Job, JobStatus
from sqlalchemy import JSON, DateTime, Integer, String, Uuid, column, func, select, table, update
from sqlalchemy.dialects.postgresql import insert

from neuroadapt.db import engine
from neuroadapt.metrics import metric
from neuroadapt.worker import job_queue

logger = logging.getLogger(__name__)

documents = table(
    "documents",
    column("id", Uuid()), column("teacher_id", Uuid()), column("title", String()), column("object_key", String()),
    column("subject", String()), column("status", String()), column("error", String()),
    column("attempt", Integer()), column("page_count", Integer()), column("source_etag", String()),
    column("created_at", DateTime(timezone=True)), column("updated_at", DateTime(timezone=True)),
)
blocks = table(
    "document_blocks",
    column("id", Uuid()), column("document_id", Uuid()), column("reading_order", Integer()),
    column("page_number", Integer()), column("regions", JSON()), column("type", String()),
    column("source_label", String()), column("text", String()), column("table_data", JSON()),
    column("crop_key", String()), column("corrected_text", String()),
)

chapter_fields = (
    documents.c.id, documents.c.title, documents.c.subject, documents.c.status,
    documents.c.error, documents.c.page_count,
)


def job_id(chapter_id: UUID, attempt: int) -> str:
    return f"chapter-{chapter_id}-{attempt}"


def chapter_attempt(chapter_id: UUID, attempt: int):
    return update(documents).where(documents.c.id == chapter_id, documents.c.attempt == attempt)


def fail_attempt(chapter_id: UUID, attempt: int, message: str, *, status: str | None = None):
    statement = chapter_attempt(chapter_id, attempt).where(
        documents.c.status.in_(("queued", "parsing"))
    )
    if status:
        statement = statement.where(documents.c.status == status)
    with engine().begin() as db:
        changed = db.execute(statement.values(status="failed", error=message, updated_at=func.now())).rowcount
    if changed:
        metric("FailedJobs", chapter_id=str(chapter_id), attempt=attempt)


def enqueue(chapter_id: UUID, attempt: int):
    try:
        job_queue().enqueue(
            "neuroadapt.extract.parse_chapter", str(chapter_id), attempt,
            job_id=job_id(chapter_id, attempt), job_timeout="45m",
            on_failure=Callback("neuroadapt.extract.parsing_failed"),
        )
    except RedisError:
        logger.exception("Could not dispatch chapter %s", chapter_id)
        fail_attempt(chapter_id, attempt, "The parsing queue was unavailable. Select Retry parsing.", status="queued")


def register_chapter(title: str, subject: str, key: str, etag: str | None, teacher_id: UUID):
    chapter_id = uuid4()
    with engine().begin() as db:
        created = db.execute(insert(documents).values(
            id=chapter_id, teacher_id=teacher_id, title=title, subject=subject, object_key=key,
            source_etag=etag, status="queued", attempt=1,
        ).on_conflict_do_nothing(index_elements=[documents.c.object_key]).returning(documents.c.id)).scalar_one_or_none()
        if created is None:
            existing = db.execute(
                select(documents.c.id, documents.c.teacher_id).where(documents.c.object_key == key)
            ).one()
            if existing.teacher_id != teacher_id:
                raise ValueError("This source is already registered. Check its chapter ownership.")
            return existing.id
    enqueue(chapter_id, 1)
    return chapter_id


def retry_chapter(chapter_id: UUID) -> bool:
    with engine().begin() as db:
        attempt = db.execute(update(documents).where(
            documents.c.id == chapter_id, documents.c.status == "failed"
        ).values(
            status="queued", attempt=documents.c.attempt + 1, error=None, updated_at=func.now()
        ).returning(documents.c.attempt)).scalar_one_or_none()
    if attempt is None:
        return False
    enqueue(chapter_id, attempt)
    return True


def reconcile_attempt(chapter):
    if chapter["status"] not in ("queued", "parsing"):
        return
    now = datetime.now(timezone.utc)
    # Give the API time to dispatch before treating a missing job as interrupted.
    if now - chapter["updated_at"] < timedelta(minutes=2):
        return
    chapter_id, attempt = chapter["id"], chapter["attempt"]
    try:
        job = Job.fetch(job_id(chapter_id, attempt), connection=job_queue().connection)
        status = job.get_status(refresh=False)
        if status == JobStatus.QUEUED:
            return
        if (
            status == JobStatus.STARTED and job.last_heartbeat
            and now - job.last_heartbeat < timedelta(minutes=3)
        ):
            return
    except NoSuchJobError:
        pass
    except RedisError:
        return
    fail_attempt(
        chapter_id, attempt, "Parsing was interrupted. Select Retry parsing.",
        status=chapter["status"],
    )
