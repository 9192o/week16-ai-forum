from collections import defaultdict
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path
from pydantic import BaseModel, Field

from .db import Comment, PostDetail, PostSummary, connect_db

app = FastAPI(title="AI Forum API")


class HealthResponse(BaseModel):
    status: Literal["ok"] = Field(
        description="SQLite 연결 및 조회 성공",
        examples=["ok"],
    )


@app.get(
    "/api/health",
    tags=["시스템"],
    summary="API 및 SQLite 상태 확인",
    description=(
        "SQLite에 연결해 `SELECT sqlite_version()`을 실행합니다. "
        "요청 파라미터와 인증은 필요하지 않습니다. "
        "이 검사로 게시판 테이블이나 시드 데이터의 상태까지 확인할 수는 없습니다."
    ),
    response_model=HealthResponse,
    response_description="API가 응답하고 SQLite 연결 및 조회가 성공했습니다.",
    responses={
        500: {
            "description": "SQLite 연결 또는 조회 중 서버 오류가 발생했습니다.",
            "content": {
                "text/plain": {
                    "schema": {"type": "string"},
                    "example": "Internal Server Error",
                },
            },
        },
    },
)
def health() -> dict[str, str]:
    with connect_db() as conn:
        conn.execute("SELECT sqlite_version()").fetchone()
    return {"status": "ok"}


@app.get(
    "/api/posts",
    tags=["게시판"],
    summary="게시글 목록 조회",
    description=(
        "게시글 요약을 작성 시각이 최신인 순서로 반환합니다. "
        "작성 시각이 같으면 ID가 큰 글이 먼저 나옵니다. "
        "요청 파라미터와 인증은 필요하지 않습니다."
    ),
    response_model=list[PostSummary],
    response_description="게시글 요약 배열입니다. 게시글이 없으면 빈 배열을 반환합니다.",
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
def view_posts() -> list[PostSummary]:
    with connect_db() as conn:
        post_rows = conn.execute(
            """
            SELECT id, title, author, created_at
            FROM posts
            ORDER BY created_at DESC, id DESC
            """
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
    for post_id, tag in tag_rows:
        tags_by_post[post_id].append(tag)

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


@app.get(
    "/api/posts/{post_id}",
    tags=["게시판"],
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
