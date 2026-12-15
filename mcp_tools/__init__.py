"""MCP tool: 레지스트리(입력 검증·오류 응답·호출 로그)와 tool 함수들 (5단계).

쓰는 법: from mcp_tools import tools → tools.call("search_posts", {"query": "React"})
"""
from mcp_tools.registry import tools

# 파일을 불러와야 @tools.register가 실행되어 tool이 등록된다. 새 tool을 만들면 여기에 한 줄 추가한다.
from mcp_tools import create_post_draft, detect_duplicate, get_post, rag_search, search_posts, suggest_tags, summarize_post, summarize_thread  # noqa: E402, F401
