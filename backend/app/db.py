import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from os import getenv
from pathlib import Path

DB_DIR = Path(__file__).resolve().parents[2] / "db"
DATABASE_PATH = Path(getenv("FORUM_DATABASE_PATH", str(DB_DIR / "forum.sqlite3")))
SCHEMA_PATH = DB_DIR / "schema.sql"


@contextmanager
def connect_db(
    *,
    begin_immediate: bool = False,
) -> Generator[sqlite3.Connection, None, None]:
    with closing(sqlite3.connect(DATABASE_PATH)) as conn:
        # SQLite enables foreign-key enforcement per connection.
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            if begin_immediate:
                conn.execute("BEGIN IMMEDIATE")
            yield conn


def init_db() -> None:
    sql_script = SCHEMA_PATH.read_text(encoding="utf-8")
    with connect_db() as conn:
        conn.executescript(sql_script)


if __name__ == "__main__":
    init_db()
