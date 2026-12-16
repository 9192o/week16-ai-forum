import asyncio
import json
import logging
import sys
from datetime import date
from time import perf_counter
from typing import Annotated, Self

from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool, ToolAnnotations
from pydantic import BaseModel, Field, StringConstraints, ValidationError, model_validator

from .db import connect_db
from .mcp.generation import DraftRequest, PostDraft, ThreadSummary, create_post_draft, summarize_post
from .mcp.retrieval import DraftInput, DuplicateResult, TagSuggestions, detect_duplicate, suggest_tags
from .mcp.types import ToolFailure, ToolInput
from .forum.post_queries import list_posts, load_post_detail
from .schemas import PostDetail, PostSummary


DateText = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class SearchPostsInput(ToolInput):
    query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    tag: str | None = None
    start_date: DateText | None = Field(None, description="UTC 시작일. YYYY-MM-DD, 당일 포함")
    end_date: DateText | None = Field(None, description="UTC 종료일. YYYY-MM-DD, 당일 포함")
    limit: int = Field(10, ge=1, le=20)

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        start = date.fromisoformat(self.start_date) if self.start_date is not None else None
        end = date.fromisoformat(self.end_date) if self.end_date is not None else None
        if start is not None and end is not None and start > end:
            raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
        return self


class PostIdInput(ToolInput):
    post_id: int = Field(gt=0)


class PostList(BaseModel):
    posts: list[PostSummary]


def search_posts(args: SearchPostsInput) -> PostList:
    return PostList(
        posts=list_posts(
            q=args.query,
            tag=args.tag,
            limit=args.limit,
            start_date=date.fromisoformat(args.start_date) if args.start_date is not None else None,
            end_date=date.fromisoformat(args.end_date) if args.end_date is not None else None,
        )
    )


def get_post(args: PostIdInput) -> PostDetail:
    if args.post_id > 2**63 - 1:
        raise ToolFailure("post_not_found", "해당 게시글을 찾을 수 없습니다.")
    with connect_db() as conn:
        conn.execute("BEGIN")
        post = load_post_detail(conn, args.post_id)
    if post is None:
        raise ToolFailure("post_not_found", "해당 게시글을 찾을 수 없습니다.")
    return post


def summarize_thread(args: PostIdInput) -> ThreadSummary:
    return summarize_post(get_post(args))


TOOLS = {
    "search_posts": (
        SearchPostsInput, PostList, search_posts,
        "제목과 본문의 키워드, 정확한 태그, UTC 기간으로 최신 게시글을 검색합니다.",
    ),
    "get_post": (
        PostIdInput, PostDetail, get_post,
        "게시글의 본문, 태그, 전체 댓글을 조회합니다.",
    ),
    "summarize_thread": (
        PostIdInput, ThreadSummary, summarize_thread,
        "질문과 댓글을 한국어로 요약하고 해결책별 근거 댓글 ID를 제시합니다.",
    ),
    "suggest_tags": (
        DraftInput, TagSuggestions, suggest_tags,
        "초안에 어울리는 기존 게시판 태그를 최대 세 개 추천합니다.",
    ),
    "detect_duplicate": (
        DraftInput, DuplicateResult, detect_duplicate,
        "초안과 유사한 게시글 최대 다섯 개, 검색 유사도 기반 점수와 원문 발췌를 반환합니다.",
    ),
    "create_post_draft": (
        DraftRequest, PostDraft, create_post_draft,
        "입력을 한국어 게시글 초안으로 정리하고 기존 태그를 추천합니다. 게시판에는 저장하지 않습니다.",
    ),
}

server = Server("ai-forum")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name=name,
            description=description,
            inputSchema=inputs.model_json_schema(),
            outputSchema=output.model_json_schema(mode="serialization"),
            annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False),
        )
        for name, (inputs, output, _, description) in TOOLS.items()
    ]


# Validate here so malformed calls are logged and share the same error format.
@server.call_tool(validate_input=False)
async def call_tool(name: str, arguments: dict) -> CallToolResult:
    started = perf_counter()
    failure = None
    try:
        if name not in TOOLS:
            raise ToolFailure("invalid_input", "등록된 도구 이름을 지정해 주세요.")
        inputs, _, run, _ = TOOLS[name]
        try:
            args = inputs.model_validate(arguments)
        except ValidationError:
            raise ToolFailure("invalid_input", "도구 입력 형식이나 허용 범위를 확인해 주세요.") from None
        result = await asyncio.to_thread(run, args)
        payload = result.model_dump(mode="json")
    except ToolFailure as exc:
        failure = exc
    except Exception:
        failure = ToolFailure("internal_error", "도구 실행 중 오류가 발생했습니다.")

    event = {
        "tool": name if name in TOOLS else "<unknown>",
        "success": failure is None,
        "elapsed_ms": round((perf_counter() - started) * 1_000, 2),
    }
    if failure is not None:
        event["code"] = failure.code
        payload = {"code": failure.code, "message": str(failure)}
    print(json.dumps(event), file=sys.stderr, flush=True)
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        structuredContent=payload,
        isError=failure is not None,
    )


async def main() -> None:
    # The SDK's unknown-tool warning would log the untrusted name before our handler runs.
    logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.ERROR)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
