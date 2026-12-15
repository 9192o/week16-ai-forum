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


class SourceExcerpt(BaseModel):
    post_id: int
    post_title: str
    comment_id: int | None = Field(
        description="게시글 본문이면 null, 댓글이면 해당 댓글 ID"
    )
    excerpt: str = Field(description="해당 게시글 또는 댓글의 원문에서 잘라 낸 텍스트")


class SearchResultCard(BaseModel):
    post_id: int
    post_title: str
    excerpts: list[SourceExcerpt] = Field(
        description="의미 검색은 본문·댓글 발췌를 각각 최대 하나 포함합니다. "
        "키워드가 제목에만 일치하면 빈 배열입니다."
    )


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ] = Field(
        description="앞뒤 공백을 제외한 검색어 1~1,000자",
        examples=["파이썬 리스트 끝에 원소 하나를 추가하려면 어떻게 하나요?"],
    )


class SearchResponse(BaseModel):
    mode: Literal["semantic", "keyword"] = Field(description="실제로 실행된 검색 방식")
    fallback_reason: (
        Literal["index_preparing", "model_unavailable", "model_timeout"] | None
    ) = Field(description="키워드 전환 사유. 의미 검색이면 null입니다.")
    results: list[SearchResultCard] = Field(
        description="최대 5개의 게시글 카드. 일치하는 글이 없으면 빈 배열입니다."
    )


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ] = Field(
        description="앞뒤 공백을 제외한 질문 1~4,000자",
        examples=["tuple은 어떻게 list에 append 하나요?"],
    )


AnswerKind = Literal["explanation", "cause", "solution", "code_example"]
AnswerStatus = Literal["answered", "partial", "insufficient_evidence"]


class AnswerItem(BaseModel):
    kind: AnswerKind = Field(
        description="설명(explanation), 원인(cause), 해결(solution), 코드 예시(code_example)"
    )
    text: NonBlank = Field(description="게시판 근거에 기반한 한국어 답변 항목")
    excerpts: list[SourceExcerpt] = Field(
        min_length=1, description="원문에서 확인한 인용"
    )


class AskResponse(BaseModel):
    status: AnswerStatus = Field(
        description="답변(answered), 부분 답변(partial), 근거 부족(insufficient_evidence)"
    )
    items: list[AnswerItem] = Field(
        description="원문 인용이 확인된 답변 항목. 근거 부족이면 빈 배열."
    )
    message: str | None = Field(
        description="답하지 못한 부분이나 근거 부족 안내. 안내가 없으면 null"
    )


class RagErrorDetail(BaseModel):
    code: Literal[
        "index_preparing", "model_unavailable", "model_bad_response", "model_timeout"
    ] = Field(
        description="클라이언트가 준비 중, 모델 연결 실패, 잘못된 모델 응답, 시간 초과를 구분하는 코드"
    )
    message: str = Field(description="사용자에게 표시할 한국어 안내")


class RagErrorResponse(BaseModel):
    detail: RagErrorDetail
