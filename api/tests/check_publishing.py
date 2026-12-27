"""Exercise the publishing API using the saved Step 3 chapter exports.

Run from api with python tests/check_publishing.py ../private/generation-check.
The checkpoint starts an isolated HTTP server and uses no application database or bucket.
"""

import argparse
from contextlib import ExitStack
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, insert
import uvicorn

from neuroadapt.chapters import blocks, documents
from neuroadapt.guide import input_revision
from neuroadapt.guide_api import cache_table, chapter_snapshot
from neuroadapt.main import app
from neuroadapt.pdf import open_pdf, page_image, png_bytes
from neuroadapt.practice import source_review
from neuroadapt.teacher import encode_password, teachers

SUBJECTS = ("biology", "history", "maths")
PASSWORD = "Checkpoint fixture password"
MIGRATIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def create_schema(db):
    operations = Operations(MigrationContext.configure(db))
    for path in sorted(MIGRATIONS.glob("000[1-4]_*.py")):
        spec = spec_from_file_location(path.stem, path)
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)
        with (
            patch.object(migration, "op", operations),
            patch.object(operations, "create_check_constraint"),
            patch.object(operations, "create_foreign_key"),
        ):
            migration.upgrade()


def seed(db, root, *, visuals=False):
    sources, crops, chapters = {}, {}, {}
    teacher_id = uuid4()
    teacher_other = uuid4()
    credential = encode_password(PASSWORD)
    db.execute(insert(teachers), [
        {"id": teacher_id, "username": "checkpoint-owner", "password_hash": credential},
        {"id": teacher_other, "username": "checkpoint-other", "password_hash": credential},
    ])
    for subject in SUBJECTS:
        chapter = json.loads((root / f"{subject}.json").read_bytes())
        content = json.loads((root / f"{subject}.guide.json").read_bytes())
        content.pop("review", None)
        chapter_id = UUID(chapter["id"])
        chapters[subject] = chapter
        sources[subject] = (root / f"{subject}.pdf").read_bytes()
        db.execute(insert(documents).values(
            id=chapter_id, teacher_id=teacher_id, title=chapter["title"], object_key=subject, subject=subject,
            status="ready", attempt=1, page_count=chapter["page_count"], source_etag="checkpoint",
        ))
        extracted = []
        for block in chapter["blocks"]:
            key = f"{subject}/{block['id']}" if block["has_crop"] else None
            if key:
                crops[key] = (subject, block["regions"][0])
            row = {field: value for field, value in block.items() if field != "has_crop"}
            extracted.append(dict(row, id=UUID(block["id"]), document_id=chapter_id, crop_key=key))
        db.execute(insert(blocks), extracted)
        if not visuals:
            metadata, rows = chapter_snapshot(chapter_id, db)
            content["revision"] = input_revision(metadata, rows)
            db.execute(insert(cache_table).values(
                document_id=chapter_id, stage="guide", input_hash=content["revision"], result=content,
            ))
    return sources, crops, chapters


def http(origin, path, status=200, *, method="GET", body=None, token=None, png=False):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = Request(origin + path, method=method, headers=headers, data=payload)
    try:
        response = urlopen(request, timeout=30)
    except HTTPError as error:
        response = error
    with response:
        data = response.read()
        assert response.status == status, (method, path, response.status, status, data[:400])
        assert response.headers["Cache-Control"] == "private, no-store"
        if png:
            assert response.headers.get_content_type() == "image/png" and data.startswith(b"\x89PNG")
            return data
        return json.loads(data) if data else None


def review_fixture(request, timeout):
    message = json.loads(request.data)["messages"][-1]
    batch = json.loads(message["content"])
    answers = []
    for item in batch:
        assert set(item) == {"id", "question", "options", "passage"}
        answer = source_review(item)
        if item["id"] == "practice_1_1":
            answer.update(answer="Planted disagreement", ambiguity="Two options could fit.")
        answers.append(answer)
    return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps({"answers": answers})}}]}).encode())


def check_practice_draft(origin, editor, owner, draft, guide):
    with (
        patch.dict("os.environ", {
            "PRACTICE_REVIEW_MODEL": "checkpoint-reviewer",
            "PRACTICE_REVIEW_URL": "http://checkpoint.invalid/completions",
        }),
        patch("neuroadapt.practice.urlopen", review_fixture),
    ):
        updated = http(origin, editor + "/practice", method="POST", body={"version": draft["version"]}, token=owner)
        assert http(origin, editor + "/practice/review", method="POST",
                    body={"version": updated["version"]}, token=owner) == updated
    with patch.dict("os.environ", {"PRACTICE_REVIEW_MODEL": "", "PRACTICE_REVIEW_URL": ""}):
        http(origin, editor + "/practice/review", 422, method="POST",
             body={"version": updated["version"]}, token=owner)
    http(origin, editor + "/practice", 409, method="POST", body={"version": draft["version"]}, token=owner)
    assert http(origin, editor + "/practice", method="POST", body={"version": updated["version"]}, token=owner) == updated
    items = [item for item in updated["items"] if item["kind"] == "practice"]
    assert len(items) == 2 * len(guide["chunks"])
    for number in range(1, len(guide["chunks"]) + 1):
        pair = [item for item in items if item["parent"] == f"chunk_{number}"]
        assert len(pair) == 2 and bool(pair[0]["practice"]["options"]) and not pair[1]["practice"]["options"]
        for item in pair:
            practice = item["practice"]
            assert practice["answer"] and practice["explanation"] and not item["approved_version"]
            assert practice["evidence"]["fact"] and practice["evidence"]["sentence"]
            assert practice["review"]["method"] == "model"
    assert "differs" in items[0]["practice"]["flags"][0]
    assert items[0]["practice"]["flags"][1] == "Possible ambiguity. Two options could fit."
    return updated


def check_practice_feedback(origin, student, snapshot, chapter, draft):
    questions = {item["id"]: item for item in draft["items"] if item["kind"] == "practice"}
    test = snapshot["chapter_test"]
    assert 2 <= len(test) <= 10 and len(test) == len(set(test))
    assert {bool(questions[id_]["practice"]["options"]) for id_ in test} == {True, False}
    for id_ in test:
        teacher_item = questions[id_]["practice"]
        item = next(item["practice"] for item in snapshot["items"] if item["id"] == id_)
        assert item == {"options": teacher_item["options"]}
        endpoint = student + f"/practice/{id_}/feedback"
        answer = teacher_item["answer"]
        response = http(origin, endpoint, method="POST", body={"response": answer})
        evidence = response["evidence"]
        assert response["answer"] == answer and response["explanation"] == teacher_item["explanation"]
        assert evidence == teacher_item["evidence"]
        source = next(block for block in chapter["blocks"] if block["id"] == evidence["block_id"])
        assert source["regions"][evidence["passage"]]["page"] == evidence["page"]
        assert snapshot["sources"][evidence["block_id"]]["passages"][evidence["passage"]] == evidence["page"]
        http(origin, student + f"/sources/{evidence['block_id']}/passages/{evidence['passage']}", png=True)
        if item["options"]:
            assert response["correct"] is True
            wrong = next(option for option in item["options"] if option != answer)
            assert http(origin, endpoint, method="POST", body={"response": wrong})["correct"] is False
            http(origin, endpoint, 422, method="POST", body={"response": "Not an option"})
        else:
            assert response["correct"] is None


def checkpoint(origin, chapters, *, visuals=False, practice=False):
    def login(username):
        return http(origin, "/teacher/session", 201, method="POST", body={
            "username": username, "password": PASSWORD,
        })["token"]

    owner = login("checkpoint-owner")
    other = login("checkpoint-other")
    http(origin, "/teacher/session", 401, method="POST", body={"username": "checkpoint-owner", "password": "incorrect"})
    assert http(origin, "/chapters", token=other) == []
    assert len(http(origin, "/chapters", token=owner)) == len(SUBJECTS)
    for subject, chapter in chapters.items():
        path = f"/chapters/{chapter['id']}"
        editor = path + "/editor"
        source_id = chapter["blocks"][0]["id"]
        crop_id = next(block["id"] for block in chapter["blocks"] if block["has_crop"])
        for tail in ("", "/guide", "/editor", "/editor/publications", "/source", "/pages/1", f"/blocks/{crop_id}/crop"):
            http(origin, path + tail, 401)
            http(origin, path + tail, 404, token=other)
        for tail in ("/retry", "/guide", "/editor/publish", f"/editor/publications/{uuid4()}/links"):
            http(origin, path + tail, 404, method="POST", body={"version": str(uuid4())}, token=other)
        http(origin, path + f"/blocks/{source_id}", 404, method="PATCH", body={"text": "Wrong teacher"}, token=other)

        if visuals:
            if subject == "maths":
                # The transcription was checked against the quadratic formula crop on PDF page 53.
                formula = "e33ac395-3261-50d1-a128-347ae68c7c19"
                http(origin, path + f"/blocks/{formula}", method="PATCH", token=owner, body={
                    "text": r"x = \frac{-b \pm \sqrt{b^{2} - 4ac}}{2a}",
                })
            guide = http(origin, path + "/guide", method="POST", token=owner)
        else:
            guide = http(origin, path + "/guide", token=owner)
        assert http(origin, path + "/guide", method="POST", token=owner) == guide
        draft = http(origin, editor, token=owner)
        http(origin, editor + "/publish", 409, method="POST", body={"version": draft["version"]}, token=owner)
        http(origin, "/student/" + "a" * 43, 404)
        if practice:
            http(origin, editor + "/practice", 404, method="POST", body={"version": draft["version"]}, token=other)
            draft = check_practice_draft(origin, editor, owner, draft, guide)

        draft = http(origin, editor + "/questions", 201, method="POST", token=owner, body={
            "version": draft["version"], "heading": "Checkpoint question?", "body": "Checkpoint answer.",
            "block_id": source_id,
        })
        awaiting = None
        if visuals:
            generated = [item for item in draft["items"] if item.get("graphic")]
            assert {item["graphic"]["kind"] for item in generated} == {
                "biology": {"table"}, "history": {"timeline"}, "maths": {"flowchart", "formula"},
            }[subject]
            for item in generated:
                assert item["kind"] == "visual" and item["body"] and not item["approved_version"]
                assert set(item["block_ids"]) == {block for blocks in item["evidence"].values() for block in blocks}
            awaiting = generated[0]
        for item in draft["items"]:
            if awaiting and awaiting["id"] == item["id"]:
                continue
            draft = http(origin, editor + f"/items/{item['id']}/approval", method="POST", token=owner,
                         body={"version": item["version"]})
        if awaiting:
            assert sum(item["approved_version"] is None for item in draft["items"]) == 1
            http(origin, editor + "/publish", 409, method="POST", token=owner, body={"version": draft["version"]})
            draft = http(origin, editor + f"/items/{awaiting['id']}/approval", method="POST", token=owner,
                         body={"version": awaiting["version"]})
        flag = guide["review"]["flags"][0]
        http(origin, path + f"/guide/flags/{flag['id']}", method="PATCH", token=owner, body={
            "version": guide["review"]["version"], "revision": guide["revision"], "resolved": True,
        })
        checked = http(origin, path + "/guide", token=owner)
        assert next(entry for entry in checked["review"]["flags"] if entry["id"] == flag["id"])["resolved"]
        published = http(origin, editor + "/publish", 201, method="POST", token=owner, body={"version": draft["version"]})
        assert published["version"] == 1
        link_id = published["link"]["id"]
        student = "/student/" + published["link"]["token"]
        snapshot = http(origin, student)
        assert snapshot["version"] == 1 and snapshot["title"] == chapter["title"]
        assert not {"review", "revision", "object_key", "facts", "manifest"} & snapshot.keys()
        assert all("approved_version" not in item for item in snapshot["items"])
        assert set(snapshot["sources"]) == {id_ for item in snapshot["items"] for id_ in item["block_ids"]}
        if practice:
            check_practice_feedback(origin, student, snapshot, chapter, draft)
        if awaiting:
            item = next(entry for entry in snapshot["items"] if entry["id"] == awaiting["id"])
            assert all(item[key] == awaiting[key] for key in ("body", "graphic", "evidence"))
        passage = f"/sources/{source_id}/passages/0"
        first_passage = http(origin, student + passage, png=True)
        uncited = next(block["id"] for block in chapter["blocks"] if block["id"] not in snapshot["sources"])
        http(origin, student + f"/sources/{uncited}/passages/0", 404)
        http(origin, student + f"/sources/{source_id}/passages/99999", 404)
        http(origin, student + "/source", 404)
        for visual in {item["visual"] for item in snapshot["items"] if item["visual"]}:
            http(origin, student + f"/sources/{visual}/crop", png=True)
        http(origin, student + "/reports", 404, method="POST", body={"item_id": "missing", "message": "Test"})
        http(origin, student + "/reports", 201, method="POST", body={
            "item_id": snapshot["items"][-1]["id"], "message": "Please check this question.",
        })
        activity = http(origin, editor + "/publications", token=owner)
        report = activity["reports"][0]
        assert report["item_heading"] == "Checkpoint question?" and report["version"] == 1
        http(origin, editor + f"/reports/{report['id']}/resolve", 404, method="POST", token=other)
        http(origin, editor + f"/reports/{report['id']}/resolve", 204, method="POST", token=owner)
        assert http(origin, editor + "/publications", token=owner)["reports"][0]["resolved_at"]

        draft = published["draft"]
        if awaiting:
            target = editor + f"/items/{awaiting['id']}"
            draft = http(origin, target, method="PATCH", token=owner, body={
                "version": awaiting["version"], "heading": awaiting["heading"], "body": awaiting["body"],
                "show_graphic": False,
            })
            hidden = next(entry for entry in draft["items"] if entry["id"] == awaiting["id"])
            assert not hidden["show_graphic"] and hidden["approved_version"] is None
            http(origin, editor + "/publish", 409, method="POST", token=owner, body={"version": draft["version"]})
            draft = http(origin, target + "/approval", method="POST", token=owner, body={"version": hidden["version"]})
        for kind in ("chunk", "visual", "question"):
            item = next((item for item in draft["items"] if item["kind"] == kind
                         and (kind != "visual" or item["visual"])), None)
            if item is None:
                assert kind == "visual"
                continue
            target = editor + f"/items/{item['id']}"
            http(origin, target, 404, method="PATCH", token=other, body={
                "version": item["version"], "heading": item["heading"], "body": "Wrong teacher",
            })
            change = {"version": item["version"], "heading": item["heading"], "body": f"Unpublished {kind} edit"}
            if kind == "visual":
                change["visual_id"] = next(block["id"] for block in chapter["blocks"]
                                           if block["has_crop"] and block["id"] != item["visual"])
                http(origin, target, 404, method="PATCH", token=owner, body=dict(change, visual_id=str(uuid4())))
            draft = http(origin, target, method="PATCH", token=owner, body=change)
            edited = next(entry for entry in draft["items"] if entry["id"] == item["id"])
            if kind == "visual":
                assert edited["visual"] == change["visual_id"] and edited["block_ids"] == [edited["visual"]]
            assert edited["approved_version"] is None and edited["version"] != item["version"]
            http(origin, target + "/approval", 409, method="POST", token=owner, body={"version": item["version"]})
            http(origin, editor + "/publish", 409, method="POST", token=owner, body={"version": draft["version"]})
            assert http(origin, student) == snapshot
            assert http(origin, student + passage, png=True) == first_passage
            draft = http(origin, target + "/approval", method="POST", token=owner, body={"version": edited["version"]})
        newer = http(origin, editor + "/publish", 201, method="POST", token=owner, body={"version": draft["version"]})
        assert newer["version"] == 2 and http(origin, student) == snapshot
        newer_student = "/student/" + newer["link"]["token"]
        if awaiting:
            hidden = next(item for item in http(origin, newer_student)["items"] if item["id"] == awaiting["id"])
            assert hidden["graphic"] is None and hidden["body"] == awaiting["body"]
        assert any(item["body"] == "Unpublished chunk edit" for item in http(origin, newer_student)["items"])

        http(origin, path + f"/blocks/{source_id}", method="PATCH", token=owner, body={"text": "New source correction."})
        assert http(origin, path + "/guide", token=owner) is None
        http(origin, editor + "/publish", 409, method="POST", token=owner, body={"version": newer["draft"]["version"]})
        assert http(origin, student) == snapshot
        revoke = editor + f"/links/{link_id}"
        http(origin, revoke, 404, method="DELETE", token=other)
        assert http(origin, student) == snapshot
        http(origin, revoke, 204, method="DELETE", token=owner)
        http(origin, student, 404)
        http(origin, student + passage, 404)
        http(origin, student + "/reports", 404, method="POST", body={"message": "Revoked"})
        if practice:
            http(origin, student + f"/practice/{snapshot['chapter_test'][0]}/feedback", 404,
                 method="POST", body={"response": "Revoked"})
        assert http(origin, newer_student)["version"] == 2
        replacement = http(origin, editor + f"/publications/{activity['versions'][0]['id']}/links",
                           201, method="POST", token=owner)
        assert http(origin, "/student/" + replacement["token"]) == snapshot
        print(f"{subject}: authentication, approvals, sources, snapshot isolation, reports, and revocation passed")
        if practice:
            print(f"{subject}: {len(snapshot['chapter_test'])} test questions, blind review flags, and passage feedback passed")

    http(origin, "/teacher/session", 204, method="DELETE", token=owner)
    http(origin, "/chapters", 401, token=owner)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--serve", type=int, help="Serve the fixtures on this port for browser checks.")
    parser.add_argument("--visuals", action="store_true", help="Regenerate all three guides and test visual approval.")
    parser.add_argument("--practice", action="store_true", help="Test practice generation, blind review, and feedback.")
    args = parser.parse_args()
    with TemporaryDirectory() as temp, ExitStack() as stack:
        database = create_engine("sqlite:///" + str(Path(temp) / "checkpoint.db"))
        stack.callback(database.dispose)
        with database.begin() as db:
            create_schema(db)
            sources, crops, chapters = seed(db, args.root, visuals=args.visuals)

        def source_bytes(key, etag):
            assert etag == "checkpoint"
            return sources[key], etag

        def get_object(key):
            subject, region = crops[key]
            with open_pdf(sources[subject]) as pdf:
                image = page_image(pdf, region["page"])
            bounds = (
                int(region["left"] * image.width), int(region["top"] * image.height),
                round(region["right"] * image.width), round(region["bottom"] * image.height),
            )
            return {"Body": BytesIO(png_bytes(image.crop(bounds)))}

        for module in ("main", "guide_api", "teacher", "publishing"):
            stack.enter_context(patch(f"neuroadapt.{module}.engine", return_value=database))
        for module in ("main", "guide_api", "publishing"):
            stack.enter_context(patch(f"neuroadapt.{module}.source_bytes", source_bytes))
        for module in ("main", "publishing"):
            stack.enter_context(patch(f"neuroadapt.{module}.get_object", get_object))

        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", args.serve or 0))
            if args.serve:
                server.run(sockets=[listener])
                return
            thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                deadline = monotonic() + 10
                while not server.started:
                    if not thread.is_alive() or monotonic() >= deadline:
                        raise RuntimeError("Checkpoint server failed to start.")
                    sleep(.05)
                checkpoint(f"http://127.0.0.1:{listener.getsockname()[1]}", chapters,
                           visuals=args.visuals, practice=args.practice)
            finally:
                server.should_exit = True
                thread.join(timeout=10)


if __name__ == "__main__":
    main()
