"""tool: detect_duplicate. 쓰고 있는 글(또는 이미 올라온 글)과 비슷한 기존 글을 찾아 3단계로 판단한다."""
import json

import board
import llm
from mcp_tools.registry import ToolError, tools
from rag import chunker, similarity

VERDICTS = {"high": "중복 가능성 높음", "mid": "유사 프로젝트 있음", "low": "새 프로젝트"}  # 결정사항 4장
MAX_MATCHES = 3


@tools.register(
    name="detect_duplicate",
    description=(
        "글 하나를 기존 게시글 전체와 비교해 가장 비슷한 글과 중복 가능성을 알려 준다. "
        "이미 올라온 글과 비교하려면 post_id만, 새로 쓰는 글이면 title과 body를 넣는다."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "post_id": {"type": "integer", "minimum": 1, "description": "이미 올라온 글의 ID. 자기 자신은 결과에서 빠진다"},
            "title": {"type": "string", "maxLength": board.LIMITS["title"], "default": "", "description": "새 글 제목"},
            "body": {"type": "string", "maxLength": board.LIMITS["body"], "default": "", "description": "새 글 본문"},
            "author": {"type": "string", "maxLength": board.LIMITS["author"], "default": "", "description": "새 글 글쓴이"},
            "tags": {
                "type": "array", "maxItems": board.LIMITS["tags"], "default": [],
                "items": {"type": "string", "minLength": 1, "maxLength": board.LIMITS["tag"]},
                "description": "새 글 태그",
            },
        },
    },
    timeout=20,
)
def detect_duplicate(conn, args: dict) -> dict:
    limits = similarity.post_thresholds()
    post_id = args.get("post_id")
    if post_id:
        target = board.get_post(conn, post_id)
        if target is None:
            raise ToolError("not_found", f"{post_id}번 게시글이 없어요")
        # 이미 만들어 둔 벡터를 다시 쓴다(AI를 부르지 않아 빠르고 공짜).
        mine = [json.loads(r["embedding"]) for r in conn.execute(
            "SELECT embedding FROM chunks WHERE post_id = ? AND kind = 'post' AND embedding IS NOT NULL", (post_id,))]
        if not mine:
            raise ToolError("not_ready", f"{post_id}번 글은 아직 비교할 준비가 안 됐어요")
    else:
        if not args["title"] and not args["body"]:
            raise ToolError("invalid_input", "비교할 글이 비어 있어요. 제목이나 본문을 먼저 써 주세요")
        target = {"id": 0, **{k: args[k] for k in ("title", "body", "author", "tags")}, "comments": []}
        # 기존 글과 똑같은 방법으로 자르고 머리말을 붙인다. 방법이 다르면 같은 글이라도 점수가 낮게 나온다.
        pieces = chunker.split_body(target["body"]) or [""]
        mine = llm.embed([f"{chunker.post_header(target)}\n\n{p}".strip() for p in pieces])

    others: dict[int, list] = {}
    for r in conn.execute("SELECT post_id, embedding FROM chunks WHERE kind = 'post' AND embedding IS NOT NULL"):
        if r["post_id"] != post_id:
            others.setdefault(r["post_id"], []).append(json.loads(r["embedding"]))
    scores = sorted(((similarity.post_similarity(mine, v), pid) for pid, v in others.items()), key=lambda s: (-s[0], s[1]))

    matches = []
    my_tags = {t.lower() for t in target["tags"]}
    for score, pid in scores[:MAX_MATCHES]:
        p = board.get_post(conn, pid)
        matches.append({
            "id": pid, "title": p["title"], "author": p["author"], "created_at": p["created_at"],
            "level": limits.level(score), "score": round(score, 4),
            # 왜 비슷한지 사람에게 설명할 근거. 점수만으로는 "왜?"에 답할 수 없다.
            "shared_tags": [t for t in p["tags"] if t.lower() in my_tags],
            "same_author": bool(target["author"]) and p["author"] == target["author"],
        })
    level = matches[0]["level"] if matches else "low"
    return {"level": level, "verdict": VERDICTS[level], "matches": matches}
