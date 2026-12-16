"""MCP 서버 확인 스크립트: 진짜 MCP 클라이언트로 서버를 띄워(stdio) tool 목록을 받고 하나씩 불러 본다.

실행: .venv\\Scripts\\python -m mcp_server.smoke_test
정상 호출과 일부러 틀린 호출(검증 오류)을 같이 보내고, 마지막에 호출 로그를 보여 준다.
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "logs" / "tool_calls.jsonl"

SERVER = StdioServerParameters(
    command=sys.executable,                 # 지금 이 스크립트를 돌리는 .venv의 python
    args=["-m", "mcp_server.server"],
    cwd=str(ROOT),
    env={"TQDM_DISABLE": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1", "TRANSFORMERS_VERBOSITY": "error"},
)

SCENARIO_TITLE = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다."
SCENARIO_BODY = "이 질문을 게시판에 올려도 될까요?"

CALLS = [
    # (tool, 인자, 기대: ok/error)
    ("search_posts", {"query": "문맥 교환 비용", "limit": 3}, "ok"),
    ("search_posts", {"tag": "rag"}, "ok"),                          # 태그는 대소문자 무시
    ("search_posts", {"since": "2026-13-01"}, "error"),               # 없는 날짜
    ("search_posts", {"query": "스레드", "limit": 50}, "error"),       # limit 범위 밖
    ("get_post", {"post_id": 18}, "ok"),
    ("get_post", {"post_id": 9999}, "error"),                        # 없는 글
    ("get_post", {"post_id": "열여덟"}, "error"),                      # 타입이 틀림 → SDK가 스키마로 거름
    ("detect_duplicate", {"title": SCENARIO_TITLE, "body": SCENARIO_BODY}, "ok"),
    ("detect_duplicate", {"title": "   "}, "error"),                 # 빈 제목
    ("suggest_tags", {"title": SCENARIO_TITLE, "body": SCENARIO_BODY}, "ok"),
    ("delete_post", {"post_id": 1}, "error"),                        # 없는 tool
]


def summarize(name: str, data) -> str:
    """결과를 한 줄로 요약."""
    if name == "search_posts":
        return f"{data['count']}개 ({data['order']}): " + ", ".join(
            f"#{p['id']}" + (f"({p['score']})" if "score" in p else "") for p in data["posts"])
    if name == "get_post":
        return f"#{data['id']} {data['title'][:30]} / 태그 {data['tags']} / 댓글 {len(data['comments'])}개"
    if name == "detect_duplicate":
        return f"{data['level']} (top {data['top_score']}, margin {data['margin']}) 후보 {[c['id'] for c in data['candidates']]}"
    if name == "suggest_tags":
        return f"{data['tags']} (기존 {data['existing']}, 새로 {data['new']})"
    return str(data)[:120]


def result_data(result):
    """tool 결과에서 dict를 꺼낸다. 구조화 결과가 있으면 그걸, 없으면 text를 JSON으로."""
    if result.structured_content is not None:
        data = result.structured_content
        return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data
    return json.loads(result.content[0].text)


async def main():
    log_start = LOG_PATH.stat().st_size if LOG_PATH.exists() else 0

    async with Client(SERVER) as client:
        tools = (await client.list_tools()).tools
        print(f"[tool 목록] {len(tools)}개")
        for t in tools:
            args = ", ".join(t.input_schema.get("properties", {}))
            print(f"  - {t.name}({args}): {(t.description or '').splitlines()[0]}")

        print("\n[호출]")
        passed = 0
        for name, args, expect in CALLS:
            result = await client.call_tool(name, args)
            got = "error" if result.is_error else "ok"
            mark = "✅" if got == expect else "❌"
            passed += got == expect
            if result.is_error:
                detail = " ".join(getattr(c, "text", "") for c in result.content)[:150]
            else:
                detail = summarize(name, result_data(result))
            print(f"  {mark} {name}({json.dumps(args, ensure_ascii=False)[:60]}) → {got}: {detail}")
        print(f"\n기대대로 동작 {passed}/{len(CALLS)}")

    if LOG_PATH.exists():
        with LOG_PATH.open(encoding="utf-8") as f:
            f.seek(log_start)
            new_lines = f.read().splitlines()
        print(f"\n[호출 로그] {LOG_PATH.relative_to(ROOT)} 에 {len(new_lines)}줄 추가")
        for line in new_lines[:3]:
            print("  " + line[:160])
        if len(new_lines) > 3:
            print("  …")


if __name__ == "__main__":
    asyncio.run(main())
