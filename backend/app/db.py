import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path

DATABASE_PATH = Path(__file__).resolve().parents[1] / "forum.sqlite3"


@contextmanager
def connect_db() -> Generator[sqlite3.Connection, None, None]:
    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        # SQLite enables foreign-key enforcement per connection.
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
