"""chunk → 벡터. RAG "미리 해 두기"의 두 번째 단계.

임베딩은 글의 뜻을 숫자 여러 개(벡터)로 바꾸는 일이다. 뜻이 비슷한 글은 벡터의 방향도 비슷해진다.
만든 벡터는 chunks.embedding에 JSON으로 저장해 두고, 질문이 올 때는 질문 하나만 새로 임베딩한다.
→ 질문할 때마다 글 전체를 다시 임베딩하지 않아서 빠르고 싸다.

    python -m rag.embedder         아직 벡터가 없는 조각만 채운다
    python -m rag.embedder --all   모두 다시 만든다 (임베딩 모델을 바꿨을 때. 모델이 다르면 벡터끼리 비교할 수 없다)
"""
import json
import logging
import sqlite3

import board
import llm
from rag import chunker

log = logging.getLogger(__name__)

# 한 번에 보낼 조각 수. 하나씩 보내면 68번 왕복해야 하고, 너무 많이 보내면 요청 하나의 토큰 한도에 걸릴 수 있다.
BATCH = 100


def fill_missing(conn: sqlite3.Connection) -> int:
    """벡터가 없는 조각만 채우고, 채운 개수를 돌려준다.
    왜 "없는 것만"인가: 중간에 실패해도 다시 실행하면 이어서 하고, 이미 만든 것에 돈을 또 쓰지 않는다."""
    rows = conn.execute("SELECT id, text FROM chunks WHERE embedding IS NULL ORDER BY id").fetchall()
    for i in range(0, len(rows), BATCH):
        batch = rows[i:i + BATCH]
        vectors = llm.embed([r["text"] for r in batch])
        with conn:  # 묶음마다 저장한다. 뒤쪽이 실패해도 앞에서 만든 벡터는 남는다
            conn.executemany("UPDATE chunks SET embedding = ? WHERE id = ?",
                             [(json.dumps(v), r["id"]) for v, r in zip(vectors, batch, strict=True)])
    return len(rows)


def refresh_post(conn: sqlite3.Connection, post_id: int) -> None:
    """글이나 댓글이 새로 저장된 뒤 부른다(post_ai.py). 그 글의 조각을 다시 만들고 임베딩한다 → 방금 쓴 글도 챗봇이 찾는다.

    AI 호출이 실패해도 예외를 던지지 않는다. 글은 이미 저장됐는데 "저장 실패"라고 보이면 사용자가 또 올리게 된다.
    벡터가 빈 채로 남은 조각은 검색에서 빠지고, 다음에 fill_missing이 채운다."""
    with conn:
        chunker.rebuild_post_chunks(conn, board.get_post(conn, post_id))
    try:
        fill_missing(conn)
    except llm.AIError as e:
        log.warning("글 %s 임베딩을 나중으로 미룸: %s", post_id, e.message)


if __name__ == "__main__":
    import sys
    from contextlib import closing

    import db

    with closing(db.connect()) as conn:
        if "--all" in sys.argv:
            chunker.rebuild_all(conn)
        try:
            n = fill_missing(conn)
        except llm.AIError as e:
            raise SystemExit(f"실패 ({e.code}): {e.message}")
        total = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        print(f"새로 임베딩한 조각 {n}개 / 전체 {total}개")
