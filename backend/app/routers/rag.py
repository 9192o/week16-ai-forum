from fastapi import APIRouter

from ..rag_search import search_with_fallback
from ..schemas import RequestValidationResponse, SearchRequest, SearchResponse

router = APIRouter(
    prefix="/api/rag",
    tags=["RAG"],
)

SEARCH_RESPONSE_EXAMPLES = {
    "semantic": {
        "summary": "의미 검색 · 본문과 댓글 발췌",
        "value": {
            "mode": "semantic",
            "fallback_reason": None,
            "results": [
                {
                    "post_id": 42,
                    "post_title": "리스트 끝에 값을 추가하는 방법",
                    "excerpts": [
                        {
                            "post_id": 42,
                            "post_title": "리스트 끝에 값을 추가하는 방법",
                            "comment_id": None,
                            "excerpt": "리스트 끝에 원소 하나를 추가하고 싶어요.",
                        },
                        {
                            "post_id": 42,
                            "post_title": "리스트 끝에 값을 추가하는 방법",
                            "comment_id": 17,
                            "excerpt": "`list.append(value)`를 사용하세요.",
                        },
                    ],
                },
            ],
        },
    },
    "semantic_empty": {
        "summary": "의미 검색 · 기준을 통과한 글 없음",
        "value": {"mode": "semantic", "fallback_reason": None, "results": []},
    },
    "index_preparing": {
        "summary": "키워드 검색 · 초기 인덱스 준비 중",
        "value": {
            "mode": "keyword",
            "fallback_reason": "index_preparing",
            "results": [
                {"post_id": 42, "post_title": "list.append 사용법", "excerpts": []},
            ],
        },
    },
    "model_unavailable": {
        "summary": "키워드 검색 · 임베딩 서버 연결 실패",
        "value": {"mode": "keyword", "fallback_reason": "model_unavailable", "results": []},
    },
    "model_timeout": {
        "summary": "키워드 검색 · 임베딩 응답 시간 초과",
        "value": {"mode": "keyword", "fallback_reason": "model_timeout", "results": []},
    },
}


@router.post(
    "/search",
    summary="유사 게시글 검색",
    description=(
        "검색어 앞뒤의 공백을 제거한 뒤 1~1,000자인지 검사합니다. "
        "의미 검색은 게시글·댓글 청크를 비교해 서로 다른 글을 최대 5개 반환합니다. "
        "각 글에는 본문과 댓글의 최상위 발췌를 각각 하나까지 담습니다. "
        "인덱스 준비 중, 임베딩 서버 연결 실패, 응답 시간 초과에는 "
        "제목·본문 키워드 검색으로 전환하고 HTTP 200과 전환 사유를 반환합니다. "
        "선택한 검색 방식에서 일치하는 글이 없으면 결과는 빈 배열입니다."
    ),
    response_description="검색 방식, 키워드 전환 사유 및 게시글 카드 목록",
    responses={
        422: {
            "model": RequestValidationResponse,
            "description": "검색어 입력 오류",
            "content": {
                "application/json": {
                    "examples": {
                        "blank": {
                            "summary": "공백 제거 후 빈 검색어",
                            "value": {
                                "detail": [
                                    {
                                        "loc": ["body", "query"],
                                        "msg": "String should have at least 1 character",
                                        "type": "string_too_short",
                                    },
                                ],
                            },
                        },
                        "too_long": {
                            "summary": "검색어가 1,000자를 초과함",
                            "value": {
                                "detail": [
                                    {
                                        "loc": ["body", "query"],
                                        "msg": "String should have at most 1000 characters",
                                        "type": "string_too_long",
                                    },
                                ],
                            },
                        },
                    },
                },
            },
        },
    },
)
def search(payload: SearchRequest) -> SearchResponse:
    return search_with_fallback(payload.query)
