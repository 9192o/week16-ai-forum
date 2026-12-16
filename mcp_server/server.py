"""게시판 MCP 서버 (과제 8절). stdio로 통신한다.

실행: .venv\\Scripts\\python -m mcp_server.server
확인: .venv\\Scripts\\python -m mcp_server.smoke_test  (클라이언트로 서버를 띄워 tool을 불러 봄)

tool 본체는 tools.py. 여기서는 MCP에 등록하고, 모든 tools/call을 로그로 남긴다.
"""
import json
import sys
import time
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from mcp_server import tools

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "tool_calls.jsonl"


def _short(value, limit=200):
    """로그가 너무 길어지지 않게 긴 문자열은 자른다."""
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"…(+{len(value) - limit}자)"
    if isinstance(value, dict):
        return {k: _short(v, limit) for k, v in value.items()}
    return value


def _write_log(entry: dict):
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


async def log_tool_calls(ctx, call_next):
    """모든 요청을 감싸는 middleware. tools/call만 골라 로그를 남긴다.

    middleware는 인자 검증보다 먼저 돌기 때문에, 타입이 틀려 tool까지 못 간 요청도 기록된다.
    """
    if ctx.method != "tools/call":
        return await call_next(ctx)

    params = ctx.params or {}
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tool": params.get("name"),
        "args": _short(params.get("arguments") or {}),
    }
    start = time.perf_counter()
    try:
        # stdio 서버에서 stdout은 프로토콜 통로다. tool 안의 print(예: ask_llm의 [토큰])가
        # 버퍼에 남았다가 통로에 섞이지 않게, 실행하는 동안 print를 stderr로 보낸다
        with redirect_stdout(sys.stderr):
            result = await call_next(ctx)
    except Exception as e:                       # 프로토콜 수준 오류(예: 인자 형식 자체가 깨짐)
        entry.update(ok=False, error=f"{type(e).__name__}: {e}")
        raise
    else:
        # tool 안에서 난 오류는 예외가 아니라 is_error=True 결과로 돌아온다
        is_error = getattr(result, "is_error", None)
        if is_error is None and isinstance(result, dict):
            is_error = result.get("isError", False)
        entry["ok"] = not is_error
        if is_error:
            content = getattr(result, "content", None) or (result.get("content") if isinstance(result, dict) else [])
            entry["error"] = " ".join(getattr(c, "text", "") or (c.get("text", "") if isinstance(c, dict) else "")
                                      for c in content)
        return result
    finally:
        entry["ms"] = round((time.perf_counter() - start) * 1000)
        _write_log(entry)


mcp = MCPServer(
    name="ai-forum",
    instructions="개발 학습 게시판(AI 게시판 도우미)의 글을 검색·조회하고, 새 글의 중복 여부와 태그를 제안하는 도구들",
    middleware=[log_tool_calls],
    log_level="WARNING",   # 라이브러리 INFO 로그(HF 요청 등)로 stderr가 넘치지 않게
)

# 함수의 타입 힌트와 docstring이 그대로 tool의 입력 스키마와 설명이 된다
mcp.tool()(tools.search_posts)
mcp.tool()(tools.get_post)
mcp.tool()(tools.detect_duplicate)
mcp.tool()(tools.suggest_tags)


if __name__ == "__main__":
    mcp.run()   # 기본 transport = stdio
