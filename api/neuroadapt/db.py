from os import environ

from functools import cache

from sqlalchemy import URL, create_engine
from sqlalchemy.pool import NullPool


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=environ["POSTGRES_USER"],
        password=environ["POSTGRES_PASSWORD"],
        host=environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(environ.get("POSTGRES_PORT", "5432")),
        database=environ["POSTGRES_DB"],
    )


@cache
def engine():
    return create_engine(database_url(), poolclass=NullPool)
