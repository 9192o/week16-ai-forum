from typing import NoReturn

from fastapi import APIRouter, HTTPException
from openai import APIConnectionError, APIError, APITimeoutError

from ..rag_answer import answer_question
from ..rag_search import IndexNotReadyError, search_with_fallback
from ..schemas import (
    AskRequest, AskResponse, RagErrorResponse, RequestValidationResponse, SearchRequest, SearchResponse,
)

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


ASK_ERRORS = {
    "index_preparing": (503, "검색 데이터를 준비하고 있어요. 잠시 뒤 다시 시도해 주세요."),
    "model_unavailable": (502, "모델 서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요."),
    "model_bad_response": (502, "모델의 응답을 처리할 수 없어요. 잠시 뒤 다시 시도해 주세요."),
    "model_timeout": (504, "질문에 답하는 데 시간이 초과됐어요. 잠시 뒤 다시 시도해 주세요."),
}

ASK_RESPONSE_EXAMPLES = {
    "answered": {
        "summary": "답변과 원문 인용",
        "value": {
            "status": "answered",
            "items": [{
                "kind": "explanation",
                "text": "append는 전달받은 값을 리스트 끝에 원소 하나로 추가합니다.",
                "excerpts": [{
                    "post_id": 42, "post_title": "리스트 끝에 값을 추가하는 방법", "comment_id": 17,
                    "excerpt": "`list.append(value)`를 사용하세요.",
                }],
            }],
            "message": None,
        },
    },
    "insufficient_evidence": {
        "summary": "게시판 근거 부족",
        "value": {
            "status": "insufficient_evidence", "items": [],
            "message": "게시판에서 질문에 답할 근거를 찾지 못했어요.",
        },
    },
}
ASK_RESPONSE_EXAMPLES["partial"] = {
    "summary": "질문 일부에 답변",
    "value": {
        "status": "partial", "items": ASK_RESPONSE_EXAMPLES["answered"]["value"]["items"],
        "message": "extend의 동작을 확인할 수 있는 근거는 찾지 못했어요.",
    },
}


def _raise_ask_error(code: str, cause: Exception) -> NoReturn:
    status, message = ASK_ERRORS[code]
    raise HTTPException(status_code=status, detail={"code": code, "message": message}) from cause


@router.post(
    "/ask",
    summary="게시판 근거로 질문에 답변",
    description=(
        "질문을 의미 검색하고 게시글·댓글의 원문을 바탕으로 한국어 답변을 만듭니다. "
        "항목별로 서버에서 확인한 인용을 반환합니다. "
        "부분 답변과 근거 부족은 HTTP 200의 status로 구분합니다."
    ),
    response_description="답변 상태, 항목별 원문 인용 및 안내 메시지",
    responses={
        422: {"model": RequestValidationResponse, "description": "질문 입력 오류"},
        502: {"model": RagErrorResponse, "description": "모델 연결 실패 또는 사용할 수 없는 모델 응답"},
        503: {"model": RagErrorResponse, "description": "검색 인덱스 준비 중"},
        504: {"model": RagErrorResponse, "description": "모델 응답 시간 초과"},
    },
)
def ask(payload: AskRequest) -> AskResponse:
    try:
        return answer_question(payload.question)
    except IndexNotReadyError as exc:
        _raise_ask_error("index_preparing", exc)
    except APITimeoutError as exc:
        _raise_ask_error("model_timeout", exc)
    except APIConnectionError as exc:
        _raise_ask_error("model_unavailable", exc)
    except (APIError, ValueError) as exc:
        _raise_ask_error("model_bad_response", exc)
