"""질문과 가까운 chunk를 찾아 글 단위로 묶는다."""
from rag.embedder import embed_query, to_pgvector

SEARCH_SQL = """
    SELECT c.post_id, p.title, c.kind, c.ord, c.content,
           1 - (c.embedding <=> %(q)s::vector) AS similarity
      FROM chunks c
      JOIN posts p ON p.id = c.post_id
     ORDER BY c.embedding <=> %(q)s::vector
     LIMIT %(n)s
"""


def search_chunks(cur, question, n=20):
    """질문과 가까운 chunk n개를 가까운 순서로."""
    qvec = to_pgvector(embed_query(question))
    cur.execute(SEARCH_SQL, {"q": qvec, "n": n})
    return cur.fetchall()


def group_by_post(rows, k=3, per_post=2):
    """chunk들을 글 단위로 묶어 상위 k개 글. 글마다 가까운 chunk per_post개까지."""
    posts = {}
    for r in rows:                        # rows는 이미 가까운 순서
        p = posts.setdefault(r["post_id"], {
            "post_id": r["post_id"],
            "title": r["title"],
            "score": r["similarity"],     # 처음 만난 chunk = 그 글의 최고 점수
            "chunks": [],
        })
        if len(p["chunks"]) < per_post:
            p["chunks"].append(r)
    return list(posts.values())[:k]       # dict는 넣은 순서 유지 → 점수 높은 순


if __name__ == "__main__":
    from db import get_conn
    q = "문맥 교환 비용이 왜 커?"
    with get_conn() as conn, conn.cursor() as cur:
        rows = search_chunks(cur, q)
    print(f"[chunk {len(rows)}개]")
    for r in rows:
        print(f"  {r['similarity']:.3f}  {r['post_id']:>3} {r['kind']:<7} {r['ord']}  {r['title'][:30]}")
    print("[글 단위 top-3]")
    for p in group_by_post(rows):
        print(f"  {p['score']:.3f}  {p['post_id']:>3}  {p['title']}  (chunk {len(p['chunks'])}개)")