from sqlite3 import Connection
from typing import Literal


def list_post_rows(
    conn: Connection,
    *,
    q: str | None = None,
    scope: Literal["title", "content", "all"] = "all",
    tag: str | None = None,
    limit: int = -1,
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
