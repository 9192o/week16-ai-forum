"""Exercise all MCP tools against the CS1QA seed, index and local models."""

import asyncio
import os
import sys
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.db import connect_db

TITLE = "tuple은 어떻게 list에 append 하나요?"
EXPECTED_TOOLS = {
    "search_posts", "get_post", "suggest_tags", "detect_duplicate",
    "summarize_thread", "create_post_draft",
}


def post_count() -> int:
    with connect_db() as conn:
        return conn.execute("SELECT count(*) FROM posts").fetchone()[0]


async def call(session: ClientSession, name: str, args: dict) -> dict:
    result = await session.call_tool(name, args)
    assert not result.isError and result.structuredContent is not None, (name, result.content)
    return result.structuredContent


async def main() -> None:
    before = post_count()
    config_keys = (
        "FORUM_DATABASE_PATH", "EMBEDDING_MODEL_URL", "EMBEDDING_MODEL_ID", "RAG_MODEL_URL", "RAG_MODEL_ID"
    )
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "app.mcp_server"],
        env={key: os.environ[key] for key in config_keys if key in os.environ},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=90)) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert {tool.name for tool in tools} == EXPECTED_TOOLS
            assert all(tool.annotations.readOnlyHint for tool in tools)

            search = await call(session, "search_posts", {"query": TITLE, "tag": "python"})
            match = next(post for post in search["posts"] if post["id"] == 250)
            post = await call(session, "get_post", {"post_id": match["id"]})
            comments = {comment["id"]: comment["content"] for comment in post["comments"]}
            assert 250 in comments and "append" in comments[250]

            args = {"title": TITLE, "content": "튜플을 리스트에 추가하는 방법이 궁금합니다."}
            suggestions = await call(session, "suggest_tags", args)
            with connect_db() as conn:
                tags = {tag for (tag,) in conn.execute("SELECT DISTINCT tag FROM post_tags")}
            assert "python" in suggestions["tags"] and tags.issuperset(suggestions["tags"])

            duplicate = await call(session, "detect_duplicate", args)
            assert 50 <= duplicate["score"] <= 100
            assert any(
                candidate["post_id"] == post["id"]
                and any(excerpt["comment_id"] == 250 for excerpt in candidate["excerpts"])
                for candidate in duplicate["candidates"]
            )

            summary = await call(session, "summarize_thread", {"post_id": post["id"]})
            assert summary["outcome"] is None and summary["solutions"]
            assert all(
                solution["comment_ids"] == [250] and solution["text"] in comments[250]
                for solution in summary["solutions"]
            )
            draft = await call(session, "create_post_draft", {
                "content": "Python에서 리스트에 튜플 하나를 넣고 싶어요. append를 호출했는데 에러가 발생해요."
            })
            assert "[작성자 입력: 오류 메시지]" in draft["content"]
            assert "python" in draft["tags"] and tags.issuperset(draft["tags"])

    assert post_count() == before
    print(f"MCP smoke passed: 6/6 tools, seed post 250, similarity {duplicate['score']}%, post count {before}.")


if __name__ == "__main__":
    asyncio.run(main())
