"""RAG API
POST /api/rag/ask    게시판 데이터 기반 질문 답변
"""
import anthropic
from flask import Blueprint, jsonify, request

from rag.qa import answer
from routes.posts import error

bp = Blueprint("rag", __name__, url_prefix="/api/rag")

MAX_QUESTION = 500


@bp.post("/ask")
def ask():
    """{"question": "..."} → {question, answer, sources, insufficient, stage}"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error("JSON 본문이 필요합니다", 400)
    question = str(data.get("question", "")).strip()
    if not question:
        return error("질문을 입력해 주세요", 400)
    if len(question) > MAX_QUESTION:
        return error(f"질문은 {MAX_QUESTION}자 이하로 입력해 주세요", 400)

    try:
        result = answer(question)
    except anthropic.APIError as e:          # 키 오류, 네트워크, 과부하 등 LLM 호출 실패
        print(f"[LLM 오류] {type(e).__name__}: {e}")
        return error("AI 응답을 받지 못했습니다. 잠시 후 다시 시도해 주세요", 502)

    # 근거 부족
    return jsonify({"question": question, **result})