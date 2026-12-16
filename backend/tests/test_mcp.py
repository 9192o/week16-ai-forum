import asyncio
import json
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from struct import pack

import pytest
import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import APIConnectionError, APITimeoutError

from app import db, mcp_server
from app.mcp import generation as mcp_generation
from app.mcp import retrieval as mcp_retrieval
from app.rag import index as rag_index
from app.rag import search as rag_search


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
            await failure(session, "get_post", {"post_id": 2**63}, "post_not_found")
            await failure(session, "get_post", {"post_id": "1"}, "invalid_input")
            await failure(session, "get_post", {"post_id": 0}, "invalid_input")
            await failure(session, "search_posts", {"limit": 21}, "invalid_input")
            await failure(session, "search_posts", {"start_date": "2026-02-30"}, "invalid_input")
            await failure(session, "search_posts", {"start_date": "20261201"}, "invalid_input")
            await failure(session, "search_posts", {
                "start_date": "2026-12-02", "end_date": "2026-12-01",
            }, "invalid_input")
            await failure(session, "unregistered-user-input", {}, "invalid_input")

    asyncio.run(check())
    entries = [json.loads(line) for line in logs.read_text(encoding="utf-8").splitlines()]
    assert len(entries) == 14
    assert entries[0].keys() == {"tool", "success", "elapsed_ms"}
    assert entries[-1].keys() == {"tool", "success", "elapsed_ms", "code"}
    assert entries[-1]["code"] == "invalid_input"
    assert entries[-1]["tool"] == "<unknown>"


def test_retrieval_fallback_over_stdio(forum_db, tmp_path):
    async def check():
        async with forum_session(forum_db, tmp_path / "mcp.log") as session:
            draft = {"title": "Python 리스트", "content": "  JAVA 코드를 나란히 비교해요.  "}
            tags = await success(session, "suggest_tags", draft)
            assert tags["tags"] == ["python", "java"]
            duplicate = await success(session, "detect_duplicate", draft)
            assert duplicate["score"] is None
            assert [candidate["post_id"] for candidate in duplicate["candidates"]] == [1]
            assert duplicate["candidates"][0]["excerpts"] == []
            assert await success(session, "suggest_tags", {
                "title": "javascript", "content": "등록되지 않은 태그",
            }) == {"tags": []}
            assert await success(session, "detect_duplicate", {
                "title": "no match", "content": "본문",
            }) == {"score": None, "candidates": []}
            await failure(session, "suggest_tags", {"title": "x", "content": "  "}, "invalid_input")
            await failure(session, "detect_duplicate", {"title": "x" * 201, "content": "x"}, "invalid_input")

    asyncio.run(check())


def test_retrieval_reuses_ranked_scores_and_tags(forum_db, monkeypatch):
    with db.connect_db() as conn:
        conn.execute("INSERT INTO rag_index_state VALUES (1, ?, 1)", (rag_index._index_config_key(),))
        conn.executemany(
            "INSERT INTO post_tags VALUES (?, ?)",
            [(1, "list"), (2, "loop"), (3, "array"), (1, "x"), (1, "y")],
        )
        conn.executemany(
            "INSERT INTO rag_chunks (post_id, comment_id, start_offset, end_offset, input_hash, embedding) "
            "VALUES (?, ?, 0, 6, 'test', ?)",
            [
                (1, None, pack("<2f", 0.8, 0.6)),
                (1, 7, pack("<2f", 0.9, 0.43588989)),
                (2, None, pack("<2f", 0.7, 0.71414284)),
                (3, None, pack("<2f", 0.3, 0.9539392)),
            ],
        )
    queries = []

    def embed(query):
        queries.append(query)
        return [1.0, 0.0]

    monkeypatch.setattr(rag_search, "embed_text", embed)
    args = mcp_retrieval.DraftInput(title="초안", content="문" * 4000)
    duplicate = mcp_retrieval.detect_duplicate(args)
    assert len(queries) == 1 and queries[0].endswith("초안\n" + "문" * 997)
    assert duplicate.score == 90
    assert [card.post_id for card in duplicate.candidates] == [1, 2]
    assert [excerpt.comment_id for excerpt in duplicate.candidates[0].excerpts] == [7, None]
    assert mcp_retrieval.suggest_tags(args).tags == ["python", "list", "x"]


@pytest.fixture
def generation_budget(monkeypatch):
    monkeypatch.setattr(mcp_generation, "answer_context_size", lambda: 2048)
    monkeypatch.setattr(mcp_generation, "count_answer_tokens", lambda _: 200)


def test_summary_checks_ids_and_result_quotes(forum_db, generation_budget, monkeypatch):
    payload = {
        "summary": "리스트에 값을 추가하는 질문입니다.",
        "solutions": [{"text": "append를 사용합니다.", "comment_ids": [7]}],
        "outcome": None,
    }

    def generate(_system, prompt, *, schema):
        source = json.loads(prompt)
        assert all(set(comment) == {"id", "content"} for comment in source["comments"])
        return json.dumps(payload)

    monkeypatch.setattr(mcp_generation, "generate_answer", generate)
    post = mcp_server.PostIdInput(post_id=1)
    assert mcp_server.summarize_thread(post).solutions[0].comment_ids == [7]
    assert mcp_server.summarize_thread(post).solutions[0].text == "append를 사용하세요."

    payload["solutions"][0]["comment_ids"] = [999]
    result = asyncio.run(mcp_server.call_tool("summarize_thread", {"post_id": 1}))
    assert result.isError and result.structuredContent["code"] == "invalid_model_output"

    payload["solutions"] = []
    assert mcp_server.summarize_thread(mcp_server.PostIdInput(post_id=2)).solutions == []

    payload["outcome"] = {"text": "append를 사용하세요.", "comment_id": 7}
    assert mcp_server.summarize_thread(post).outcome is None

    quote = "글쓴이입니다. append로 해결했습니다."
    with db.connect_db() as conn:
        conn.execute("UPDATE comments SET content = ? WHERE id = 7", (quote,))
    payload["outcome"]["text"] = quote
    assert mcp_server.summarize_thread(post).outcome.text == quote
    payload["outcome"]["text"] += " 모델이 추가한 내용"
    result = asyncio.run(mcp_server.call_tool("summarize_thread", {"post_id": 1}))
    assert result.isError and result.structuredContent["code"] == "invalid_model_output"


def test_draft_uses_input_tags_and_does_not_save(forum_db, generation_budget, monkeypatch):
    def generate(_system, prompt, *, schema):
        assert json.loads(prompt) == {"title": None, "content": "Python 리스트가 궁금해요."}
        return json.dumps({"title": "리스트 질문", "content": "상황", "missing": ["오류 메시지"]})

    monkeypatch.setattr(mcp_generation, "generate_answer", generate)
    result = asyncio.run(mcp_server.call_tool("create_post_draft", {"content": "Python 리스트가 궁금해요."}))
    assert not result.isError and result.structuredContent["tags"] == ["python"]
    assert "[작성자 입력: 오류 메시지]" in result.structuredContent["content"]
    with db.connect_db() as conn:
        assert conn.execute("SELECT count(*) FROM posts").fetchone() == (3,)


@pytest.mark.parametrize(
    ("problem", "code"),
    [
        ("timeout", "model_timeout"),
        ("offline", "model_unavailable"),
        ("malformed", "invalid_model_output"),
        ("too_long", "context_too_long"),
    ],
)
def test_generation_errors(forum_db, generation_budget, monkeypatch, problem, code):
    request = httpx2.Request("POST", "http://127.0.0.1/v1/chat/completions")

    def generate(*_args, **_kwargs):
        if problem == "timeout":
            raise APITimeoutError(request=request)
        if problem == "offline":
            raise APIConnectionError(request=request)
        assert problem != "too_long"
        return "malformed JSON"

    monkeypatch.setattr(mcp_generation, "generate_answer", generate)
    if problem == "too_long":
        monkeypatch.setattr(mcp_generation, "count_answer_tokens", lambda _: 2000)
    result = asyncio.run(mcp_server.call_tool("create_post_draft", {"content": "본문"}))
    assert result.isError and result.structuredContent["code"] == code
