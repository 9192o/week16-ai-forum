"""게시판 MCP tool 본체 (과제 8절).

MCP 서버(server.py)가 이 함수들을 tool로 노출하고, Day 5 Agent도 같은 함수를 쓴다.
예상한 실패(잘못된 입력, 없는 글)는 ToolError로 알린다 → 클라이언트는 is_error=True와 이 메시지를 받는다.
"""
import json
from datetime import date, timedelta
from statistics import median

from mcp.server.mcpserver.exceptions import ToolError

from db import get_conn
from rag.config import MIN_MARGIN
from rag.embedder import embed_query, to_pgvector
from rag.llm import ask_llm
from routes.posts import TAGS_SQL, fetch_post

MAX_TITLE = 200
MAX_BODY = 5000
MAX_QUERY = 500
MAX_LIMIT = 10
MAX_SUGGESTED_TAGS = 5


# ---------- 입력 검증 도우미 ----------

def _text(value: str, field: str, max_len: int, required: bool = True) -> str:
    value = (value or "").strip()
    if required and not value:
        raise ToolError(f"{field}은(는) 비워 둘 수 없습니다")
    if len(value) > max_len:
        raise ToolError(f"{field}은(는) {max_len}자 이하여야 합니다 (지금 {len(value)}자)")
    return value


def _date(value: str, field: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"{field}는 YYYY-MM-DD 형식이어야 합니다 (받은 값: {value!r})") from None


# ---------- tool 1. search_posts ----------

def search_posts(query: str = "", tag: str = "", since: str = "", until: str = "", limit: int = 5) -> dict:
    """키워드(뜻 검색), 태그, 기간으로 게시글을 찾는다.

    query가 있으면 임베딩으로 뜻이 가까운 순, 없으면 최신순.
    since/until은 YYYY-MM-DD, until 날짜 당일까지 포함. 결과는 최대 limit개(1~10).
    """
    query = _text(query, "query", MAX_QUERY, required=False)
    tag = _text(tag, "tag", 50, required=False)
    since_d, until_d = _date(since, "since"), _date(until, "until")
    if since_d and until_d and since_d > until_d:
        raise ToolError(f"since({since_d})가 until({until_d})보다 늦습니다")
    if not 1 <= limit <= MAX_LIMIT:
        raise ToolError(f"limit은 1~{MAX_LIMIT} 사이여야 합니다 (받은 값: {limit})")

    conds, params = [], {"limit": limit}
    if tag:
        # 글마다 "이 태그가 붙어 있나"만 확인 → 태그 테이블을 JOIN하지 않고 EXISTS로 (글이 여러 줄로 불어나지 않음)
        conds.append("EXISTS (SELECT 1 FROM post_tags pt JOIN tags t ON t.id = pt.tag_id"
                     " WHERE pt.post_id = p.id AND lower(t.name) = lower(%(tag)s))")
        params["tag"] = tag
    if since_d:
        conds.append("p.created_at >= %(since)s")
        params["since"] = since_d
    if until_d:
        conds.append("p.created_at < %(until)s")
        params["until"] = until_d + timedelta(days=1)   # until 당일까지 포함
    where = ("WHERE " + " AND ".join(conds)) if conds else ""

    if query:
        params["q"] = to_pgvector(embed_query(query))
        sql = f"""
            SELECT p.id, p.title, p.author, p.created_at, {TAGS_SQL}, s.score
              FROM (SELECT post_id, max(1 - (embedding <=> %(q)s::vector)) AS score
                      FROM chunks GROUP BY post_id) s
              JOIN posts p ON p.id = s.post_id
              {where}
             ORDER BY s.score DESC
             LIMIT %(limit)s
        """
    else:
        sql = f"""
            SELECT p.id, p.title, p.author, p.created_at, {TAGS_SQL}
              FROM posts p
              {where}
             ORDER BY p.created_at DESC, p.id DESC
             LIMIT %(limit)s
        """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    posts = []
    for r in rows:
        item = {"id": r["id"], "title": r["title"], "author": r["author"],
                "created_at": r["created_at"].isoformat(timespec="seconds"), "tags": r["tags"]}
        if "score" in r:
            item["score"] = round(r["score"], 3)
        posts.append(item)
    return {"count": len(posts), "order": "relevance" if query else "latest", "posts": posts}


# ---------- tool 2. get_post ----------

def get_post(post_id: int) -> dict:
    """게시글 ID로 본문, 태그, 댓글을 가져온다."""
    if post_id < 1:
        raise ToolError(f"post_id는 1 이상이어야 합니다 (받은 값: {post_id})")
    with get_conn() as conn, conn.cursor() as cur:
        post = fetch_post(cur, post_id)
    if post is None:
        raise ToolError(f"{post_id}번 게시글이 없습니다")
    return post


# ---------- tool 3. detect_duplicate ----------

# 판정 기준 (12-16 측정, 근거는 learn/04-day4-mcp.md)
DUP_HIGH_SCORE = 0.90   # 1등 글 점수가 이 이상이고
DUP_HIGH_MARGIN = 0.07  # 배경(중앙값)보다 이만큼 튀어나오면 "높음" (바꿔 말한 같은 질문 0.077, 관련만 있는 질문 0.030)


def detect_duplicate(title: str, body: str = "") -> dict:
    """새 글(제목+본문)과 뜻이 비슷한 기존 게시글을 찾아 중복 가능성을 판단한다.

    level: 높음(거의 같은 질문) / 가능(관련 글 있음, 직접 확인 필요) / 낮음(새 주제).
    """
    title = _text(title, "title", MAX_TITLE)
    body = _text(body, "body", MAX_BODY, required=False)
    qvec = to_pgvector(embed_query(f"{title}\n{body[:1000]}"))   # 앞부분만: 질문 임베딩은 512토큰까지

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT p.id, p.title, s.score
              FROM (SELECT post_id, max(1 - (embedding <=> %(q)s::vector)) AS score
                      FROM chunks GROUP BY post_id) s
              JOIN posts p ON p.id = s.post_id
             ORDER BY s.score DESC
        """, {"q": qvec})
        rows = cur.fetchall()
    if not rows:
        return {"level": "낮음", "reason": "비교할 게시글이 없습니다", "candidates": []}

    scores = [r["score"] for r in rows]
    top, margin = scores[0], scores[0] - median(scores)
    if top >= DUP_HIGH_SCORE and margin >= DUP_HIGH_MARGIN:
        level, reason = "높음", "거의 같은 내용의 글이 있습니다"
    elif margin >= MIN_MARGIN:
        level, reason = "가능", "관련된 글이 있습니다. 내용이 겹치는지 확인하세요"
    else:
        level, reason = "낮음", "눈에 띄게 비슷한 글이 없습니다"

    candidates = [] if level == "낮음" else [
        {"id": r["id"], "title": r["title"], "score": round(r["score"], 3)}
        for r in rows[:3] if top - r["score"] <= 0.03   # 1등과 비슷한 점수만
    ]
    return {"level": level, "reason": reason, "top_score": round(top, 3),
            "margin": round(margin, 3), "candidates": candidates}


# ---------- tool 4. suggest_tags ----------

TAG_SYSTEM = """너는 개발 학습 게시판의 태그 추천기다.
- 글의 핵심 주제를 나타내는 태그를 1~5개 고른다.
- 아래 <existing_tags>에 같은 뜻의 태그가 있으면 반드시 그 이름을 글자 그대로 쓴다(대소문자, 띄어쓰기 포함).
- 기존 태그로 표현할 수 없을 때만 새 태그를 만든다. 새 태그는 짧은 명사로.
- 너무 넓은 태그(예: 개발, 질문)는 피한다."""

TAG_SCHEMA = {
    "type": "object",
    "properties": {"tags": {"type": "array", "items": {"type": "string"}}},
    "required": ["tags"],
    "additionalProperties": False,
}


def suggest_tags(title: str, body: str = "") -> dict:
    """제목과 본문을 보고 태그를 추천한다. 게시판에 이미 있는 태그를 우선 쓴다."""
    title = _text(title, "title", MAX_TITLE)
    body = _text(body, "body", MAX_BODY, required=False)

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT t.name, count(*) AS n FROM tags t JOIN post_tags pt ON pt.tag_id = t.id
             GROUP BY t.name ORDER BY n DESC, t.name
        """)
        existing = {r["name"]: r["n"] for r in cur.fetchall()}

    prompt = (f"<existing_tags>{', '.join(existing)}</existing_tags>\n\n"
              f"<post>\n제목: {title}\n본문: {body or '(없음)'}\n</post>")
    data = json.loads(ask_llm(prompt, system=TAG_SYSTEM, max_tokens=1024, schema=TAG_SCHEMA))

    # LLM 결과를 그대로 믿지 않고 정리: 공백 제거, 중복 제거, 기존 태그는 대소문자를 게시판 표기로 맞춤, 최대 5개
    lower_map = {name.lower(): name for name in existing}
    tags = []
    for raw in data["tags"]:
        name = lower_map.get(raw.strip().lower(), raw.strip())
        if name and name not in tags:
            tags.append(name)
    tags = tags[:MAX_SUGGESTED_TAGS]
    return {
        "tags": tags,
        "existing": [t for t in tags if t in existing],
        "new": [t for t in tags if t not in existing],
    }
