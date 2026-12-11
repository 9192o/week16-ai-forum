"""PostgreSQL 연결 도우미.

요청마다 연결을 하나 열고 닫는다. 게시글이 수십 개인 과제 규모라 연결 풀(pool)은 쓰지 않는다.
결과 행은 dict 로 받는다 (row["title"] 처럼 칸 이름으로 꺼내려고).
"""
import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://forum:forum@localhost:5432/forum")


def get_conn() -> psycopg.Connection:
    """새 DB 연결. `with get_conn() as conn:` 으로 쓰면 블록이 끝날 때 commit 하고 닫는다."""
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)
