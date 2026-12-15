"""게시판 로직: 검색·조회·작성·댓글·좋아요와 입력 검증.

왜 app.py(라우트)와 나눴나:
5단계의 MCP tool(search_posts, get_post)도 같은 검색·조회를 써야 한다.
라우트 안에 SQL을 두면 tool이 같은 코드를 또 짜야 하고, 둘의 결과가 달라질 수 있다.
그래서 "게시판이 할 줄 아는 일"을 이 파일에 모으고, 화면 API와 tool이 모두 이 함수를 부른다.
"""
import re
import sqlite3
from urllib.parse import urlparse

# 입력 길이 제한. DB에 너무 긴 값이 들어가 화면·임베딩 비용이 터지지 않게 한다.
LIMITS = {
    "title": 100,
    "author": 30,
    "body": 5000,
    "url": 500,
    "tag": 30,
    "tags": 10,  # 글 하나에 태그 최대 개수
    "comment": 1000,
}
PER_PAGE = 8  # Figma 01·06 카드 그리드가 2열 × 4줄


class ValidationError(Exception):
    """입력이 잘못됐을 때. fields에 {칸 이름: 화면에 보여 줄 문구}를 담아 화면이 해당 칸을 error 상태로 바꾸게 한다."""

    def __init__(self, fields: dict[str, str]):
        super().__init__("입력값을 확인해 주세요")
        self.fields = fields


# ---------------------------------------------------------------- 검증

def is_http_url(value: str) -> bool:
    """http/https 주소인지 확인. javascript: 같은 주소가 '포폴 바로가기' 링크로 들어가는 걸 막는다."""
    if not value or any(ch.isspace() for ch in value):
        return False
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def clean_tags(raw) -> list[str]:
    """태그 정리: 앞의 '#' 제거, 공백 제거, 대소문자만 다른 중복은 하나로.

    표기는 사용자가 쓴 그대로 둔다(#React → "React"). 화면에서 '#'을 붙여 보여 준다.
    """
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, list):
        return []
    result, seen = [], set()
    for item in raw:
        if not isinstance(item, str):
            continue
        name = item.strip().lstrip("#").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result


def validate_post(data: dict) -> dict:
    """글 작성 입력 검증. 통과하면 정리된 값을, 아니면 ValidationError를 던진다.

    필수: 외부 링크, 글쓴이, 제목, 태그(1개 이상), 본문. 썸네일은 선택(없으면 대체 이미지).
    브라우저에서도 같은 검사를 하지만, API를 직접 호출하는 경우도 있으니 서버에서 한 번 더 막는다.
    """
    def text(key):
        value = data.get(key)
        return value.strip() if isinstance(value, str) else ""

    clean = {
        "link_url": text("link_url"),
        "author": text("author"),
        "title": text("title"),
        "body": text("body"),
        "thumbnail_url": text("thumbnail_url"),
        "tags": clean_tags(data.get("tags")),
    }
    errors = {}

    if not clean["link_url"]:
        errors["link_url"] = "외부 링크를 입력해 주세요"
    elif len(clean["link_url"]) > LIMITS["url"] or not is_http_url(clean["link_url"]):
        errors["link_url"] = "http:// 또는 https://로 시작하는 주소를 입력해 주세요"

    for key, empty_msg, label in (("author", "글쓴이를", "글쓴이는"), ("title", "제목을", "제목은"), ("body", "본문을", "본문은")):
        if not clean[key]:
            errors[key] = f"{empty_msg} 입력해 주세요"
        elif len(clean[key]) > LIMITS[key]:
            errors[key] = f"{label} {LIMITS[key]}자까지 쓸 수 있어요"

    if not clean["tags"]:
        errors["tags"] = "태그를 1개 이상 입력해 주세요"
    elif len(clean["tags"]) > LIMITS["tags"]:
        errors["tags"] = f"태그는 {LIMITS['tags']}개까지 달 수 있어요"
    elif any(len(t) > LIMITS["tag"] for t in clean["tags"]):
        errors["tags"] = f"태그 하나는 {LIMITS['tag']}자까지 쓸 수 있어요"

    if clean["thumbnail_url"] and (len(clean["thumbnail_url"]) > LIMITS["url"] or not is_http_url(clean["thumbnail_url"])):
        errors["thumbnail_url"] = "http:// 또는 https://로 시작하는 이미지 주소를 입력해 주세요"

    if errors:
        raise ValidationError(errors)
    return clean


def validate_comment(data: dict) -> dict:
    author = data.get("author", "").strip() if isinstance(data.get("author"), str) else ""
    body = data.get("body", "").strip() if isinstance(data.get("body"), str) else ""
    errors = {}
    if not author:
        errors["author"] = "이름을 입력해 주세요"
    elif len(author) > LIMITS["author"]:
        errors["author"] = f"이름은 {LIMITS['author']}자까지 쓸 수 있어요"
    if not body:
        errors["body"] = "댓글을 입력해 주세요"
    elif len(body) > LIMITS["comment"]:
        errors["body"] = f"댓글은 {LIMITS['comment']}자까지 쓸 수 있어요"
    if errors:
        raise ValidationError(errors)
    return {"author": author, "body": body}


# ---------------------------------------------------------------- 조회

def _tags_by_post(conn: sqlite3.Connection, post_ids: list[int]) -> dict[int, list[str]]:
    """여러 글의 태그를 쿼리 한 번으로 가져온다(글마다 따로 물으면 목록 8개에 쿼리 8번)."""
    if not post_ids:
        return {}
    marks = ",".join("?" * len(post_ids))
    rows = conn.execute(
        f"""SELECT pt.post_id, t.name FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
            WHERE pt.post_id IN ({marks}) ORDER BY pt.post_id, pt.position""",
        post_ids,
    ).fetchall()
    result: dict[int, list[str]] = {pid: [] for pid in post_ids}
    for r in rows:
        result[r["post_id"]].append(r["name"])
    return result


def _card(row: sqlite3.Row, tags: list[str]) -> dict:
    """목록·검색·배너 카드에 필요한 필드만. 본문 전체는 상세에서만 보낸다(응답을 가볍게)."""
    return {
        "id": row["id"],
        "title": row["title"],
        "author": row["author"],
        "tags": tags,
        "ai_summary": row["ai_summary"],
        # AI 요약은 4단계 이후에 생긴다. 그 전까지 카드가 비지 않도록 본문 앞부분을 대신 보낸다.
        "excerpt": row["body"][:120],
        "thumbnail_url": row["thumbnail_url"],
        "likes": row["likes"],
        "created_at": row["created_at"],
    }


def has_term(text: str, term: str) -> bool:
    """검색어가 글에 있는지. 영어는 낱말이 시작하는 곳에서만 찾는다.

    왜: 글자가 들어 있기만 하면 찾는 방식(LIKE '%rag%')은 "RAG"를 검색할 때 chrome.sto"rag"e가 나오는 글까지 찾는다.
        챗봇도 같은 검색을 쓰므로, 엉뚱한 글이 근거로 들어가 "RAG 프로젝트가 6개"라고 잘못 답했다.
    - 낱말 앞부분만 쳐도 찾는다: "Reac" → React
    - 소문자 뒤의 대문자도 낱말의 시작으로 본다: "SQL" → MySQL, "Script" → JavaScript
    - 한글은 어디에 있든 찾는다: 낱말이 붙는 말이라("채팅서버", "웹서버") 시작만 보면 놓치는 글이 많다."""
    if not re.match(r"[A-Za-z]", term):
        return term.lower() in text.lower()
    for m in re.finditer(re.escape(term), text, re.IGNORECASE):
        before, first = text[m.start() - 1:m.start()], text[m.start()]
        if not re.match(r"[A-Za-z]", before) or (before.islower() and first.isupper()):
            return True
    return False


def search_posts(
    conn: sqlite3.Connection,
    q: str = "",
    tags: list[str] | None = None,
    page: int = 1,
    per_page: int = PER_PAGE,
    created_from: str | None = None,
    created_to: str | None = None,
) -> dict:
    """키워드 + 태그(+ 기간)로 검색. 목록 화면(조건 없음)과 검색 화면, MCP search_posts가 모두 이 함수를 쓴다.

    - 키워드: 띄어쓰기로 나눈 단어가 **모두** 제목·본문·태그 중 어딘가에 있어야 한다 ("React 게임" → 둘 다 포함).
    - 태그 필터: 고른 태그를 **모두** 가진 글만. 필터를 더할수록 결과가 좁아지는 게 자연스럽다.
    - 태그 비교는 tags.name의 COLLATE NOCASE 덕분에 대소문자를 무시한다.
    - 기간(created_from/to)은 화면에선 안 쓰고, Agent 주간 리포트용으로 남겨 둔다.
    """
    where, params = [], []
    tag_match = "EXISTS (SELECT 1 FROM post_tags pt JOIN tags t ON t.id = pt.tag_id WHERE pt.post_id = p.id AND {})"
    conn.create_function("has_term", 2, has_term, deterministic=True)  # 위의 파이썬 함수를 SQL 안에서 쓸 수 있게 한다

    for term in (q or "").split():
        where.append(f"(has_term(p.title, ?) OR has_term(p.body, ?) OR {tag_match.format('has_term(t.name, ?)')})")
        params += [term, term, term]

    for tag in clean_tags(tags or []):
        where.append(tag_match.format("t.name = ?"))
        params.append(tag)

    if created_from:
        where.append("p.created_at >= ?")
        params.append(created_from)
    if created_to:
        where.append("p.created_at <= ?")
        params.append(created_to)

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM posts p {where_sql}", params).fetchone()[0]

    per_page = max(1, min(int(per_page), 50))
    total_pages = max(1, -(-total // per_page))  # 올림 나눗셈
    page = max(1, min(int(page), total_pages))
    rows = conn.execute(
        f"SELECT p.* FROM posts p {where_sql} ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    ).fetchall()

    tag_map = _tags_by_post(conn, [r["id"] for r in rows])
    return {
        "posts": [_card(r, tag_map[r["id"]]) for r in rows],
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
    }


def popular_posts(conn: sqlite3.Connection, limit: int = 4) -> list[dict]:
    """좋아요 순 상위 글 (01 인기 배너). 기간은 전체(사용자 결정). 좋아요가 같으면 최신 글이 먼저."""
    limit = max(1, min(int(limit), 4))
    rows = conn.execute(
        "SELECT * FROM posts WHERE likes > 0 ORDER BY likes DESC, created_at DESC, id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    tag_map = _tags_by_post(conn, [r["id"] for r in rows])
    return [_card(r, tag_map[r["id"]]) for r in rows]


def popular_tags(conn: sqlite3.Connection, limit: int = 8) -> list[str]:
    """많이 쓰인 태그 (06 검색 화면의 추천 태그 칩)."""
    rows = conn.execute(
        """SELECT t.name, COUNT(*) AS n FROM post_tags pt JOIN tags t ON t.id = pt.tag_id
           GROUP BY t.id ORDER BY n DESC, t.name LIMIT ?""",
        (max(1, min(int(limit), 30)),),
    ).fetchall()
    return [r["name"] for r in rows]


def get_post(conn: sqlite3.Connection, post_id: int) -> dict | None:
    """상세: 본문 + 태그 + 댓글(오래된 순 — 대화 흐름대로 읽히게). 없으면 None."""
    row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if row is None:
        return None
    comments = conn.execute(
        "SELECT id, author, body, created_at FROM comments WHERE post_id = ? ORDER BY created_at, id",
        (post_id,),
    ).fetchall()
    return {
        "id": row["id"],
        "title": row["title"],
        "body": row["body"],
        "author": row["author"],
        "tags": _tags_by_post(conn, [post_id])[post_id],
        "link_url": row["link_url"],
        "thumbnail_url": row["thumbnail_url"],
        "ai_summary": row["ai_summary"],
        "likes": row["likes"],
        "created_at": row["created_at"],
        "comments": [dict(c) for c in comments],
    }


def add_thumbnails(conn: sqlite3.Connection, refs: list[dict]) -> list[dict]:
    """참고 게시글 목록에 썸네일 주소를 붙인다(화면의 그림 카드용).
    왜 tool 결과에 넣지 않나: tool 결과는 LLM이 읽는다. 답을 만드는 데 쓸모없는 이미지 주소까지 주면 토큰만 는다."""
    marks = ",".join("?" * len(refs))
    found = dict(conn.execute(f"SELECT id, thumbnail_url FROM posts WHERE id IN ({marks})", [r["id"] for r in refs]).fetchall())
    return [{**r, "thumbnail_url": found.get(r["id"]) or ""} for r in refs]


def get_summary(conn: sqlite3.Connection, post_id: int) -> str | None:
    row = conn.execute("SELECT ai_summary FROM posts WHERE id = ?", (post_id,)).fetchone()
    return row["ai_summary"] if row else None


# ---------------------------------------------------------------- 쓰기

def save_summary(conn: sqlite3.Connection, post_id: int, summary: str) -> None:
    """AI 요약을 저장한다. 이미 있으면 새 요약으로 바꾼다. 목록·배너·상세가 모두 이 값을 보여 준다."""
    with conn:
        conn.execute("UPDATE posts SET ai_summary = ? WHERE id = ?", (summary, post_id))


def create_post(conn: sqlite3.Connection, data: dict, created_at: str | None = None, likes: int = 0) -> int:
    """글 저장. 글과 태그 연결을 한 트랜잭션으로 묶어, 중간에 실패하면 반쪽짜리 글이 남지 않게 한다.

    created_at·likes는 seed 적재 전용(여러 주에 걸친 작성일, 서로 다른 좋아요 수).
    화면 API는 이 두 값을 넘기지 않는다 → 요청 본문에 likes를 넣어도 무시된다.
    """
    clean = validate_post(data)
    with conn:  # with 블록이 끝나면 commit, 예외가 나면 rollback
        cols = "title, body, author, link_url, thumbnail_url, likes"
        values = [clean["title"], clean["body"], clean["author"], clean["link_url"],
                  clean["thumbnail_url"] or None, max(int(likes), 0)]
        if created_at:
            cols += ", created_at"
            values.append(created_at)
        cur = conn.execute(f"INSERT INTO posts ({cols}) VALUES ({','.join('?' * len(values))})", values)
        post_id = cur.lastrowid
        for position, name in enumerate(clean["tags"]):
            # 이미 있는 태그면(대소문자 무시) 새로 만들지 않고 그 id를 쓴다.
            conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
            tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]
            conn.execute(
                "INSERT OR IGNORE INTO post_tags (post_id, tag_id, position) VALUES (?, ?, ?)",
                (post_id, tag_id, position),
            )
    return post_id


def add_comment(conn: sqlite3.Connection, post_id: int, data: dict, created_at: str | None = None) -> dict | None:
    """댓글 저장. 글이 없으면 None. (임베딩 갱신은 app.py가 이어서 한다)"""
    if conn.execute("SELECT 1 FROM posts WHERE id = ?", (post_id,)).fetchone() is None:
        return None
    clean = validate_comment(data)
    with conn:
        if created_at:
            cur = conn.execute(
                "INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                (post_id, clean["author"], clean["body"], created_at),
            )
        else:
            cur = conn.execute(
                "INSERT INTO comments (post_id, author, body) VALUES (?, ?, ?)",
                (post_id, clean["author"], clean["body"]),
            )
    row = conn.execute("SELECT id, author, body, created_at FROM comments WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def change_likes(conn: sqlite3.Connection, post_id: int, delta: int) -> int | None:
    """좋아요 +1 / -1. 새 좋아요 수를 돌려준다. 글이 없으면 None.

    '읽고 → 더해서 → 쓰기'를 파이썬에서 하면 동시에 누른 두 요청 중 하나가 사라질 수 있다.
    그래서 UPDATE 한 문장 안에서 DB가 직접 더하게 한다. MAX(..., 0)으로 음수도 막는다.
    중복 좋아요 방지는 회원가입이 없어서 브라우저(localStorage)가 맡는다.
    """
    with conn:
        cur = conn.execute("UPDATE posts SET likes = MAX(likes + ?, 0) WHERE id = ?", (delta, post_id))
    if cur.rowcount == 0:
        return None
    return conn.execute("SELECT likes FROM posts WHERE id = ?", (post_id,)).fetchone()[0]
