"""질문과 가까운 chunk를 찾아 글 단위로 묶고, 근거가 있을 만한지 판단할 점수를 낸다."""
from statistics import median

from rag.config import SEARCH_CHUNKS, TOP_POSTS, CHUNKS_PER_POST
from rag.embedder import embed_query, to_pgvector

SEARCH_SQL = """
    SELECT c.post_id, p.title, c.kind, c.ord, c.content,
           1 - (c.embedding <=> %(q)s::vector) AS similarity
      FROM chunks c
      JOIN posts p ON p.id = c.post_id
     ORDER BY c.embedding <=> %(q)s::vector
     LIMIT %(n)s
"""

# 모든 글의 점수(그 글에서 가장 가까운 chunk의 유사도). 배경 점수(중앙값)를 구하는 데 씀 
POST_SCORES_SQL = """
    SELECT post_id, max(1 - (embedding <=> %(q)s::vector)) AS score
      FROM chunks
     GROUP BY post_id
"""


def search_chunks(cur, qvec, n=SEARCH_CHUNKS):
    """질문 벡터와 가까운 chunk n개를 가까운 순서로."""
    cur.execute(SEARCH_SQL, {"q": qvec, "n": n})
    return cur.fetchall()


def group_by_post(rows, k=TOP_POSTS, per_post=CHUNKS_PER_POST):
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


def margin_over_background(cur, qvec):
    """1등 글 점수 - 전체 글 점수의 중앙값. 작으면 튀어나온 글이 없다 = 근거 없음."""
    cur.execute(POST_SCORES_SQL, {"q": qvec})
    scores = [r["score"] for r in cur.fetchall()]
    return max(scores) - median(scores)


def retrieve(cur, question):
    """질문 → (상위 글 목록, 1등-중앙값 차). 질문 임베딩은 한 번만."""
    qvec = to_pgvector(embed_query(question))
    posts = group_by_post(search_chunks(cur, qvec))
    return posts, margin_over_background(cur, qvec)


if __name__ == "__main__":
    from db import get_conn
    for q in ["문맥 교환 비용이 왜 커?", "김치찌개 맛있게 끓이는 법", "파이썬 GIL이 뭐야?"]:
        with get_conn() as conn, conn.cursor() as cur:
            posts, margin = retrieve(cur, q)
        print(f"\n{q}  (1등-중앙값 {margin:.3f})")
        for p in posts:
            print(f"  {p['score']:.3f}  {p['post_id']:>3}  {p['title']}  (chunk {len(p['chunks'])}개)")