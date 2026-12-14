"""SQLite 연결과 스키마 초기화.

왜 SQLite: 설치가 필요 없고 DB가 파일 하나라서 과제 범위(게시글 수십 개)에 충분하다.
임베딩도 같은 파일에 넣어 두면 벡터 DB를 따로 띄울 필요가 없다.
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Flask, g

import config

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def connect(path: Path | str = config.DATABASE_PATH) -> sqlite3.Connection:
    """Flask 밖(seed 스크립트, 테스트)에서도 같은 설정으로 연결하려고 함수로 분리했다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    # 행을 dict처럼 row["title"]로 읽을 수 있게 한다 → JSON 응답 만들기가 쉽다.
    conn.row_factory = sqlite3.Row
    # SQLite는 외래 키 검사가 기본으로 꺼져 있다. 연결마다 켜야 글을 지울 때 댓글·chunk도 같이 지워진다.
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


def get_db() -> sqlite3.Connection:
    """요청 하나 동안 연결 하나를 재사용한다(flask.g에 보관). 요청이 끝나면 close_db가 닫는다."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app: Flask) -> None:
    app.teardown_appcontext(close_db)

    # 서버를 켤 때 테이블을 만든다. IF NOT EXISTS라서 이미 있으면 아무 일도 안 한다.
    # → 처음 받은 사람도 `flask run` 한 번이면 바로 쓸 수 있다.
    # (sqlite3의 `with conn:`은 커밋만 하고 연결을 닫지 않아서 closing으로 감싼다)
    with closing(connect()) as conn:
        init_schema(conn)

    @app.cli.command("init-db")
    def init_db_command():
        """`flask init-db`: 테이블을 (다시) 만든다. 데이터는 지우지 않는다."""
        with closing(connect()) as conn:
            init_schema(conn)
            print("테이블:", ", ".join(table_names(conn)))
