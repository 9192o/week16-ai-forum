import asyncio
import json
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app import db


@pytest.fixture
def forum_db(tmp_path, monkeypatch):
    path = tmp_path / "forum.sqlite3"
    monkeypatch.setattr(db, "DATABASE_PATH", path)
    db.init_db()
    with db.connect_db() as conn:
        conn.executemany(
            "INSERT INTO posts VALUES (?, ?, ?, '익명', 'private-hash', ?)",
            [
                (1, "Python 리스트", "append를 어떻게 쓰나요?", "2026-12-01 00:00:00"),
                (2, "Python 반복문", "for 문 질문입니다.", "2026-12-02 23:59:59"),
                (3, "Java 배열", "배열 질문입니다.", "2026-12-02 23:59:59"),
            ],
        )
        conn.executemany("INSERT INTO post_tags VALUES (?, ?)", [(1, "python"), (2, "python"), (3, "java")])
        conn.execute(
            "INSERT INTO comments VALUES (7, 1, '조교', 'append를 사용하세요.', 'private-hash', CURRENT_TIMESTAMP)"
        )
    return path


@asynccontextmanager
async def forum_session(path, logs, **env):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server"],
        cwd=Path(__file__).resolve().parents[1],
        env={"FORUM_DATABASE_PATH": str(path), **env},
    )
    with logs.open("w+", encoding="utf-8") as errors:
        async with stdio_client(params, errlog=errors) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=90)) as session:
                await session.initialize()
                yield session


async def success(session, name, args):
    result = await session.call_tool(name, args)
    assert not result.isError, result.content
    assert json.loads(result.content[0].text) == result.structuredContent
    return result.structuredContent


async def failure(session, name, args, code):
    result = await session.call_tool(name, args)
    assert result.isError
    assert result.structuredContent["code"] == code
    assert result.structuredContent["message"]


def test_read_tools_over_stdio(forum_db, tmp_path):
    logs = tmp_path / "mcp.log"

    async def check():
        async with forum_session(forum_db, logs) as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            assert {"search_posts", "get_post"} <= tools.keys()
            assert all(tool.annotations.readOnlyHint for tool in tools.values())

            newest = await success(session, "search_posts", {})
            assert [post["id"] for post in newest["posts"]] == [3, 2, 1]
            filtered = await success(session, "search_posts", {
                "query": "  PYTHON  ", "tag": "python",
                "start_date": "2026-12-02", "end_date": "2026-12-02", "limit": 1,
            })
            assert [post["id"] for post in filtered["posts"]] == [2]
            assert (await success(session, "search_posts", {"query": "missing"}))["posts"] == []
            post = await success(session, "get_post", {"post_id": 1})
            assert post["comments"][0]["id"] == 7
            assert "private-hash" not in json.dumps(post)
            assert (await success(session, "get_post", {"post_id": 2}))["comments"] == []

            await failure(session, "get_post", {"post_id": 99}, "post_not_found")
            await failure(session, "get_post", {"post_id": "1"}, "invalid_input")
            await failure(session, "get_post", {"post_id": 0}, "invalid_input")
            await failure(session, "search_posts", {"limit": 21}, "invalid_input")
            await failure(session, "search_posts", {"start_date": "2026-02-30"}, "invalid_input")
            await failure(session, "search_posts", {"start_date": "20261201"}, "invalid_input")
            await failure(session, "search_posts", {
                "start_date": "2026-12-02", "end_date": "2026-12-01",
            }, "invalid_input")

    asyncio.run(check())
    entries = [json.loads(line) for line in logs.read_text(encoding="utf-8").splitlines()]
    assert len(entries) == 12
    assert entries[0].keys() == {"tool", "success", "elapsed_ms"}
    assert entries[-1].keys() == {"tool", "success", "elapsed_ms", "code"}
    assert entries[-1]["code"] == "invalid_input"
