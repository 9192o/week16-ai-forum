"""질문 → 검색 → 근거가 있으면 LLM 답변. 참고 게시글은 LLM이 실제로 쓴 글만."""
import json

from db import get_conn
from rag.config import MIN_MARGIN
from rag.llm import ask_llm
from rag.retriever import retrieve

INSUFFICIENT = "게시판에서 이 질문에 답할 근거를 찾지 못했습니다."

SYSTEM = """너는 개발 학습 게시판의 AI 도우미다.
- <posts> 안의 게시글 내용만 근거로 한국어로 답한다. 게시글에 없는 내용은 지어내지 않는다.
- 답에 실제로 쓴 게시글의 id만 used_post_ids에 넣는다. 읽기만 하고 쓰지 않은 글은 넣지 않는다.
- 답변 본문에서 근거를 말할 때는 [#글id] 형식으로 표시한다.
- 게시글들로 질문에 답할 수 없으면 insufficient를 true로 하고, answer에는 무엇이 부족한지 한 문장으로 쓴다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "used_post_ids": {"type": "array", "items": {"type": "integer"}},
        "insufficient": {"type": "boolean"},
    },
    "required": ["answer", "used_post_ids", "insufficient"],
    "additionalProperties": False,
}


def build_context(posts):
    """검색된 글들을 <posts><post id title>…</post></posts> 모양으로."""
    parts = ["<posts>"]
    for p in posts:
        title = p["title"].replace('"', "'")
        parts.append(f'<post id="{p["post_id"]}" title="{title}">')
        for c in p["chunks"]:
            label = "본문" if c["kind"] == "body" else "댓글"
            parts.append(f"[{label}]\n{c['content']}")
        parts.append("</post>")
    parts.append("</posts>")
    return "\n".join(parts)


def answer(question):
    """질문 하나에 대한 답. {answer, sources, insufficient, stage}"""
    with get_conn() as conn, conn.cursor() as cur:
        posts, margin = retrieve(cur, question)

    # 1단계: 무조건 아닌글 거르기(다 관련없어서 점수 다 비슷하게 나온거)
    # 더 정확히는 1등 글이 배경(중앙값)보다 충분히 높지 않으면 관련 글이 없다고 보고 LLM 없이 근거 부족 판단 때리기
    if margin < MIN_MARGIN:
        return {"answer": INSUFFICIENT, "sources": [], "insufficient": True, "stage": "search"}

    # 2단계: 나머지는 비용을 써서 읽어볼 가치가 있음 -> LLM이 글을 읽고 판단
    prompt = f"{build_context(posts)}\n\n질문: {question}"
    data = json.loads(ask_llm(prompt, system=SYSTEM, schema=SCHEMA))

    given = {p["post_id"]: p for p in posts}
    used = [i for i in dict.fromkeys(data["used_post_ids"]) if i in given]
    if data["insufficient"]:
        return {"answer": data["answer"] or INSUFFICIENT, "sources": [], "insufficient": True, "stage": "llm"}
    return {
        "answer": data["answer"],
        "sources": [{"id": i, "title": given[i]["title"]} for i in used],
        "insufficient": False,
        "stage": "llm",
    }


if __name__ == "__main__":
    for q in ["문맥 교환 비용이 왜 커?", "김치찌개 맛있게 끓이는 법", "파이썬 GIL이 뭐야?", "chunk 크기는 어떻게 정해?"]:
        r = answer(q)
        print(f"\n■ {q}  [{r['stage']}] 근거부족={r['insufficient']}")
        print(r["answer"])
        for s in r["sources"]:
            print(f"  - #{s['id']} {s['title']}")