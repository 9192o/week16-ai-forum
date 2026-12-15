"""tool: get_post. 게시글 하나의 본문과 댓글을 가져온다."""
import board
from mcp_tools.registry import ToolError, tools


@tools.register(
    name="get_post",
    description="게시글 ID로 글 하나의 본문, 태그, 링크, 댓글을 모두 가져온다. ID를 모르면 먼저 search_posts로 찾는다.",
    input_schema={
        "type": "object",
        "properties": {"post_id": {"type": "integer", "minimum": 1, "description": "게시글 ID"}},
        "required": ["post_id"],
    },
)
def get_post(conn, args: dict) -> dict:
    post = board.get_post(conn, args["post_id"])
    if post is None:
        # 빈 값을 성공으로 돌려주면 LLM이 내용을 지어낼 수 있다. 실패라고 분명히 알린다.
        raise ToolError("not_found", f"{args['post_id']}번 게시글이 없어요")
    post.pop("thumbnail_url")  # 답변에 쓸 일이 없는 값은 LLM에게 보내지 않는다
    return post
