"""Teacher sessions and explicit ownership provisioning."""

import argparse
from datetime import datetime, timedelta, timezone
from getpass import getpass
from hashlib import sha256, scrypt
from hmac import compare_digest
from secrets import token_bytes, token_urlsafe
from threading import BoundedSemaphore
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field
from sqlalchemy import DateTime, String, Uuid, column, delete, func, insert, select, table, update

from neuroadapt.chapters import documents
from neuroadapt.db import engine
from neuroadapt.guide_schema import Schema

teachers = table("teachers", column("id", Uuid()), column("username", String()), column("password_hash", String()))
sessions = table(
    "teacher_sessions", column("token_hash", String()), column("teacher_id", Uuid()),
    column("expires_at", DateTime(timezone=True)),
)
router = APIRouter(prefix="/teacher")
bearer = HTTPBearer(auto_error=False)
SESSION_AGE = timedelta(hours=12)
password_slots = BoundedSemaphore(2)


def token_hash(token):
    return sha256(token.encode()).hexdigest()


def password_key(password, salt):
    return scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=192 * 1024**2).hex()


def encode_password(password):
    salt = token_bytes(16)
    return f"{salt.hex()}:{password_key(password, salt)}"


def teacher_id_for(db, username):
    return db.execute(select(teachers.c.id).where(teachers.c.username == username.strip().lower())).scalar_one_or_none()


def require_teacher(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials:
        with engine().connect() as db:
            teacher = db.execute(select(teachers.c.id, teachers.c.username).join(
                sessions, teachers.c.id == sessions.c.teacher_id
            ).where(
                sessions.c.token_hash == token_hash(credentials.credentials),
                sessions.c.expires_at > func.now(),
            )).mappings().one_or_none()
        if teacher:
            return dict(teacher)
    raise HTTPException(401, "Sign in as a teacher.", headers={"WWW-Authenticate": "Bearer"})


Teacher = Annotated[dict, Depends(require_teacher)]


def owned_chapter(db, chapter_id, teacher_id, *, lock=False):
    statement = select(documents).where(documents.c.id == chapter_id, documents.c.teacher_id == teacher_id)
    if lock:
        statement = statement.with_for_update()
    chapter = db.execute(statement).mappings().one_or_none()
    if chapter is None:
        raise HTTPException(404, "Chapter not found.")
    return chapter


class Credentials(Schema):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)


@router.post("/session", status_code=201)
def sign_in(credentials: Credentials):
    username = credentials.username.strip().lower()
    if "\x00" in username:
        raise HTTPException(401, "The username or password is incorrect.")
    with engine().connect() as db:
        teacher = db.execute(select(teachers).where(teachers.c.username == username)).mappings().one_or_none()
    salt, expected = teacher["password_hash"].split(":") if teacher else ("00" * 16, "00" * 64)
    if not password_slots.acquire(blocking=False):
        raise HTTPException(429, "Sign-in is busy. Try again in a moment.", headers={"Retry-After": "2"})
    try:
        valid = compare_digest(password_key(credentials.password, bytes.fromhex(salt)), expected)
    finally:
        password_slots.release()
    if not valid or teacher is None:
        raise HTTPException(401, "The username or password is incorrect.")
    token = token_urlsafe(32)
    with engine().begin() as db:
        db.execute(delete(sessions).where(sessions.c.teacher_id == teacher["id"], sessions.c.expires_at <= func.now()))
        db.execute(insert(sessions).values(
            token_hash=token_hash(token), teacher_id=teacher["id"], expires_at=datetime.now(timezone.utc) + SESSION_AGE,
        ))
    return {"username": username, "token": token, "max_age": int(SESSION_AGE.total_seconds())}


@router.get("/session")
def session(teacher: Teacher):
    return {"username": teacher["username"]}


@router.delete("/session", status_code=204)
def sign_out(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if credentials:
        with engine().begin() as db:
            db.execute(delete(sessions).where(sessions.c.token_hash == token_hash(credentials.credentials)))
    return Response(status_code=204)


def main():
    parser = argparse.ArgumentParser(description="Provision a teacher or assign existing unowned chapters.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("username")
    commands.add_parser("unowned", help="List chapters awaiting an owner.")
    assign = commands.add_parser("assign")
    assign.add_argument("username")
    assign.add_argument("chapter_ids", type=UUID, nargs="+")
    args = parser.parse_args()
    if args.command == "unowned":
        with engine().connect() as db:
            for chapter_id, title in db.execute(select(documents.c.id, documents.c.title).where(
                documents.c.teacher_id.is_(None),
            ).order_by(documents.c.title)):
                print(f"{chapter_id}  {title}")
        return
    username = args.username.strip().lower()
    if not 1 <= len(username) <= 120 or "\x00" in username:
        parser.error("Enter a username of 1 to 120 characters.")
    if args.command == "create":
        password = getpass("Teacher password: ")
        if not 12 <= len(password) <= 256 or password != getpass("Repeat password: "):
            parser.error("Passwords must match and contain 12 to 256 characters.")
        encoded = encode_password(password)
        with engine().begin() as db:
            if teacher_id_for(db, username):
                parser.error("That teacher already exists.")
            db.execute(insert(teachers).values(id=uuid4(), username=username, password_hash=encoded))
        return
    with engine().begin() as db:
        teacher_id = teacher_id_for(db, username)
        if not teacher_id:
            parser.error("Teacher not found.")
        ids = set(args.chapter_ids)
        result = db.execute(update(documents).where(
            documents.c.id.in_(ids), documents.c.teacher_id.is_(None)
        ).values(teacher_id=teacher_id))
        if result.rowcount != len(ids):
            parser.error("Every chapter must exist and be unowned.")


if __name__ == "__main__":
    main()
