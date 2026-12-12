from collections import defaultdict
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query

from ..db import connect_db
from ..schemas import Comment, PostDetail, PostSummary

router = APIRouter(
    prefix="/api/posts",
    tags=["게시판"],
)


@router.get(
    "",
    summary="게시글 목록 조회 및 검색",
    description=(
        "게시글 요약을 작성 시각이 최신인 순서로 반환합니다. "
        "작성 시각이 같으면 ID가 큰 글이 먼저 나옵니다. "
        "검색어와 태그를 함께 지정하면 두 조건을 모두 만족하는 글을 반환합니다. "
        "인증은 필요하지 않습니다."
    ),
    response_model=list[PostSummary],
    response_description="게시글 요약 배열입니다. 조건에 맞는 글이 없으면 빈 배열을 반환합니다.",
    responses={
        200: {
            "content": {
                "application/json": {
                    "examples": {
                        "posts": {
                            "summary": "게시글이 있는 경우",
                            "value": [
                                {
                                    "id": 42,
                                    "title": "파이썬 리스트에 값을 어떻게 추가하나요?",
                                    "author": "익명",
                                    "tags": ["python"],
                                    "created_at": "2026-12-12T05:00:00",
                                },
                                {
                                    "id": 41,
                                    "title": "실습 코드가 실행되지 않아요",
                                    "author": "익명",
                                    "tags": [],
                                    "created_at": "2026-12-12T05:00:00",
                                },
                            ],
                        },
                        "empty": {"summary": "게시글이 없는 경우", "value": []},
                    },
                },
            },
        },
    },
)
def view_posts(
    q: Annotated[
        str | None,
        Query(description="부분 일치 검색어. 앞뒤 공백을 제거하고 영문 대소문자를 구분하지 않습니다."),
    ] = None,
    scope: Annotated[
        Literal["title", "content", "all"],
        Query(description="검색 범위. title은 제목, content는 본문, all은 제목 또는 본문입니다."),
    ] = "all",
    tag: Annotated[
        str | None,
        Query(description="게시글에 등록된 태그 하나와 정확히 일치해야 합니다."),
    ] = None,
) -> list[PostSummary]:
    keyword = q.strip() if q is not None else ""
    conditions: list[str] = []
    params: list[str] = []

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

    with connect_db() as conn:
        post_rows = conn.execute(
            f"""
            SELECT id, title, author, created_at
            FROM posts
            {where_clause}
            ORDER BY created_at DESC, id DESC
            """,
            params,
        ).fetchall()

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


@router.get(
    "/{post_id}",
    summary="게시글 상세 조회",
    description=(
        "게시글의 본문과 태그, 댓글을 반환합니다. "
        "댓글은 오래된 순서이며 작성 시각이 같으면 ID가 작은 댓글이 먼저 나옵니다. "
        "태그나 댓글이 없으면 해당 필드는 빈 배열입니다. 인증은 필요하지 않습니다."
    ),
    response_model=PostDetail,
    response_description="본문과 댓글을 포함한 게시글 상세입니다.",
    responses={
        200: {
            "content": {
                "application/json": {
                    "example": {
                        "id": 42,
                        "title": "파이썬 리스트에 값을 어떻게 추가하나요?",
                        "author": "익명",
                        "content": "리스트 끝에 값 하나를 추가하려면 어떻게 하나요?",
                        "tags": ["python"],
                        "created_at": "2026-12-12T05:00:00",
                        "comments": [
                            {
                                "id": 7,
                                "post_id": 42,
                                "author": "익명",
                                "content": "리스트의 append 메서드를 사용하면 됩니다.",
                                "created_at": "2026-12-12T05:05:00",
                            },
                        ],
                    },
                },
            },
        },
        404: {
            "description": "해당 ID의 게시글이 없습니다.",
            "content": {
                "application/json": {
                    "example": {"detail": "Post not found"},
                },
            },
        },
    },
)
def view_post_detail(
    post_id: Annotated[int, Path(description="조회할 게시글의 ID", examples=[42])],
) -> PostDetail:
    with connect_db() as conn:
        post_row = conn.execute(
            """
            SELECT id, title, author, content, created_at
            FROM posts
            WHERE id = ?
            """,
            (post_id,),
        ).fetchone()

        if not post_row:
            raise HTTPException(status_code=404, detail="Post not found")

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

    pid, title, author, content, created_at = post_row

    return PostDetail(
        id=pid,
        title=title,
        author=author,
        content=content,
        created_at=created_at,
        tags=[row[0] for row in tag_rows],
        comments=[
            Comment(
                id=cid,
                post_id=c_post_id,
                author=c_author,
                content=c_content,
                created_at=c_created_at,
            )
            for cid, c_post_id, c_author, c_content, c_created_at in comment_rows
        ],
    )
