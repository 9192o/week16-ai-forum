import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

DB_DIR = Path(__file__).resolve().parents[2] / "db"
DATABASE_PATH = DB_DIR / "forum.sqlite3"
SCHEMA_PATH = DB_DIR / "schema.sql"


class Comment(BaseModel):
    id: int
    post_id: int
    author: str
    content: str
    created_at: datetime


class PostSummary(BaseModel):
    id: int
    title: str
    author: str
    tags: list[str]
    created_at: datetime


class PostDetail(PostSummary):
    content: str
    comments: list[Comment]


@contextmanager
def connect_db() -> Generator[sqlite3.Connection, None, None]:
    with closing(sqlite3.connect(DATABASE_PATH)) as conn:
        # SQLite enables foreign-key enforcement per connection.
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn


def init_db() -> None:
    sql_script = SCHEMA_PATH.read_text(encoding="utf-8")
    with connect_db() as conn:
        conn.executescript(sql_script)


if __name__ == "__main__":
    init_db()
