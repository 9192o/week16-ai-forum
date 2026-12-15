"""seed 데이터 적재.

    python seed/load_seed.py           # DB가 비어 있을 때만 넣는다
    python seed/load_seed.py --reset   # 기존 데이터를 지우고 처음부터 다시 넣는다

두 부분으로 나눴다.
1) 글·태그·댓글·좋아요·작성일 적재 — AI 없이 지금 바로 된다.
2) AI 요약·임베딩 채우기 — "아직 없는 것만" 채운다(post_ai.py). 키가 없으면 건너뛴다.
   왜 나눴나: AI 호출은 돈과 시간이 든다. 글을 다시 넣을 때마다 요약·임베딩을 새로 만들 필요가 없고,
   API 키가 없어도 화면 개발(1~3단계)은 계속할 수 있어야 하기 때문이다.
"""
import argparse
import json
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # `python seed/load_seed.py`로 실행해도 프로젝트 모듈을 찾게

import board  # noqa: E402
import config  # noqa: E402
import db  # noqa: E402
import post_ai  # noqa: E402
from rag import chunker  # noqa: E402

SEED_DIR = Path(__file__).resolve().parent
TABLES_IN_DELETE_ORDER = ["tool_logs", "agent_runs", "chunks", "post_tags", "comments", "tags", "posts"]


def load_files() -> tuple[list[dict], dict]:
    posts = json.loads((SEED_DIR / "posts.json").read_text(encoding="utf-8"))
    pairs = json.loads((SEED_DIR / "pairs.json").read_text(encoding="utf-8"))
    return posts, pairs


def check_seed(posts: list[dict], pairs: dict) -> None:
    """seed가 HANDOFF 5.6 조건을 지키는지 넣기 전에 확인한다. 어기면 바로 멈춘다."""
    keys = [p["key"] for p in posts]
    dup = [k for k, n in Counter(keys).items() if n > 1]
    assert not dup, f"key가 겹쳐요: {dup}"
    assert len(posts) >= 30, f"글이 30개 이상이어야 해요 (지금 {len(posts)}개)"

    for group in ("near_duplicate", "similar", "unrelated"):
        for a, b in pairs[group]:
            assert a in keys and b in keys, f"pairs.json의 {group}에 없는 key가 있어요: {a}, {b}"

    for p in posts:
        path = ROOT / p["thumbnail_url"].lstrip("/")
        assert path.is_file(), f"썸네일 파일이 없어요: {p['key']} → {path}"

    # 05-2 '근거 부족' 시연용: Svelte 글은 하나도 없어야 한다
    svelte = [p["key"] for p in posts if "svelte" in json.dumps(p, ensure_ascii=False).lower()]
    assert not svelte, f"Svelte가 들어간 글이 있어요: {svelte}"


def reset(conn) -> None:
    with conn:
        for table in TABLES_IN_DELETE_ORDER:
            conn.execute(f"DELETE FROM {table}")
        # AUTOINCREMENT 번호도 처음부터 → 다시 넣어도 글 id가 1번부터 같게 나온다(README·테스트에서 id를 쓰기 쉽게)
        conn.execute("DELETE FROM sqlite_sequence")


def insert_posts(conn, posts: list[dict]) -> dict[str, int]:
    """작성일 순서대로 넣어서 id가 시간 순서와 같게 한다. 반환값: key → DB id (실험 스크립트가 씀)."""
    key_to_id = {}
    for p in sorted(posts, key=lambda p: p["created_at"]):
        # 화면 API와 같은 board.create_post를 써서, seed도 같은 입력 검증을 통과해야 들어간다.
        # 썸네일만 따로 넣는다: seed 이미지는 우리 서버 안의 파일(/static/img/seed/…)이라 http(s) 주소 검사에 걸린다.
        # 검사를 느슨하게 하면 사용자 입력까지 풀리므로, 검사는 그대로 두고 seed만 여기서 저장한다.
        post_id = board.create_post(conn, {**p, "thumbnail_url": ""}, created_at=p["created_at"], likes=p.get("likes", 0))
        with conn:
            conn.execute("UPDATE posts SET thumbnail_url = ? WHERE id = ?", (p["thumbnail_url"], post_id))
        for c in p.get("comments", []):
            board.add_comment(conn, post_id, c, created_at=c["created_at"])
        key_to_id[p["key"]] = post_id
    return key_to_id


def fill_missing_ai(conn) -> None:
    """AI 요약·임베딩이 없는 글만 채운다."""
    # 조각 나누기는 AI 없이 되므로 키와 상관없이 해 둔다.
    no_chunks = conn.execute(
        "SELECT id FROM posts p WHERE NOT EXISTS (SELECT 1 FROM chunks c WHERE c.post_id = p.id)"
    ).fetchall()
    with conn:
        for r in no_chunks:
            chunker.rebuild_post_chunks(conn, board.get_post(conn, r["id"]))
    post_ai.fill_all(conn)


def report(conn, key_to_id: dict[str, int]) -> None:
    n_posts = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    n_comments = conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
    first, last = conn.execute("SELECT MIN(created_at), MAX(created_at) FROM posts").fetchone()
    print(f"글 {n_posts}개, 댓글 {n_comments}개, 작성일 {first[:10]} ~ {last[:10]}")

    # 01 추천 질문 시연용 주제가 넉넉한지 (키워드 검색과 같은 기준: 제목·본문·태그)
    for label, q in (("React", "React"), ("백엔드", "백엔드"), ("RAG", "RAG")):
        print(f"  '{label}' 검색 결과: {board.search_posts(conn, q=q)['total']}개")
    print(f"  'Svelte' 검색 결과: {board.search_posts(conn, q='Svelte')['total']}개 (0이어야 함)")

    print("인기 배너 (좋아요 상위 4개):")
    for p in board.popular_posts(conn, 4):
        print(f"  ♥{p['likes']:>3}  #{p['id']} {p['title']}")


def main() -> int:
    parser = argparse.ArgumentParser(description="seed 데이터 적재")
    parser.add_argument("--reset", action="store_true", help="기존 데이터를 지우고 다시 넣기")
    args = parser.parse_args()

    posts, pairs = load_files()
    check_seed(posts, pairs)

    with closing(db.connect()) as conn:
        db.init_schema(conn)
        existing = conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
        if existing and not args.reset:
            print(f"이미 글이 {existing}개 있어요. 다시 넣으려면 --reset을 붙이세요. (AI 채우기만 진행)")
            fill_missing_ai(conn)
            return 0
        if args.reset:
            reset(conn)
        key_to_id = insert_posts(conn, posts)
        print(f"DB: {config.DATABASE_PATH}")
        report(conn, key_to_id)
        fill_missing_ai(conn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
