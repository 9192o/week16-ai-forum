from collections import defaultdict
from datetime import date
from sqlite3 import Connection
from typing import Literal

from ..db import connect_db
from ..schemas import CommentDetail, PostDetail, PostSummary


def list_post_rows(
    conn: Connection,
    *,
    q: str | None = None,
    scope: Literal["title", "content", "all"] = "all",
    tag: str | None = None,
    limit: int = -1,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[tuple[int, str, str, str]]:
    keyword = q.strip() if q is not None else ""
    conditions: list[str] = []
    params: list[str | int] = []

    if keyword:
        if scope == "title":
            conditions.append("instr(lower(title), lower(?)) > 0")
            params.append(keyword)
        elif scope == "content":
            conditions.append("instr(lower(content), lower(?)) > 0")
            params.append(keyword)
        else:
            conditions.append(
                "(instr(lower(title), lower(?)) > 0 "
                "OR instr(lower(content), lower(?)) > 0)"
            )
            params.extend((keyword, keyword))

    if tag is not None:
        conditions.append(
            """
            EXISTS (
                SELECT 1
                FROM post_tags
                WHERE post_tags.post_id = posts.id
                  AND post_tags.tag = ?
            )
            """
        )
        params.append(tag)

    if start_date is not None:
        conditions.append("date(created_at) >= ?")
        params.append(start_date.isoformat())
    if end_date is not None:
        conditions.append("date(created_at) <= ?")
        params.append(end_date.isoformat())

    where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""
    return conn.execute(
        f"""
        SELECT id, title, author, created_at
        FROM posts
        {where_clause}
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (*params, limit),
    ).fetchall()


def list_posts(
    *,
    q: str | None = None,
    scope: Literal["title", "content", "all"] = "all",
    tag: str | None = None,
    limit: int = -1,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[PostSummary]:
    with connect_db() as conn:
        conn.execute("BEGIN")
        post_rows = list_post_rows(
            conn, q=q, scope=scope, tag=tag, limit=limit,
            start_date=start_date, end_date=end_date,
        )

        if not post_rows:
            return []

        tag_rows = conn.execute(
            """
            SELECT post_id, tag
            FROM post_tags
            ORDER BY post_id, tag
            """
        ).fetchall()

    tags_by_post: dict[int, list[str]] = defaultdict(list)
    for post_id, post_tag in tag_rows:
        tags_by_post[post_id].append(post_tag)

    return [
        PostSummary(
            id=post_id,
            title=title,
            author=author,
            created_at=created_at,
            tags=tags_by_post[post_id],
        )
        for post_id, title, author, created_at in post_rows
    ]


def load_post_detail(conn: Connection, post_id: int) -> PostDetail | None:
    post_row = conn.execute(
        """
        SELECT id, title, author, content, created_at
        FROM posts
        WHERE id = ?
        """,
        (post_id,),
    ).fetchone()

    if post_row is None:
        return None

    tag_rows = conn.execute(
        """
        SELECT tag
        FROM post_tags
        WHERE post_id = ?
        ORDER BY tag
        """,
        (post_id,),
    ).fetchall()

    comment_rows = conn.execute(
        """
        SELECT id, post_id, author, content, created_at
        FROM comments
        WHERE post_id = ?
        ORDER BY created_at ASC, id ASC
        """,
        (post_id,),
    ).fetchall()

    post_id, title, author, content, created_at = post_row

    return PostDetail(
        id=post_id,
        title=title,
        author=author,
        content=content,
        created_at=created_at,
        tags=[row[0] for row in tag_rows],
        comments=[
            CommentDetail(
                id=comment_id,
                post_id=comment_post_id,
                author=comment_author,
                content=comment_content,
                created_at=comment_created_at,
            )
            for (
                comment_id,
                comment_post_id,
                comment_author,
                comment_content,
                comment_created_at,
            ) in comment_rows
        ],
    )
