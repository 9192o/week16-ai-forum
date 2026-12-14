from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pydantic.json_schema import SkipJsonSchema

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]


class HealthResponse(BaseModel):
    status: Literal["ok"] = Field(
        description="SQLite 연결 및 조회 성공",
        examples=["ok"],
    )


class RequestValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class RequestValidationResponse(BaseModel):
    detail: list[RequestValidationIssue]


class CommentDetail(BaseModel):
    id: int
    post_id: int
    author: str
    content: str
    created_at: datetime


class CommentCreate(BaseModel):
    author: NonBlank = Field(description="댓글에 표시할 작성자 이름")
    password: NonBlank = Field(
        description="이 댓글을 수정하거나 삭제할 때 사용할 비밀번호",
        repr=False,
        json_schema_extra={"writeOnly": True},
    )
    content: NonBlank = Field(description="댓글 본문")


class CommentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: NonBlank = Field(description="새 댓글 본문")


class PostCreate(BaseModel):
    title: NonBlank = Field(description="게시글 제목")
    content: NonBlank = Field(description="게시글 본문")
    tags: list[str] = Field(
        description="태그 목록. 태그 없이 작성하려면 빈 배열을 보냅니다."
    )
    author: NonBlank = Field(description="게시글에 표시할 작성자 이름")
    password: NonBlank = Field(
        description="이 글을 수정하거나 삭제할 때 사용할 비밀번호",
        repr=False,
        json_schema_extra={"writeOnly": True},
    )


class PostUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})

    title: NonBlank | SkipJsonSchema[None] = Field(
        default_factory=lambda: None, description="새 제목"
    )
    content: NonBlank | SkipJsonSchema[None] = Field(
        default_factory=lambda: None, description="새 본문"
    )
    tags: list[str] | SkipJsonSchema[None] = Field(
        default_factory=lambda: None,
        description="교체할 태그 목록. 빈 배열은 전체 제거입니다.",
    )

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        changes = self.model_dump(exclude_unset=True)

        if not changes:
            raise ValueError("수정할 필드를 하나 이상 보내야 합니다.")
        if any(value is None for value in changes.values()):
            raise ValueError("수정할 필드에 null을 보낼 수 없습니다.")
        return self


class PostSummary(BaseModel):
    id: int
    title: str
    author: str
    tags: list[str]
    created_at: datetime


class PostDetail(PostSummary):
    content: str
    comments: list[CommentDetail]
