import hashlib
import hmac
import secrets
from collections import defaultdict
from sqlite3 import Connection
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Body, Header, HTTPException, Path, Query, status

from ..db import connect_db
from ..schemas import (
    Comment,
    PostCreate,
    PostDetail,
    PostSummary,
    PostUpdate,
    RequestValidationResponse,
)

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
        Query(
            description="부분 일치 검색어. 앞뒤 공백을 제거하고 영문 대소문자를 구분하지 않습니다."
        ),
    ] = None,
    scope: Annotated[
        Literal["title", "content", "all"],
        Query(
            description="검색 범위. title은 제목, content는 본문, all은 제목 또는 본문입니다."
        ),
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
        return _load_post_detail(conn, post_id)


def _load_post_detail(conn: Connection, post_id: int) -> PostDetail:
    post_row = conn.execute(
        """
        SELECT id, title, author, content, created_at
        FROM posts
        WHERE id = ?
        """,
        (post_id,),
    ).fetchone()

    if post_row is None:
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


@router.post(
    "",
    summary="게시글 작성",
    description=(
        "회원가입이나 로그인 없이 게시글을 작성합니다. "
        "제목, 본문, 작성자, 비밀번호에는 공백이 아닌 문자가 하나 이상 있어야 합니다. "
        "태그는 앞뒤 공백을 제거한 뒤 빈 값과 중복을 빼고 정렬합니다. "
        "비밀번호는 해시로 저장되며 응답에 포함되지 않습니다."
    ),
    response_model=PostDetail,
    response_description="작성한 게시글의 상세입니다. 새 글의 댓글 목록은 빈 배열입니다.",
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {
            "content": {
                "application/json": {
                    "example": {
                        "id": 42,
                        "title": "파이썬 리스트에 값을 어떻게 추가하나요?",
                        "content": "리스트 끝에 값 하나를 추가하려면 어떻게 하나요?",
                        "author": "익명",
                        "tags": ["list", "python"],
                        "created_at": "2026-12-12T05:00:00",
                        "comments": [],
                    },
                },
            },
        },
        422: {
            "model": RequestValidationResponse,
            "description": "필수 필드가 누락됐거나 입력이 올바르지 않습니다.",
            "content": {
                "application/json": {
                    "example": {
                        "detail": [
                            {
                                "loc": ["body", "title"],
                                "msg": "Field required",
                                "type": "missing",
                            },
                        ],
                    },
                },
            },
        },
    },
)
def create_post(
    payload: Annotated[
        PostCreate,
        Body(
            openapi_examples={
                "post": {
                    "summary": "태그가 있는 게시글 작성",
                    "value": {
                        "title": "파이썬 리스트에 값을 어떻게 추가하나요?",
                        "content": "리스트 끝에 값 하나를 추가하려면 어떻게 하나요?",
                        "author": "익명",
                        "password": "example-password",
                        "tags": ["python", "list"],
                    },
                },
            },
        ),
    ],
) -> PostDetail:
    password_hash = hash_password(payload.password)
    unique_tags = _normalize_tags(payload.tags)

    with connect_db() as conn:
        (post_id,) = conn.execute(
            """
            INSERT INTO posts (title, content, author, password_hash)
            VALUES (?, ?, ?, ?)
            RETURNING id
            """,
            (
                payload.title,
                payload.content,
                payload.author,
                password_hash,
            ),
        ).fetchone()

        if unique_tags:
            conn.executemany(
                "INSERT INTO post_tags (post_id, tag) VALUES (?, ?)",
                [(post_id, tag) for tag in unique_tags],
            )

        return _load_post_detail(conn, post_id)


@router.patch(
    "/{post_id}",
    summary="게시글 수정",
    description=(
        "제목, 본문, 태그 중 보낸 필드만 수정합니다. "
        "제목과 본문은 공백이 아닌 문자를 포함해야 하며 수정할 필드를 하나 이상 보내야 합니다. "
        "태그를 생략하면 유지하고, 빈 배열을 보내면 모두 제거합니다. "
        "작성자와 비밀번호는 최초 값을 유지합니다."
    ),
    response_model=PostDetail,
    response_description="수정된 게시글 상세입니다. 기존 댓글도 함께 반환합니다.",
    responses={
        200: {
            "content": {
                "application/json": {
                    "example": {
                        "id": 42,
                        "title": "파이썬 리스트 끝에 값을 추가하는 방법",
                        "content": "리스트 끝에 값 하나를 추가하려면 어떻게 하나요?",
                        "author": "익명",
                        "tags": ["list", "python"],
                        "created_at": "2026-12-12T05:00:00",
                        "comments": [],
                    },
                },
            },
        },
        403: {
            "description": "비밀번호 헤더가 없거나 비밀번호가 올바르지 않습니다.",
            "content": {
                "application/json": {"example": {"detail": "Invalid password"}},
            },
        },
        404: {
            "description": "해당 ID의 게시글이 없습니다.",
            "content": {
                "application/json": {"example": {"detail": "Post not found"}},
            },
        },
        422: {
            "model": RequestValidationResponse,
            "description": (
                "게시글 ID가 정수가 아니거나 수정 요청 형식이 올바르지 않습니다. "
                "빈 요청, null 값, 수정 대상이 아닌 필드는 허용하지 않습니다."
            ),
            "content": {
                "application/json": {
                    "example": {
                        "detail": [
                            {
                                "loc": ["body"],
                                "msg": "Value error, 수정할 필드를 하나 이상 보내야 합니다.",
                                "type": "value_error",
                            },
                        ],
                    },
                },
            },
        },
    },
)
def patch_post(
    post_id: Annotated[int, Path(description="수정할 게시글의 ID", examples=[42])],
    payload: Annotated[
        PostUpdate,
        Body(
            openapi_examples={
                "title": {
                    "summary": "제목만 수정",
                    "value": {"title": "파이썬 리스트 끝에 값을 추가하는 방법"},
                },
                "content_and_tags": {
                    "summary": "본문 수정 및 태그 교체",
                    "value": {
                        "content": "리스트 끝에 여러 값을 추가하는 방법이 궁금합니다.",
                        "tags": ["python", "list", "extend"],
                    },
                },
                "clear_tags": {
                    "summary": "태그 모두 제거",
                    "value": {"tags": []},
                },
            },
        ),
    ],
    resource_password: Annotated[
        str | None,
        Header(
            alias="Resource-Password",
            description=(
                "작성할 때 설정한 비밀번호를 UTF-8로 퍼센트 인코딩한 값입니다. "
                "예를 들어 JavaScript에서는 encodeURIComponent를 사용합니다. "
                "존재하는 글을 수정할 때 이 헤더를 생략하면 403을 반환합니다."
            ),
            examples=["example-password"],
        ),
    ] = None,
) -> PostDetail:
    changes = payload.model_dump(exclude_unset=True)

    with connect_db() as conn:
        # Keep another writer from replacing the post after password verification.
        conn.execute("BEGIN IMMEDIATE")
        require_post_password(
            conn=conn,
            post_id=post_id,
            resource_password=resource_password,
        )

        set_clauses: list[str] = []
        params: list[str] = []
        for field in ("title", "content"):
            if field in changes:
                set_clauses.append(f"{field} = ?")
                params.append(changes[field])

        if set_clauses:
            conn.execute(
                f"""
                UPDATE posts
                SET {", ".join(set_clauses)}
                WHERE id = ?
                """,
                (*params, post_id),
            )

        if "tags" in changes:
            unique_tags = _normalize_tags(changes["tags"])

            conn.execute(
                """
                DELETE FROM post_tags
                WHERE post_id = ?
                """,
                (post_id,),
            )
            if unique_tags:
                conn.executemany(
                    """
                    INSERT INTO post_tags (post_id, tag) VALUES (?, ?)
                    """,
                    [(post_id, tag) for tag in unique_tags],
                )

        return _load_post_detail(conn, post_id)


@router.delete(
    "/{post_id}",
    status_code=204,
    description="게시글 삭제",
)
def delete_post(
    post_id: Annotated[int, Path(description="삭제할 게시글의 ID", examples=[42])],
    resource_password: Annotated[
        str | None,
        Header(
            alias="Resource-Password",
            description=(
                "작성할 때 설정한 비밀번호를 UTF-8로 퍼센트 인코딩한 값입니다. "
                "예를 들어 JavaScript에서는 encodeURIComponent를 사용합니다. "
                "존재하는 글을 삭제할 때 이 헤더를 생략하면 403을 반환합니다."
            ),
            examples=["example-password"],
        ),
    ] = None,
) -> None:
    with connect_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        require_post_password(
            conn=conn,
            post_id=post_id,
            resource_password=resource_password,
        )

        conn.execute(
            """
            DELETE FROM posts
            WHERE id = ?
            """,
            (post_id,),
        )


def _normalize_tags(tags: list[str]) -> list[str]:
    return sorted({tag.strip() for tag in tags if tag.strip()})


def _derive_scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _derive_scrypt(
        password=password,
        salt=salt,
    )

    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False

    algorithm, salt_hex, digest_hex = parts
    if algorithm != "scrypt":
        return False

    try:
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except ValueError:
        return False

    if not salt or not expected_digest:
        return False

    actual_digest = _derive_scrypt(
        password=password,
        salt=salt,
    )

    return hmac.compare_digest(actual_digest, expected_digest)


def require_post_password(
    conn: Connection,
    post_id: int,
    resource_password: str | None,
) -> None:
    row = conn.execute(
        """
        SELECT password_hash
        FROM posts
        WHERE id = ?
        """,
        (post_id,),
    ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Post not found")

    if not resource_password:
        raise HTTPException(status_code=403, detail="Invalid password")

    try:
        password = unquote(resource_password, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        raise HTTPException(status_code=403, detail="Invalid password") from None

    if not verify_password(password, row[0]):
        raise HTTPException(status_code=403, detail="Invalid password")
