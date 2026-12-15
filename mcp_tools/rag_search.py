"""tool: rag_search. 질문과 뜻이 비슷한 글을 찾는다(RAG 검색).

search_posts와 무엇이 다른가:
- search_posts: 글자가 그대로 들어 있는 글. "React"처럼 정확한 낱말에 강하고 빠르다.
- rag_search:  낱말이 달라도 뜻이 비슷한 글. "재고가 마이너스가 되는 문제" → "재고 동시성 처리" 글.

왜 RAG도 tool로 만들었나: Agent가 다른 tool과 똑같이 고르고, 로그·시간 제한·반복 방지도 똑같이 적용된다.
"""
import llm
from mcp_tools.registry import tools
from rag import answer, similarity
from rag.retriever import retrieve


@tools.register(
    name="rag_search",
    description=(
        "질문과 뜻이 비슷한 게시글 내용을 찾는다. 낱말이 정확히 일치하지 않아도 찾으므로, 문제 상황이나 설명으로 물을 때 쓴다"
        "(예: '여러 명이 동시에 예매하면 어떻게 돼?'). insufficient가 true면 관련 글이 없다는 뜻이다."
    ),
    input_schema={
        "type": "object",
        "properties": {"question": {"type": "string", "minLength": 1, "maxLength": 500, "description": "찾을 내용을 담은 문장"}},
        "required": ["question"],
    },
    timeout=20,  # 질문을 임베딩하느라 OpenAI를 한 번 부른다
)
def rag_search(conn, args: dict) -> dict:
    limits = similarity.question_thresholds()
    found = retrieve(conn, llm.embed([args["question"]])[0], min_score=limits.mid)
    return {
        "insufficient": found.insufficient,
        "posts": answer.references(conn, found.posts, limits),
        # 근거가 부족하면 내용은 주지 않는다. 주면 LLM이 관련 없는 글로 억지 답을 만들 수 있다.
        "passages": [] if found.insufficient else [{"post_id": h.post_id, "kind": h.kind, "text": h.text} for h in found.hits],
    }
