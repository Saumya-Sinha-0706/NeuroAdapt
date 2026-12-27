import re
from tempfile import SpooledTemporaryFile
from typing import Literal
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from starlette.concurrency import run_in_threadpool

from neuroadapt.chapters import blocks, chapter_fields, documents, reconcile_attempt, register_chapter, retry_chapter
from neuroadapt.db import engine
from neuroadapt.guide_api import router as guide_router
from neuroadapt.metrics import metric
from neuroadapt.pdf import MAX_PDF_BYTES, InvalidPDF, open_pdf, page_image, png_bytes
from neuroadapt.publishing import router as publishing_router
from neuroadapt.publishing_tables import drafts
from neuroadapt.storage import get_object, put_object, source_bytes
from neuroadapt.teacher import Teacher, owned_chapter, router as teacher_router

app = FastAPI(title="NeuroAdapt API")
app.include_router(guide_router)
app.include_router(teacher_router)
app.include_router(publishing_router)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception:
        metric("ApiErrors")
        raise
    if response.status_code >= 500:
        metric("ApiErrors")
    if request.url.path != "/health":
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


Subject = Literal["biology", "history", "maths", "other"]


@app.exception_handler(ClientError)
@app.exception_handler(BotoCoreError)
async def storage_error(request: Request, exc):
    return JSONResponse({"detail": "The private source storage is unavailable."}, status_code=503)


@app.get("/health")
def health() -> dict[str, Literal["ok"]]:
    return {"status": "ok"}


class Correction(BaseModel):
    text: str | None = Field(max_length=50000)


def find_chapter(chapter_id: UUID, teacher: Teacher):
    with engine().connect() as db:
        return owned_chapter(db, chapter_id, teacher["id"])


def save_upload(file, title: str, subject: Subject, teacher_id: UUID):
    file.seek(0)
    if not re.search(rb"%PDF-[12]\.[0-9]", file.read(1024)):
        raise HTTPException(415, "Choose a valid PDF file.")
    file.seek(0)
    key = f"chapters/{uuid4()}/chapter.pdf"
    etag = put_object(key, file, "application/pdf")
    return register_chapter(title, subject, key, etag, teacher_id)


@app.post("/chapters", status_code=201)
async def upload_chapter(
    request: Request, teacher: Teacher, title: str = Query(min_length=1, max_length=180), subject: Subject = Query(),
):
    title = title.strip()
    if not title or "\x00" in title:
        raise HTTPException(422, "Enter a chapter title.")
    content_type = request.headers.get("content-type", "").partition(";")[0].lower()
    if content_type not in {"", "application/pdf", "application/octet-stream"}:
        raise HTTPException(415, "Choose a valid PDF file.")
    with SpooledTemporaryFile(max_size=4 * 1024 * 1024) as file:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_PDF_BYTES:
                raise HTTPException(413, "The PDF must be 50 MiB or smaller.")
            file.write(chunk)
        chapter_id = await run_in_threadpool(save_upload, file, title, subject, teacher["id"])
    return {"id": chapter_id}


@app.get("/chapters")
def list_chapters(teacher: Teacher):
    with engine().connect() as db:
        active = db.execute(select(
            documents.c.id, documents.c.status, documents.c.attempt, documents.c.updated_at
        ).where(documents.c.teacher_id == teacher["id"], documents.c.status.in_(("queued", "parsing")))).mappings().all()
    for chapter in active:
        reconcile_attempt(chapter)
    with engine().connect() as db:
        return [dict(row) for row in db.execute(
            select(*chapter_fields).where(documents.c.teacher_id == teacher["id"]).order_by(documents.c.created_at.desc(), documents.c.id)
        ).mappings()]


@app.get("/chapters/{chapter_id}")
def chapter_detail(chapter_id: UUID, teacher: Teacher):
    chapter = find_chapter(chapter_id, teacher)
    reconcile_attempt(chapter)
    with engine().connect() as db:
        result = dict(db.execute(select(*chapter_fields).where(documents.c.id == chapter_id)).mappings().one())
        result["blocks"] = [
            {**{key: value for key, value in row.items() if key not in {"crop_key", "document_id"}},
             "has_crop": bool(row["crop_key"])}
            for row in db.execute(select(blocks).where(
                blocks.c.document_id == chapter_id
            ).order_by(blocks.c.reading_order)).mappings()
        ] if result["status"] == "ready" else []
    return result


@app.post("/chapters/{chapter_id}/retry", status_code=202)
def retry(chapter_id: UUID, teacher: Teacher):
    find_chapter(chapter_id, teacher)
    if not retry_chapter(chapter_id):
        raise HTTPException(409, "Only failed chapters can be retried.")
    return {"id": chapter_id}


@app.patch("/chapters/{chapter_id}/blocks/{block_id}")
def correct_block(chapter_id: UUID, block_id: UUID, correction: Correction, teacher: Teacher):
    if correction.text and "\x00" in correction.text:
        raise HTTPException(422, "Remove null characters from the correction.")
    with engine().begin() as db:
        owned_chapter(db, chapter_id, teacher["id"], lock=True)
        target = (blocks.c.id == block_id, blocks.c.document_id == chapter_id)
        row = db.execute(select(blocks.c.corrected_text).where(*target)).one_or_none()
        if row is None:
            raise HTTPException(404, "Block not found.")
        if row.corrected_text != correction.text:
            db.execute(update(blocks).where(*target).values(corrected_text=correction.text))
            db.execute(delete(drafts).where(drafts.c.document_id == chapter_id))
    return {"corrected_text": correction.text}


@app.get("/chapters/{chapter_id}/source")
def original_pdf(chapter_id: UUID, teacher: Teacher):
    chapter = find_chapter(chapter_id, teacher)
    source, _ = source_bytes(chapter["object_key"], chapter["source_etag"])
    return Response(source, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="chapter.pdf"',
    })


@app.get("/chapters/{chapter_id}/pages/{page_number}")
def source_page(chapter_id: UUID, page_number: int, teacher: Teacher):
    chapter = find_chapter(chapter_id, teacher)
    if chapter["status"] != "ready" or not 1 <= page_number <= chapter["page_count"]:
        raise HTTPException(404, "Source page not found.")
    source, _ = source_bytes(chapter["object_key"], chapter["source_etag"])
    try:
        with open_pdf(source) as document:
            image = page_image(document, page_number)
    except InvalidPDF as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(png_bytes(image), media_type="image/png")


@app.get("/chapters/{chapter_id}/blocks/{block_id}/crop")
def source_crop(chapter_id: UUID, block_id: UUID, teacher: Teacher):
    with engine().connect() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        key = db.execute(select(blocks.c.crop_key).where(
            blocks.c.document_id == chapter_id, blocks.c.id == block_id
        )).scalar_one_or_none()
    if not key:
        raise HTTPException(404, "Source crop not found.")
    with get_object(key)["Body"] as body:
        return Response(body.read(), media_type="image/png")
