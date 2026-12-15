"""seed 데이터를 DB에 넣는다. 실행할 때마다 게시판 데이터를 비우고 처음부터 다시 넣는다.

실행: .venv\\Scripts\\python seed\\seed.py
  1. schema.sql 적용 (테이블이 없으면 만든다)
  2. posts, comments, tags, post_tags 를 비운다
  3. velog_posts.json (내 블로그 실제 글, source='velog')
     + ai_seed.json (AI가 만든 보충 글과 댓글, source='ai-seed') 을 넣는다
  4. RAG chunk 를 전부 다시 만든다 (schema.sql 이 chunks 를 비우고, 위 INSERT 는 index_post 를 거치지 않으므로)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from db import get_conn  # noqa: E402
from routes.posts import save_tags  # noqa: E402

SEED_DIR = Path(__file__).resolve().parent


def insert_post(cur, post: dict, source: str) -> int:
    cur.execute(
        "INSERT INTO posts (title, body, author, created_at, source) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (post["title"], post["body"], post["author"], post["created_at"], source),
    )
    post_id = cur.fetchone()["id"]
    save_tags(cur, post_id, post.get("tags", []))
    return post_id


def insert_comments(cur, post_id: int, comments: list[dict]) -> None:
    for c in comments:
        cur.execute(
            "INSERT INTO comments (post_id, author, body, created_at, source) VALUES (%s, %s, %s, %s, 'ai-seed')",
            (post_id, c["author"], c["body"], c["created_at"]),
        )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    velog = json.loads((SEED_DIR / "velog_posts.json").read_text(encoding="utf-8"))
    ai = json.loads((SEED_DIR / "ai_seed.json").read_text(encoding="utf-8"))

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
        cur.execute("TRUNCATE posts, comments, tags, post_tags RESTART IDENTITY CASCADE")

        title_to_id = {}
        for p in velog:
            title_to_id[p["title"]] = insert_post(cur, p, "velog")
        for p in ai["posts"]:
            post_id = insert_post(cur, p, "ai-seed")
            insert_comments(cur, post_id, p.get("comments", []))

        missing = [t for t in ai["velog_comments"] if t not in title_to_id]
        if missing:
            raise SystemExit(f"velog_comments 의 제목이 velog_posts.json 에 없습니다: {missing}")
        for title, comments in ai["velog_comments"].items():
            insert_comments(cur, title_to_id[title], comments)

        cur.execute("SELECT source, count(*) AS n FROM posts GROUP BY source ORDER BY source")
        by_source = {r["source"]: r["n"] for r in cur.fetchall()}
        cur.execute("SELECT count(*) AS n FROM comments")
        n_comments = cur.fetchone()["n"]
        cur.execute("SELECT count(*) AS n FROM tags")
        n_tags = cur.fetchone()["n"]

        # 4. 전체 색인: 글을 직접 INSERT 해서 chunk 가 없으니 전부 다시 만든다 (임베딩 모델 로드로 20초 정도)
        from rag.indexer import rebuild_all
        _, n_chunks = rebuild_all(cur)

    print(f"게시글 {sum(by_source.values())}개 {by_source}, 댓글 {n_comments}개, 태그 {n_tags}개, chunk {n_chunks}개")


if __name__ == "__main__":
    main()
