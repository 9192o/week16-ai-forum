"""tool: search_posts. 키워드·태그·기간으로 게시글을 찾는다.

검색 자체는 board.search_posts가 한다. 검색 화면과 Agent가 같은 함수를 써서 결과가 서로 다르지 않다.
"""
import board
from mcp_tools.registry import ToolError, tools

DATE = {"type": "string", "format": "date"}


@tools.register(
    name="search_posts",
    # "모든 단어가 들어 있어야" 찾아지므로, LLM이 질문 문장을 통째로 넣지 않게 예시로 알려 준다.
    description=(
        "키워드, 태그, 작성 기간으로 포트폴리오 게시글을 찾는다. 최신 글부터 돌려준다. "
        "query의 단어가 모두 제목·본문·태그 중에 있는 글만 나오므로 핵심 단어만 넣는다"
        "(예: 'React로 만든 프로젝트 찾아줘' → query='React'). "
        "본문 전체와 댓글은 없다. 필요하면 get_post를 쓴다."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "maxLength": 100, "default": "", "description": "핵심 단어. 띄어쓰기로 구분"},
            "tags": {
                "type": "array", "maxItems": board.LIMITS["tags"], "default": [],
                "items": {"type": "string", "minLength": 1, "maxLength": board.LIMITS["tag"]},
                "description": "이 태그를 모두 가진 글만",
            },
            "date_from": {**DATE, "description": "이 날짜부터 (YYYY-MM-DD)"},
            "date_to": {**DATE, "description": "이 날짜까지, 그날 포함 (YYYY-MM-DD)"},
            # 결과를 LLM에게 그대로 넘기므로 개수를 작게 막는다(토큰 비용, 관련 없는 글 섞임).
            "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5, "description": "가져올 글 수"},
        },
    },
)
def search_posts(conn, args: dict) -> dict:
    start, end = args.get("date_from"), args.get("date_to")
    if start and end and start > end:
        # 값 하나만 봐서는 알 수 없는 규칙이라 스키마가 아니라 여기서 검사한다.
        raise ToolError("invalid_input", "시작 날짜가 끝 날짜보다 늦어요", {"date_from": "date_to보다 늦어요"})
    result = board.search_posts(
        conn,
        q=args["query"],
        tags=args["tags"],
        per_page=args["limit"],
        created_from=start,
        # DB에는 '2026-12-14T16:40:00'처럼 시각까지 있다. '2026-12-14'와 문자열로 비교하면
        # 그날 쓴 글이 모두 빠지므로, 하루의 마지막 시각을 붙인다.
        created_to=f"{end}T23:59:59" if end else None,
    )
    return {
        "total": result["total"],  # limit 때문에 다 못 보여 줘도 "모두 몇 개"인지 답할 수 있게
        "posts": [
            {
                "id": p["id"],
                "title": p["title"],
                "author": p["author"],
                "tags": p["tags"],
                "summary": p["ai_summary"] or p["excerpt"],
                "created_at": p["created_at"],
            }
            for p in result["posts"]
        ],
    }
