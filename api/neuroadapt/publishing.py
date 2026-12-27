"""Review editable guide items and publish immutable student versions."""

from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Path, Response
from pydantic import Field, StringConstraints, field_validator
from sqlalchemy import func, insert, select, update

from neuroadapt.chapters import blocks
from neuroadapt.db import engine
from neuroadapt.guide import InvalidGuide, input_revision
from neuroadapt.guide_api import chapter_snapshot, select_cache
from neuroadapt.guide_schema import Schema, StudyGuide
from neuroadapt.guide_visuals import supported_graphic
from neuroadapt.pdf import open_pdf, page_image, png_bytes
from neuroadapt.practice import PracticeAnswer, PracticeResponse, chapter_test, generate_practice, review_questions
from neuroadapt.publishing_tables import drafts, links, publications, reports
from neuroadapt.storage import get_object, source_bytes
from neuroadapt.teacher import Teacher, owned_chapter, token_hash

router = APIRouter()
EDITOR = "/chapters/{chapter_id}/editor"
STUDENT = "/student/{token}"
ShareToken = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{43}$")]
Heading = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50000)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Version(Schema):
    version: UUID


class ItemEdit(Version):
    heading: Heading
    body: Body


class GuideItemEdit(ItemEdit):
    visual_id: UUID | None = None
    show_graphic: bool | None = None
    practice: PracticeAnswer | None = None


class Question(ItemEdit):
    block_id: UUID


class Problem(Schema):
    item_id: str | None = Field(default=None, max_length=80)
    message: Message

    @field_validator("message")
    @classmethod
    def valid_message(cls, value):
        if "\x00" in value:
            raise ValueError("Remove null characters from the report.")
        return value


def make_item(item_id, kind, heading, body, block_ids, *, visual=None, parent=None):
    return dict(
        id=item_id, kind=kind, heading=heading, body=body, block_ids=list(dict.fromkeys(map(str, block_ids))),
        visual=visual, parent=parent, version=str(uuid4()), approved_version=None,
    )


def initial_state(guide):
    facts = {fact.id: fact for fact in guide.facts}
    source_order = {source.block_id: index for index, source in enumerate(guide.sources)}
    crops = {source.block_id for source in guide.sources if source.has_crop}

    def cited(point):
        return [block_id for fact_id in point.fact_ids for block_id in facts[fact_id].block_ids]

    items = [
        make_item(f"preview_{i}", "overview", "Big idea", point.text, cited(point))
        for i, point in enumerate(guide.preview, 1)
    ]
    for i, entry in enumerate(guide.glossary, 1):
        body = entry.text
        block_ids = list(entry.block_ids)
        if entry.example:
            body += f"\n\nIn context: {entry.example.text}"
            block_ids.extend(cited(entry.example))
        items.append(make_item(f"glossary_{i}", "term", entry.term, body, block_ids))
    for i, chunk in enumerate(guide.chunks, 1):
        item_id = f"chunk_{i}"
        body = [point.text for point in chunk.points]
        visuals = []
        for j, fact in enumerate(chunk.exact_items, 1):
            first = fact.block_ids[0]
            exact = "\n\n".join(part for part in (fact.text, fact.teacher_text) if part)
            if first in crops and fact.kind != "quotation":
                visuals.append(make_item(
                    f"{item_id}_source_{j}", "visual", f"{fact.kind.title()} from source",
                    exact, fact.block_ids, visual=str(first), parent=item_id,
                ))
            elif exact:
                body.append(exact)
        items.append(make_item(item_id, "chunk", chunk.heading, "\n\n".join(body), chunk.block_ids))
        items.extend(visuals)
        for j, visual in enumerate(chunk.visuals, 1):
            evidence = {key: facts[key].block_ids for key in visual.fact_ids
                        if key in facts and set(facts[key].block_ids) <= source_order.keys()}
            graphic = visual.graphic
            supported = set(visual.fact_ids) == evidence.keys() and supported_graphic(
                graphic, {key: facts[key] for key in evidence}, source_order,
            )
            item = make_item(
                f"{item_id}_graphic_{j}", "visual", visual.title, visual.description,
                [block for ids in evidence.values() for block in ids] or chunk.block_ids, parent=item_id,
            )
            item["evidence"] = {key: list(map(str, ids)) for key, ids in evidence.items()}
            item["graphic"] = graphic.model_dump(mode="json") if supported and graphic else None
            item["show_graphic"] = bool(item["graphic"])
            items.append(item)
    return dict(version=str(uuid4()), items=items, publication_id=None)


def load_editor(db, chapter_id, teacher):
    owned_chapter(db, chapter_id, teacher["id"], lock=True)
    chapter, rows = chapter_snapshot(chapter_id, db)
    revision = input_revision(chapter, rows)
    draft = db.execute(select(drafts).where(drafts.c.document_id == chapter_id)).mappings().one_or_none()
    if draft is None or draft["revision"] != revision:
        guide = db.execute(select_cache(chapter_id, "guide", revision)).scalar_one_or_none()
        if guide is None:
            raise HTTPException(409, "Generate a study guide for the current chapter first.")
        state = initial_state(StudyGuide.model_validate(guide))
        if draft is None:
            db.execute(insert(drafts).values(document_id=chapter_id, revision=revision, state=state))
        else:
            db.execute(update(drafts).where(drafts.c.document_id == chapter_id).values(revision=revision, state=state))
    else:
        state = draft["state"]
    return chapter, state


def save_editor(db, chapter_id, state):
    state["version"] = str(uuid4())
    db.execute(update(drafts).where(drafts.c.document_id == chapter_id).values(state=state))


def get_item(state, item_id):
    item = next((item for item in state["items"] if item["id"] == item_id), None)
    if item is None:
        raise HTTPException(404, "Guide item not found.")
    return item


def check_version(expected, actual):
    if str(expected) != actual:
        raise HTTPException(409, "The draft changed. Reload it and review the current version.")


@router.get(EDITOR)
def editor(chapter_id: UUID, teacher: Teacher):
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        return state


@router.post(EDITOR + "/practice")
def add_practice(chapter_id: UUID, change: Version, teacher: Teacher):
    with engine().begin() as db:
        chapter, state = load_editor(db, chapter_id, teacher)
        check_version(change.version, state["version"])
        if any(item["kind"] == "practice" for item in state["items"]):
            return state
        _, rows = chapter_snapshot(chapter_id, db)
        revision = input_revision(chapter, rows)
        guide = StudyGuide.model_validate(db.execute(select_cache(chapter_id, "guide", revision)).scalar_one())
    try:
        source, _ = source_bytes(chapter["object_key"], chapter["source_etag"])
        questions = generate_practice(guide, rows, source)
    except InvalidGuide as exc:
        raise HTTPException(422, str(exc)) from exc
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        check_version(change.version, state["version"])
        for question in questions:
            id_, parent, prompt = (question.pop(key) for key in ("id", "chunk", "prompt"))
            item = make_item(id_, "practice", prompt, "", [question["evidence"]["block_id"]], parent=parent)
            item["practice"] = question
            state["items"].append(item)
        state["publication_id"] = None
        save_editor(db, chapter_id, state)
        return state


@router.post(EDITOR + "/practice/review")
def review_practice(chapter_id: UUID, change: Version, teacher: Teacher):
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        check_version(change.version, state["version"])
        questions = [dict(item["practice"], id=item["id"], prompt=item["heading"])
                     for item in state["items"] if item["kind"] == "practice"]
    if not questions:
        raise HTTPException(409, "Generate practice questions before running model review.")
    try:
        review_questions(questions, require_model=True)
    except InvalidGuide as exc:
        raise HTTPException(422, str(exc)) from exc
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        check_version(change.version, state["version"])
        items = {item["id"]: item for item in state["items"]}
        changed = False
        for question in questions:
            item = items[question["id"]]
            review = {key: question[key] for key in ("review", "flags")}
            if any(item["practice"][key] != value for key, value in review.items()):
                item["practice"].update(review)
                item.update(version=str(uuid4()), approved_version=None)
                changed = True
        if changed:
            state["publication_id"] = None
            save_editor(db, chapter_id, state)
        return state


@router.patch(EDITOR + "/items/{item_id}")
def edit_item(chapter_id: UUID, item_id: str, change: GuideItemEdit, teacher: Teacher):
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        item = get_item(state, item_id)
        check_version(change.version, item["version"])
        practice = item.get("practice")
        if (practice is None) != (change.practice is None):
            raise HTTPException(422, "Practice items require an answer and explanation.")
        if practice is not None:
            if bool(practice["options"]) != bool(change.practice.options):
                raise HTTPException(422, "Keep the original question type.")
            updated = change.practice.model_dump()
            if change.heading != item["heading"] or any(practice[key] != value for key, value in updated.items()):
                practice.update(updated, review={"method": "edited", "answer": ""})
                practice["flags"] = ["The question was edited after the independent check. Review against the source."]
                item.update(heading=change.heading, version=str(uuid4()), approved_version=None)
                state["publication_id"] = None
                save_editor(db, chapter_id, state)
            return state
        visual = item["visual"]
        block_ids = item["block_ids"]
        generated = "evidence" in item
        show_graphic = item.get("show_graphic", False)
        if generated and not change.body:
            raise HTTPException(422, "Enter a text description for this visual.")
        if change.show_graphic is not None:
            if not item.get("graphic"):
                raise HTTPException(422, "This item has no renderable graphic.")
            show_graphic = change.show_graphic
        if change.visual_id is not None and str(change.visual_id) != visual:
            if item["kind"] != "visual" or generated:
                raise HTTPException(422, "Only source-image items can use a replacement image.")
            replacement = db.execute(select(blocks.c.id).where(
                blocks.c.document_id == chapter_id, blocks.c.id == change.visual_id, blocks.c.crop_key.is_not(None),
            )).scalar_one_or_none()
            if replacement is None:
                raise HTTPException(404, "Image crop not found in this chapter.")
            visual = str(replacement)
            block_ids = [visual]
        if (item["heading"], item["body"], item["visual"], item.get("show_graphic", False)) != (
            change.heading, change.body, visual, show_graphic,
        ):
            item.update(
                heading=change.heading, body=change.body, visual=visual, block_ids=block_ids,
                version=str(uuid4()), approved_version=None,
            )
            if generated:
                item["show_graphic"] = show_graphic
            state["publication_id"] = None
            save_editor(db, chapter_id, state)
        return state


@router.post(EDITOR + "/items/{item_id}/approval")
def approve_item(chapter_id: UUID, item_id: str, change: Version, teacher: Teacher):
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        item = get_item(state, item_id)
        check_version(change.version, item["version"])
        if item["approved_version"] != item["version"]:
            item["approved_version"] = item["version"]
            save_editor(db, chapter_id, state)
        return state


@router.post(EDITOR + "/questions", status_code=201)
def add_question(chapter_id: UUID, question: Question, teacher: Teacher):
    with engine().begin() as db:
        _, state = load_editor(db, chapter_id, teacher)
        check_version(question.version, state["version"])
        source = db.execute(select(blocks.c.id).where(
            blocks.c.document_id == chapter_id, blocks.c.id == question.block_id,
        )).scalar_one_or_none()
        if source is None:
            raise HTTPException(404, "Source block not found.")
        item_id = f"question_{uuid4().hex}"
        state["items"].append(make_item(item_id, "question", question.heading, question.body, [source]))
        state["publication_id"] = None
        save_editor(db, chapter_id, state)
        return state


def ensure_approved(state):
    items = state["items"]
    if not items or any(item["approved_version"] != item["version"] for item in items):
        raise HTTPException(409, "Approve every guide item before publishing.")


def publication_content(db, chapter, state):
    ids = {UUID(block_id) for item in state["items"] for block_id in item["block_ids"]}
    source_rows = list(db.execute(select(blocks).where(
        blocks.c.document_id == chapter["id"], blocks.c.id.in_(ids),
    ).order_by(blocks.c.reading_order)).mappings())
    if len(source_rows) != len(ids) or any(not row["regions"] for row in source_rows):
        raise HTTPException(409, "A cited source is unavailable. Reload the current draft.")
    sources, assets = {}, {}
    for row in source_rows:
        block_id = str(row["id"])
        sources[block_id] = dict(
            page_number=row["page_number"], label=row["source_label"], has_crop=bool(row["crop_key"]),
            passages=[region["page"] for region in row["regions"]],
        )
        assets[block_id] = dict(regions=row["regions"], crop_key=row["crop_key"])
    items = []
    for item in state["items"]:
        entry = {key: item[key] for key in ("id", "kind", "heading", "body", "block_ids", "visual", "parent")}
        if "evidence" in item:
            entry["evidence"] = item["evidence"]
            entry["graphic"] = item["graphic"] if item["show_graphic"] else None
        if "practice" in item:
            entry["practice"] = {key: item["practice"][key] for key in ("options", "answer", "explanation", "evidence")}
        items.append(entry)
    snapshot = dict(title=chapter["title"], subject=chapter["subject"], sources=sources, items=items)
    practice = [item for item in items if item["kind"] == "practice"]
    if practice:
        snapshot["chapter_test"] = chapter_test(practice)
    manifest = dict(object_key=chapter["object_key"], source_etag=chapter["source_etag"], assets=assets)
    return snapshot, manifest


def issue_link(db, publication_id):
    token = token_urlsafe(32)
    link_id = uuid4()
    db.execute(insert(links).values(id=link_id, publication_id=publication_id, token_hash=token_hash(token)))
    return {"id": link_id, "token": token}


@router.post(EDITOR + "/publish", status_code=201)
def publish(chapter_id: UUID, change: Version, teacher: Teacher):
    with engine().begin() as db:
        chapter, state = load_editor(db, chapter_id, teacher)
        check_version(change.version, state["version"])
        if state["publication_id"]:
            raise HTTPException(409, "This draft is already published. You can create another link for its version.")
        ensure_approved(state)
        snapshot, manifest = publication_content(db, chapter, state)
        version = db.execute(select(func.coalesce(func.max(publications.c.version), 0)).where(
            publications.c.document_id == chapter_id
        )).scalar_one() + 1
        publication_id = uuid4()
        db.execute(insert(publications).values(
            id=publication_id, document_id=chapter_id, version=version, snapshot=snapshot, manifest=manifest,
        ))
        state["publication_id"] = str(publication_id)
        save_editor(db, chapter_id, state)
        return {"version": version, "link": issue_link(db, publication_id), "draft": state}


@router.get(EDITOR + "/publications")
def publishing_activity(chapter_id: UUID, teacher: Teacher):
    with engine().connect() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        versions = select(publications.c.id, publications.c.version, publications.c.created_at).where(
            publications.c.document_id == chapter_id,
        ).order_by(publications.c.version.desc())
        activity = []
        for version in db.execute(versions).mappings():
            activity.append(dict(version, links=[dict(row) for row in db.execute(select(
                links.c.id, links.c.created_at, links.c.revoked_at,
            ).where(links.c.publication_id == version["id"]).order_by(links.c.created_at.desc())).mappings()]))
        inbox = db.execute(select(
            reports.c.id, reports.c.item_id, reports.c.message, reports.c.created_at, reports.c.resolved_at,
            publications.c.version, publications.c.snapshot,
        ).join(publications, publications.c.id == reports.c.publication_id).where(
            publications.c.document_id == chapter_id,
        ).order_by(reports.c.resolved_at.is_not(None), reports.c.created_at.desc())).mappings()
        return {"versions": activity, "reports": [
            {**{key: value for key, value in row.items() if key != "snapshot"},
             "item_heading": get_item(row["snapshot"], row["item_id"])["heading"] if row["item_id"] else None}
            for row in inbox
        ]}


@router.post(EDITOR + "/publications/{publication_id}/links", status_code=201)
def new_link(chapter_id: UUID, publication_id: UUID, teacher: Teacher):
    with engine().begin() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        if db.execute(select(publications.c.id).where(
            publications.c.document_id == chapter_id, publications.c.id == publication_id,
        )).scalar_one_or_none() is None:
            raise HTTPException(404, "Published version not found.")
        return issue_link(db, publication_id)


@router.delete(EDITOR + "/links/{link_id}", status_code=204)
def revoke_link(chapter_id: UUID, link_id: UUID, teacher: Teacher):
    with engine().begin() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        changed = db.execute(update(links).where(
            links.c.id == link_id, links.c.publication_id.in_(
                select(publications.c.id).where(publications.c.document_id == chapter_id)
            ),
        ).values(revoked_at=func.coalesce(links.c.revoked_at, func.now()))).rowcount
        if not changed:
            raise HTTPException(404, "Student link not found.")
    return Response(status_code=204)


@router.post(EDITOR + "/reports/{report_id}/resolve", status_code=204)
def resolve_report(chapter_id: UUID, report_id: UUID, teacher: Teacher):
    with engine().begin() as db:
        owned_chapter(db, chapter_id, teacher["id"])
        changed = db.execute(update(reports).where(
            reports.c.id == report_id, reports.c.publication_id.in_(
                select(publications.c.id).where(publications.c.document_id == chapter_id)
            ),
        ).values(resolved_at=func.coalesce(reports.c.resolved_at, func.now()))).rowcount
        if not changed:
            raise HTTPException(404, "Report not found.")
    return Response(status_code=204)


def accessible_version(db, token, *, lock=False):
    statement = select(publications).join(links, publications.c.id == links.c.publication_id).where(
        links.c.token_hash == token_hash(token), links.c.revoked_at.is_(None),
    )
    if lock:
        statement = statement.with_for_update(of=links)
    result = db.execute(statement).mappings().one_or_none()
    if result is None:
        raise HTTPException(404, "This student link is unavailable.")
    return result


@router.get(STUDENT)
def student_guide(token: ShareToken):
    with engine().connect() as db:
        published = accessible_version(db, token)
        snapshot = dict(published["snapshot"], version=published["version"])
        if "chapter_test" in snapshot:
            snapshot["practice_progress_id"] = str(published["id"])
        snapshot["items"] = [
            dict(item, practice={"options": item["practice"]["options"]}) if "practice" in item else item
            for item in snapshot["items"]
        ]
        return snapshot


@router.post(STUDENT + "/practice/{item_id}/feedback")
def practice_feedback(token: ShareToken, item_id: str, submission: PracticeResponse):
    with engine().connect() as db:
        item = get_item(accessible_version(db, token)["snapshot"], item_id)
    if item["kind"] != "practice":
        raise HTTPException(404, "Practice question not found.")
    practice = item["practice"]
    options = practice["options"]
    if options and submission.response not in options:
        raise HTTPException(422, "Choose one of the available options.")
    return dict(answer=practice["answer"], explanation=practice["explanation"],
                evidence=practice["evidence"], correct=submission.response == practice["answer"] if options else None)


def approved_asset(token, block_id):
    with engine().connect() as db:
        manifest = accessible_version(db, token)["manifest"]
    asset = manifest["assets"].get(str(block_id))
    if asset is None:
        raise HTTPException(404, "Published source not found.")
    return manifest, asset


@router.get(STUDENT + "/sources/{block_id}/passages/{index}")
def published_passage(token: ShareToken, block_id: UUID, index: int):
    manifest, asset = approved_asset(token, block_id)
    if not 0 <= index < len(asset["regions"]):
        raise HTTPException(404, "Published passage not found.")
    region = asset["regions"][index]
    source, _ = source_bytes(manifest["object_key"], manifest["source_etag"])
    with open_pdf(source) as pdf:
        image = page_image(pdf, region["page"])
    bounds = (
        int(region["left"] * image.width), int(region["top"] * image.height),
        round(region["right"] * image.width), round(region["bottom"] * image.height),
    )
    return Response(png_bytes(image.crop(bounds)), media_type="image/png")


@router.get(STUDENT + "/sources/{block_id}/crop")
def published_crop(token: ShareToken, block_id: UUID):
    _, asset = approved_asset(token, block_id)
    if not asset["crop_key"]:
        raise HTTPException(404, "Published crop not found.")
    with get_object(asset["crop_key"])["Body"] as body:
        return Response(body.read(), media_type="image/png")


@router.post(STUDENT + "/reports", status_code=201)
def report_problem(token: ShareToken, problem: Problem):
    with engine().begin() as db:
        version = accessible_version(db, token, lock=True)
        if problem.item_id is not None:
            get_item(version["snapshot"], problem.item_id)
        db.execute(insert(reports).values(
            id=uuid4(), publication_id=version["id"], item_id=problem.item_id, message=problem.message,
        ))
    return {"received": True}
