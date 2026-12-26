from contextlib import closing
from functools import cache
from itertools import groupby
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from sqlalchemy import JSON, String, Uuid, column, select, table
from sqlalchemy.dialects.postgresql import insert

from neuroadapt.chapters import blocks, documents
from neuroadapt.db import engine
from neuroadapt.guide import InvalidGuide, build_guide, digest, input_revision
from neuroadapt.guide_extract import QUOTE, Block, quote_candidates, quote_key
from neuroadapt.guide_schema import Schema, StudyGuide
from neuroadapt.guide_verify import (
    REVIEW_QUOTE, VERSION as VERIFY_VERSION, Review, ReviewedGuide, quote_source_ids, verify_guide,
)
from neuroadapt.pdf import open_pdf
from neuroadapt.storage import source_bytes
from neuroadapt.teacher import Teacher, owned_chapter

router = APIRouter()
cache_table = table(
    "guide_cache", column("document_id", Uuid()), column("stage", String()),
    column("input_hash", String()), column("result", JSON()),
)


def chapter_snapshot(chapter_id, db):
    # One statement snapshots metadata and block corrections together.
    statement = select(
        documents.c.id, documents.c.title, documents.c.subject, documents.c.status,
        documents.c.attempt, documents.c.source_etag, documents.c.object_key, blocks.c.id.label("block_id"),
        blocks.c.type, blocks.c.source_label, blocks.c.text, blocks.c.corrected_text,
        blocks.c.page_number, blocks.c.crop_key, blocks.c.regions,
    ).select_from(documents.outerjoin(blocks, documents.c.id == blocks.c.document_id)).where(
        documents.c.id == chapter_id
    ).order_by(blocks.c.reading_order)
    result = db.execute(statement).mappings().all()
    if not result:
        raise HTTPException(404, "Chapter not found.")
    if result[0]["status"] != "ready":
        raise HTTPException(409, "Wait for the chapter blocks to finish parsing.")
    return result[0], [
        Block(row["block_id"], row["type"], row["source_label"], row["text"],
              row["corrected_text"], row["page_number"], bool(row["crop_key"]), row["regions"])
        for row in result if row["block_id"] is not None
    ]


def select_cache(chapter_id, stage, key):
    return select(cache_table.c.result).where(
        cache_table.c.document_id == chapter_id, cache_table.c.stage == stage, cache_table.c.input_hash == key,
    )


def read_cache(chapter_id, stage, key):
    with engine().connect() as db:
        return db.execute(select_cache(chapter_id, stage, key)).scalar_one_or_none()


def cached_stage(chapter_id, stage, key, schema, produce, validate):
    existing = read_cache(chapter_id, stage, key)
    if existing is not None:
        result = schema.model_validate(existing)
        validate(result)
        return result
    result = produce()
    validate(result)
    with engine().begin() as db:
        db.execute(insert(cache_table).values(
            document_id=chapter_id, stage=stage, input_hash=key, result=result.model_dump(mode="json"),
        ).on_conflict_do_nothing())
        stored = db.execute(select_cache(chapter_id, stage, key)).scalar_one()
    result = schema.model_validate(stored)
    validate(result)
    return result


def read_original_quotes(chapter, rows, candidates_for=quote_candidates, pattern=QUOTE):
    spans = []
    for row in rows:
        candidates = candidates_for(row)
        if candidates is None or candidates:
            spans.extend((region["page"], row.id, region, candidates) for region in row.regions or [])
    originals = {}
    if not spans:
        return originals
    source, _ = source_bytes(chapter["object_key"], chapter["source_etag"])
    with open_pdf(source) as pdf:
        for number, regions in groupby(sorted(spans, key=lambda span: span[0]), key=lambda span: span[0]):
            with closing(pdf[number - 1]) as page, closing(page.get_textpage()) as text_page:
                width, height = page.get_size()
                for _, block_id, region, candidates in regions:
                    native = text_page.get_text_bounded(
                        left=max(0, region["left"] * width - 1), right=min(width, region["right"] * width + 1),
                        bottom=max(0, (1 - region["bottom"]) * height - 1),
                        top=min(height, (1 - region["top"]) * height + 1),
                    )
                    verified = originals.setdefault(block_id, {})
                    for match in pattern.finditer(native):
                        key = quote_key(match[0])
                        if candidates is None or key in candidates:
                            verified.setdefault(key, match[0])
    return {block_id: tuple(quotes.values()) for block_id, quotes in originals.items()}


class FlagUpdate(Schema):
    revision: str
    version: str
    resolved: bool


def check_current(chapter_id, revision, db=None):
    if db is None:
        with engine().connect() as connection:
            return check_current(chapter_id, revision, connection)
    latest, latest_rows = chapter_snapshot(chapter_id, db)
    if revision != input_revision(latest, latest_rows):
        raise HTTPException(409, "The chapter changed. Reload the current draft.")


def original_quote_reader(chapter, rows):
    @cache
    def originals():
        return read_original_quotes(chapter, rows)

    def quotes_for(row):
        return originals().get(row.id, ()) if quote_candidates(row) else ()

    return quotes_for


def verification_key(revision):
    return digest([VERIFY_VERSION, revision])


def resolve_stage(revision):
    return f"review/{verification_key(revision)}"


def verify_draft(chapter, guide, rows):
    quoted_ids = quote_source_ids(guide)
    originals = read_original_quotes(chapter, [row for row in rows if row.id in quoted_ids],
                                     lambda _: None, REVIEW_QUOTE)
    return verify_guide(guide, rows, lambda row: originals.get(row.id, ()))


def with_review(chapter, guide, rows):
    chapter_id = chapter["id"]
    report = cached_stage(
        chapter_id, "verify", verification_key(guide.revision), Review,
        lambda: verify_draft(chapter, guide, rows), lambda _: None,
    )
    stage = resolve_stage(guide.revision)
    with engine().connect() as db:
        decisions = dict(db.execute(select(cache_table.c.input_hash, cache_table.c.result).where(
            cache_table.c.document_id == chapter_id, cache_table.c.stage == stage,
        )).tuples().all())
    for flag in report.flags:
        flag.resolved = decisions.get(flag.id, {}).get("resolved", False)
    report.flags.sort(key=lambda flag: flag.resolved)
    check_current(chapter_id, guide.revision)
    return ReviewedGuide(**guide.model_dump(), review=report)


@router.get("/chapters/{chapter_id}/guide")
def get_guide(chapter_id: UUID, teacher: Teacher) -> ReviewedGuide | None:
    with engine().connect() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        chapter, rows = chapter_snapshot(chapter_id, db)
    revision = input_revision(chapter, rows)
    result = read_cache(chapter_id, "guide", revision)
    if result is None:
        return None
    return with_review(chapter, StudyGuide.model_validate(result), rows)


@router.post("/chapters/{chapter_id}/guide")
def generate_guide(chapter_id: UUID, teacher: Teacher) -> ReviewedGuide:
    with engine().connect() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        chapter, rows = chapter_snapshot(chapter_id, db)
    revision = input_revision(chapter, rows)
    quotes_for = original_quote_reader(chapter, rows)

    def cached(stage, key, schema, produce, validate):
        return cached_stage(chapter_id, stage, key, schema, produce, validate)

    try:
        guide = cached(
            "guide", revision, StudyGuide, lambda: build_guide(chapter, rows, revision, cached, quotes_for),
            lambda _: check_current(chapter_id, revision),
        )
        return with_review(chapter, guide, rows)
    except InvalidGuide as exc:
        raise HTTPException(422, str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(422, "Generation produced invalid study guide data.") from exc


@router.patch("/chapters/{chapter_id}/guide/flags/{flag_id}")
def update_flag(chapter_id: UUID, flag_id: str, update: FlagUpdate, teacher: Teacher) -> FlagUpdate:
    with engine().begin() as db:
        owned_chapter(db, chapter_id, teacher["id"], lock=True)
        check_current(chapter_id, update.revision, db)
        if update.version != VERIFY_VERSION:
            raise HTTPException(409, "The checks changed. Reload the current draft.")
        report = db.execute(select_cache(chapter_id, "verify", verification_key(update.revision))).scalar_one_or_none()
        if report is None or not any(flag["id"] == flag_id for flag in report["flags"]):
            raise HTTPException(404, "Review flag not found.")
        statement = insert(cache_table).values(
            document_id=chapter_id, stage=resolve_stage(update.revision), input_hash=flag_id,
            result={"resolved": update.resolved},
        )
        db.execute(statement.on_conflict_do_update(
            index_elements=["document_id", "stage", "input_hash"], set_={"result": statement.excluded.result},
        ))
    return update
