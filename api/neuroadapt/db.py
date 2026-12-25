from os import environ

from sqlalchemy import URL


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=environ["POSTGRES_USER"],
        password=environ["POSTGRES_PASSWORD"],
        host=environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(environ.get("POSTGRES_PORT", "5432")),
        database=environ["POSTGRES_DB"],
    )
