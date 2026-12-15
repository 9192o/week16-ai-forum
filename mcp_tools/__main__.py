"""`python -m mcp_tools`: 실제 게시판 DB로 tool을 호출해 요청과 응답을 보여 준다.

과제 8장은 MCP 클라이언트에 연결하지 않아도 되지만, tool 요청과 응답을 확인할 수 있어야 한다고 한다.
성공과 실패를 함께 보여 준다. 여기서 부른 것도 tool_logs에 남는다.
"""
import json
from contextlib import closing

import db
from mcp_tools import tools

EXAMPLES = [
    ("search_posts", {"query": "React", "limit": 2}),
    ("get_post", {"post_id": 1}),
    ("get_post", {"post_id": "1"}),       # 숫자를 문자열로 보냄
    ("get_post", {"post_id": 9999}),      # 없는 글
    ("search_posts", {"keyword": "React", "date_from": "12월 1일"}),  # 없는 인자 + 잘못된 날짜
    ("delete_post", {"post_id": 1}),      # 없는 tool
]


def short(value, limit: int = 700) -> str:
    text = json.dumps(value, ensure_ascii=False, indent=2)
    return text if len(text) <= limit else text[:limit] + "\n  … (줄임)"


if __name__ == "__main__":
    with closing(db.connect()) as conn:
        db.init_schema(conn)
        last_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM tool_logs").fetchone()[0]

    print("등록된 tool:", ", ".join(t["name"] for t in tools.list_tools()))
    for name, args in EXAMPLES:
        print(f"\n요청  {name} {json.dumps(args, ensure_ascii=False)}")
        print("응답 ", short(tools.call(name, args)))

    print("\n호출 로그 (tool_logs)")
    with closing(db.connect()) as conn:
        for r in conn.execute("SELECT id, tool, status, duration_ms, error FROM tool_logs WHERE id > ? ORDER BY id", (last_id,)):
            print(f"  #{r['id']} {r['tool']} | {r['status']} | {r['duration_ms']}ms | {r['error'] or '-'}")
