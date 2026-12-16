from sqlite3 import Connection, Row

from fastapi import APIRouter, HTTPException, Response, status

from ..db import connect_db
from ..forum.passwords import hash_password
from ..rag.index import enqueue_index_job
from ..schemas import (
    CommentCreate,
    CommentDetail,
    CommentUpdate,
    RequestValidationResponse,
)
from ._resource_password import ResourcePasswordHeader, require_resource_password

router = APIRouter(
    prefix="/api/posts/{post_id}/comments",
    tags=["댓글"],
    responses={
        422: {"model": RequestValidationResponse, "description": "요청 형식 오류"},
    },
)

COMMENT_WRITE_ERRORS = {
    403: {"description": "비밀번호 헤더가 없거나 비밀번호가 올바르지 않습니다."},
    404: {"description": "해당 게시글에 속한 댓글을 찾을 수 없습니다."},
}


@router.post(
    "",
    summary="댓글 작성",
    status_code=status.HTTP_201_CREATED,
    response_description="작성한 댓글",
    responses={404: {"description": "해당 ID의 게시글이 없습니다."}},
)
def create_comment(post_id: int, payload: CommentCreate) -> CommentDetail:
    password_hash = hash_password(payload.password)

    with connect_db() as conn:
        conn.row_factory = Row
        comment_row = conn.execute(
            """
            INSERT INTO comments (post_id, author, content, password_hash)
            SELECT id, ?, ?, ? FROM posts WHERE id = ?
            RETURNING id, post_id, author, content, created_at
            """,
            (payload.author, payload.content, password_hash, post_id),
        ).fetchone()
        if comment_row is None:
            raise HTTPException(status_code=404, detail="Post not found")

        enqueue_index_job(conn, post_id)
        return CommentDetail(**comment_row)


@router.patch(
    "/{comment_id}",
    summary="댓글 본문 수정",
    response_description="수정한 댓글",
    responses=COMMENT_WRITE_ERRORS,
)
def patch_comment(
    post_id: int,
    comment_id: int,
    payload: CommentUpdate,
    resource_password: ResourcePasswordHeader = None,
) -> CommentDetail:
    with connect_db(begin_immediate=True) as conn:
        _require_comment_password(conn, post_id, comment_id, resource_password)

        conn.row_factory = Row
        comment_row = conn.execute(
            """
            UPDATE comments SET content = ?
            WHERE id = ? AND post_id = ?
            RETURNING id, post_id, author, content, created_at
            """,
            (payload.content, comment_id, post_id),
        ).fetchone()

        enqueue_index_job(conn, post_id)
        return CommentDetail(**comment_row)


@router.delete(
    "/{comment_id}",
    summary="댓글 삭제",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_description="댓글 삭제 성공. 응답 본문은 비어 있습니다.",
    responses=COMMENT_WRITE_ERRORS,
)
def delete_comment(
    post_id: int,
    comment_id: int,
    resource_password: ResourcePasswordHeader = None,
) -> None:
    with connect_db(begin_immediate=True) as conn:
        _require_comment_password(conn, post_id, comment_id, resource_password)
        conn.execute(
            "DELETE FROM comments WHERE id = ? AND post_id = ?",
            (comment_id, post_id),
        )
        enqueue_index_job(conn, post_id)


def _require_comment_password(
    conn: Connection,
    post_id: int,
    comment_id: int,
    encoded_password: str | None,
) -> None:
    credential_row = conn.execute(
        "SELECT password_hash FROM comments WHERE id = ? AND post_id = ?",
        (comment_id, post_id),
    ).fetchone()
    if credential_row is None:
        raise HTTPException(status_code=404, detail="Comment not found")

    (stored_password_hash,) = credential_row
    require_resource_password(encoded_password, stored_password_hash)
