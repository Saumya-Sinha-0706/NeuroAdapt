"""Run a generated, CC0 text chapter through the isolated Compose stack."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from sqlalchemy import insert

from check_publishing import http
from neuroadapt.db import engine
from neuroadapt.practice import source_review
from neuroadapt.teacher import encode_password, teachers


ORIGIN = "http://127.0.0.1:8000"
WEB = "http://web:3000"
PASSWORD = "CI fixture password only"
TITLE = "How rivers shape a valley"
PROSE = (
    "Erosion removes rock and soil from the land. Rivers carry sediment downstream",
    "when the current flows over the riverbed. Deposition occurs when a river drops",
    "the sediment it carries. Floodplains form when repeated floods spread sediment",
    "across the nearby land. A river delta forms where sediment accumulates at a",
    "river mouth. Gravel settles sooner than fine clay when moving water slows.",
)


def chapter_pdf():
    text = f"BT /F1 22 Tf 54 740 Td ({TITLE}) Tj /F1 12 Tf 0 -36 Td 16 TL "
    text += " T* ".join(f"({line}) Tj" for line in PROSE)
    stream = (text + " ET").encode("ascii")
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    )
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        pdf.extend(f"{offset:010} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)


class MockModels(BaseHTTPRequestHandler):
    calls = set()

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content = json.loads(request["messages"][-1]["content"])
        assert self.headers.get("Authorization") is None
        if request["model"] == "ci-guide":
            result = {
                "heading": content["heading"],
                "points": [{"text": fact["text"], "fact_ids": [fact["id"]]} for fact in content["facts"]],
            }
        else:
            assert request["model"] == "ci-review"
            assert all(set(item) == {"id", "question", "options", "passage"} for item in content)
            result = {"answers": [source_review(item) for item in content]}
        self.calls.add(request["model"])
        data = json.dumps({"choices": [{"message": {"content": json.dumps(result)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def upload(data, owner):
    query = urlencode({"title": TITLE, "subject": "other"})
    request = Request(f"{ORIGIN}/chapters?{query}", data=data, headers={
        "Content-Type": "application/pdf", "Authorization": f"Bearer {owner}",
    })
    with urlopen(request, timeout=30) as response:
        assert response.status == 201
        return "/chapters/" + json.load(response)["id"]


def wait_for_chapter(path, owner, expected, timeout):
    started = monotonic()
    while monotonic() - started < timeout:
        chapter = http(ORIGIN, path, token=owner)
        if chapter["status"] in {"ready", "failed"}:
            assert chapter["status"] == expected, chapter["error"]
            print(f"Chapter reached {expected} after {monotonic() - started:.1f} seconds", flush=True)
            return chapter
        sleep(2)
    raise TimeoutError(f"Chapter did not reach {expected} within {timeout} seconds")


def check_reader(path, status=200):
    try:
        response = urlopen(WEB + path, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status
        assert response.headers["Cache-Control"] == "private, no-store"
        if status == 200:
            assert TITLE.encode() in response.read()


def pipeline():
    username = f"ci-{uuid4()}"
    with engine().begin() as db:
        db.execute(insert(teachers).values(id=uuid4(), username=username, password_hash=encode_password(PASSWORD)))
    owner = http(ORIGIN, "/teacher/session", 201, method="POST", body={
        "username": username, "password": PASSWORD,
    })["token"]

    failed = upload(b"%PDF-1.4\nIncomplete fixture", owner)
    wait_for_chapter(failed, owner, "failed", 90)
    http(ORIGIN, failed + "/retry", 202, method="POST", token=owner)
    wait_for_chapter(failed, owner, "failed", 90)

    chapter = upload(chapter_pdf(), owner)
    parsed = wait_for_chapter(chapter, owner, "ready", 720)
    assert parsed["page_count"] == 1 and parsed["blocks"]
    guide = http(ORIGIN, chapter + "/guide", method="POST", token=owner)
    assert guide["chunks"] and guide["generation_version"].endswith("/ci-guide")
    editor = chapter + "/editor"
    draft = http(ORIGIN, editor, token=owner)
    draft = http(ORIGIN, editor + "/practice", method="POST", token=owner, body={"version": draft["version"]})
    assert any(item["kind"] == "practice" for item in draft["items"])
    assert MockModels.calls == {"ci-guide", "ci-review"}

    for item in draft["items"]:
        draft = http(ORIGIN, editor + f"/items/{item['id']}/approval", method="POST",
                     token=owner, body={"version": item["version"]})
    published = http(ORIGIN, editor + "/publish", 201, method="POST",
                     token=owner, body={"version": draft["version"]})
    link = published["link"]
    student = "/student/" + link["token"]
    snapshot = http(ORIGIN, student)
    check_reader(student)
    assert snapshot["chapter_test"]
    question = next(item for item in draft["items"] if item["id"] == snapshot["chapter_test"][0])
    feedback = http(ORIGIN, student + f"/practice/{question['id']}/feedback", method="POST",
                    body={"response": question["practice"]["answer"]})
    evidence = feedback["evidence"]
    passage = student + f"/sources/{evidence['block_id']}/passages/{evidence['passage']}"
    http(WEB, "/api" + passage, png=True)
    http(ORIGIN, student + "/reports", 201, method="POST", body={"message": "CI fixture report"})
    http(ORIGIN, editor + f"/links/{link['id']}", 204, method="DELETE", token=owner)
    http(ORIGIN, student, 404)
    check_reader(student, 404)
    http(WEB, "/api" + passage, 404)
    print("PDF ingestion, model stubs, publishing, practice, sources, reports, and revocation passed.")


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), MockModels) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            pipeline()
        finally:
            server.shutdown()
            thread.join()
