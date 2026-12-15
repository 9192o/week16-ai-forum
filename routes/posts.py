"""게시판 API
GET  /api/posts                  게시글 목록
GET  /api/posts/<id>             게시글 상세 (본문 + 댓글 + 태그)
POST /api/posts                  게시글 작성
POST /api/posts/<id>/comments    댓글 작성
"""
from flask import Blueprint, jsonify, request

from db import get_conn

bp = Blueprint("posts", __name__, url_prefix="/api/posts")

# 글 하나의 태그를 배열로 모으는 SQL 조각 (태그가 없으면 빈 배열)
TAGS_SQL = """
    COALESCE(
        (SELECT array_agg(t.name ORDER BY t.name)
           FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
          WHERE pt.post_id = p.id),
        '{}'
    ) AS tags
"""

MAX_TITLE = 200
MAX_TAGS = 10


def error(message: str, status: int):
    return jsonify({"error": message}), status


def to_iso(row: dict, key: str = "created_at") -> dict:
    row[key] = row[key].isoformat(timespec="seconds")
    return row


def parse_tags(raw) -> list[str]:
    """태그 입력을 리스트로 정리 ["RAG", "embedding"] 도 "RAG, embedding" 도 받음."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, list):
        raise ValueError("tags 는 문자열 배열이거나 쉼표로 구분한 문자열이어야 합니다")
    tags = []
    for t in raw:
        name = str(t).strip().lstrip("#")
        if name and name not in tags:
            tags.append(name)
    if len(tags) > MAX_TAGS:
        raise ValueError(f"태그는 최대 {MAX_TAGS}개까지 입력할 수 있습니다")
    return tags


def save_tags(cur, post_id: int, tags: list[str]) -> None:
    """태그 이름을 tags 표에 넣고(이미 있으면 그대로) post_tags 로 글과 잇는다."""
    for name in tags:
        cur.execute(
            "INSERT INTO tags (name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
            (name,),
        )
        tag_id = cur.fetchone()["id"]
        cur.execute(
            "INSERT INTO post_tags (post_id, tag_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (post_id, tag_id),
        )


def fetch_post(cur, post_id: int) -> dict | None:
    """글 하나를 JSON 모양으로. 없으면 None."""
    cur.execute(
        f"SELECT p.id, p.title, p.body, p.author, p.created_at, p.source, {TAGS_SQL} FROM posts p WHERE p.id = %s",
        (post_id,),
    )
    post = cur.fetchone()
    if post is None:
        return None
    cur.execute(
        "SELECT id, author, body, created_at, source FROM comments WHERE post_id = %s ORDER BY created_at, id",
        (post_id,),
    )
    post["comments"] = [to_iso(c) for c in cur.fetchall()]
    return to_iso(post)


@bp.get("")
def list_posts():
    """목록: 최신 글이 위로. ?tag=RAG 를 붙이면 그 태그 글만."""
    tag = request.args.get("tag", "").strip()
    sql = f"""
        SELECT p.id, p.title, p.author, p.created_at, p.source,
               (SELECT count(*) FROM comments c WHERE c.post_id = p.id) AS comment_count,
               {TAGS_SQL}
          FROM posts p
    """
    params: tuple = ()
    if tag:
        sql += " WHERE EXISTS (SELECT 1 FROM post_tags pt JOIN tags t ON t.id = pt.tag_id WHERE pt.post_id = p.id AND t.name = %s)"
        params = (tag,)
    sql += " ORDER BY p.created_at DESC, p.id DESC"
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        posts = [to_iso(r) for r in cur.fetchall()]
    return jsonify({"posts": posts, "count": len(posts)})


@bp.get("/<int:post_id>")
def get_post(post_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        post = fetch_post(cur, post_id)
    if post is None:
        return error(f"{post_id}번 게시글이 없습니다", 404)
    return jsonify(post)


@bp.post("")
def create_post():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("JSON 본문이 필요합니다", 400)
    title = str(data.get("title", "")).strip()
    body = str(data.get("body", "")).strip()
    author = str(data.get("author", "")).strip() or "익명"
    if not title or not body:
        return error("제목과 본문은 비워 둘 수 없습니다", 400)
    if len(title) > MAX_TITLE:
        return error(f"제목은 {MAX_TITLE}자 이하로 입력해 주세요", 400)
    try:
        tags = parse_tags(data.get("tags"))
    except ValueError as e:
        return error(str(e), 400)

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO posts (title, body, author) VALUES (%s, %s, %s) RETURNING id",
            (title, body, author),
        )
        post_id = cur.fetchone()["id"]
        save_tags(cur, post_id, tags)

        from rag.indexer import index_post
        index_post(cur, post_id)

        post = fetch_post(cur, post_id)
    return jsonify(post), 201


@bp.post("/<int:post_id>/comments")
def create_comment(post_id: int):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("JSON 본문이 필요합니다", 400)
    body = str(data.get("body", "")).strip()
    author = str(data.get("author", "")).strip() or "익명"
    if not body:
        return error("댓글 내용은 비워 둘 수 없습니다", 400)

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM posts WHERE id = %s", (post_id,))
        if cur.fetchone() is None:
            return error(f"{post_id}번 게시글이 없습니다", 404)
        cur.execute(
            "INSERT INTO comments (post_id, author, body) VALUES (%s, %s, %s) RETURNING id, author, body, created_at, source",
            (post_id, author, body),
        )
        comment = to_iso(cur.fetchone())

        from rag.indexer import index_post
        index_post(cur, post_id)
        
    return jsonify(comment), 201
