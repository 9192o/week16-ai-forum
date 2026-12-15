import time
from pathlib import Path

from rag.chunker import make_chunks, embed_text
from rag.embedder import embed_passages, to_pgvector
from routes.posts import fetch_post

DELETE_SQL = "DELETE FROM chunks WHERE post_id = %s"
INSERT_SQL = """INSERT INTO chunks(post_id, kind, ord, content, embedding)
                VALUES(%s, %s, %s, %s, %s::vector)"""

def index_post(cur, post_id):
    cur.execute(DELETE_SQL, (post_id,))
    post = fetch_post(cur, post_id)
    if post is None:
        return 0
    chunks = make_chunks(post)
    vecs = embed_passages([embed_text(post, c) for c in chunks])
    for c, v in zip(chunks, vecs):
        cur.execute(INSERT_SQL, (c["post_id"], c["kind"], c["ord"], c["content"], to_pgvector(v)))
    return len(chunks)

def rebuild_all(cur):
    # 전체 재생성: schema.sql 실행(chunks 새로 만듦) → 모든 글 색인
    schema = Path(__file__).resolve().parent.parent / "schema.sql"
    cur.execute(schema.read_text(encoding="utf-8"))
    cur.execute("SELECT id FROM posts ORDER BY id")
    ids = [row["id"] for row in cur.fetchall()]
    total = sum(index_post(cur, pid) for pid in ids)
    return len(ids), total

if __name__ == "__main__":
    from db import get_conn

    start = time.time()
    with get_conn() as conn, conn.cursor() as cur:
        n_posts, n_chunks = rebuild_all(cur)
        print(f"글 {n_posts}개 → chunk {n_chunks}개 저장 ({time.time() - start:.1f}초)")
