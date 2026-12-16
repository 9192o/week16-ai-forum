from typing import Annotated, NoReturn

from fastapi import APIRouter, Body, HTTPException
from openai import APIConnectionError, APIError, APITimeoutError

from ..rag.answer import answer_question
from ..rag.search import IndexNotReadyError, search_with_fallback
from ..schemas import (
    AskRequest,
    AskResponse,
    RagErrorResponse,
    RequestValidationResponse,
    SearchRequest,
    SearchResponse,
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
        "value": {
            "mode": "keyword",
            "fallback_reason": "model_unavailable",
            "results": [],
        },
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
    "index_preparing": (
        503,
        "검색 데이터를 준비하고 있어요. 잠시 뒤 다시 시도해 주세요.",
    ),
    "model_unavailable": (
        502,
        "모델 서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요.",
    ),
    "model_bad_response": (
        502,
        "모델의 응답을 처리할 수 없어요. 잠시 뒤 다시 시도해 주세요.",
    ),
    "model_timeout": (
        504,
        "질문에 답하는 데 시간이 초과됐어요. 잠시 뒤 다시 시도해 주세요.",
    ),
}

ASK_RESPONSE_EXAMPLES = {
    "answered": {
        "summary": "답변과 원문 인용",
        "value": {
            "status": "answered",
            "items": [
                {
                    "kind": "explanation",
                    "text": "튜플 자체를 append의 인자로 전달하면 리스트에 원소 하나로 추가됩니다.",
                    "excerpts": [
                        {
                            "post_id": 250,
                            "post_title": "tuple은 어떻게 list에 append 하나요?",
                            "comment_id": 250,
                            "excerpt": "그냥 append 파라미터에 tuple을 넣으면됩니다\nlist.append(tuple)",
                        }
                    ],
                }
            ],
            "message": None,
        },
    },
    "insufficient_evidence": {
        "summary": "게시판 근거 부족",
        "value": {
            "status": "insufficient_evidence",
            "items": [],
            "message": "게시판에서 질문에 답할 근거를 찾지 못했어요.",
        },
    },
}
ASK_RESPONSE_EXAMPLES["partial"] = {
    "summary": "질문 일부에 답변",
    "value": {
        "status": "partial",
        "items": ASK_RESPONSE_EXAMPLES["answered"]["value"]["items"],
        "message": "서울의 내일 날씨를 확인할 수 있는 근거는 찾지 못했어요.",
    },
}

ASK_REQUEST_EXAMPLES = {
    "answered": {
        "summary": "게시판에서 답할 수 있는 질문",
        "value": {"question": "tuple은 어떻게 list에 append 하나요?"},
    },
    "partial": {
        "summary": "게시판 범위 안과 밖의 내용을 함께 질문",
        "value": {
            "question": "파이썬 리스트에 튜플 하나를 추가하는 방법과 서울의 내일 날씨를 각각 알려줘."
        },
    },
    "insufficient_evidence": {
        "summary": "게시판 범위 밖 질문",
        "value": {"question": "서울의 내일 날씨는 어떤가요?"},
    },
}

ASK_VALIDATION_EXAMPLES = {
    "missing": {
        "summary": "question 필드 누락",
        "value": {
            "detail": [
                {
                    "loc": ["body", "question"],
                    "msg": "Field required",
                    "type": "missing",
                }
            ]
        },
    },
    "blank": {
        "summary": "공백 제거 후 빈 질문",
        "value": {
            "detail": [
                {
                    "loc": ["body", "question"],
                    "msg": "String should have at least 1 character",
                    "type": "string_too_short",
                }
            ]
        },
    },
    "too_long": {
        "summary": "질문 길이가 4,000자를 초과함",
        "value": {
            "detail": [
                {
                    "loc": ["body", "question"],
                    "msg": "String should have at most 4000 characters",
                    "type": "string_too_long",
                }
            ]
        },
    },
    "extra_field": {
        "summary": "요청에 tag 필드를 추가함",
        "value": {
            "detail": [
                {
                    "loc": ["body", "tag"],
                    "msg": "Extra inputs are not permitted",
                    "type": "extra_forbidden",
                }
            ]
        },
    },
}


def _ask_error_docs(status: int, description: str) -> dict:
    examples = {
        code: {
            "summary": message,
            "value": {"detail": {"code": code, "message": message}},
        }
        for code, (error_status, message) in ASK_ERRORS.items()
        if error_status == status
    }
    return {
        "model": RagErrorResponse,
        "description": description,
        "content": {"application/json": {"examples": examples}},
    }


def _raise_ask_error(code: str, cause: Exception) -> NoReturn:
    status, message = ASK_ERRORS[code]
    raise HTTPException(
        status_code=status, detail={"code": code, "message": message}
    ) from cause


@router.post(
    "/ask",
    summary="게시판 근거로 질문에 답변",
    description=(
        "question의 앞뒤 공백을 제거한 뒤 1~4,000자인지 검사합니다. "
        "게시글·댓글 청크를 의미 검색하고, 원문을 바탕으로 한국어 답변과 항목별 인용을 반환합니다. "
        "완전한 답변은 answered, 부분 답변은 partial, 근거 부족은 insufficient_evidence로 "
        "표시하며 세 상태 모두 HTTP 200입니다. "
        "인덱스 준비 중이거나 모델 서버에 문제가 생기면 detail.code가 포함된 오류 응답을 반환합니다."
    ),
    response_description="답변 상태, 항목별 원문 인용 및 안내 메시지",
    responses={
        422: {
            "model": RequestValidationResponse,
            "description": "질문 누락, 빈 질문, 길이 초과, 잘못된 타입 또는 추가 필드",
            "content": {"application/json": {"examples": ASK_VALIDATION_EXAMPLES}},
        },
        502: _ask_error_docs(502, "모델 연결 실패 또는 사용할 수 없는 모델 응답"),
        503: _ask_error_docs(503, "검색 인덱스 준비 중"),
        504: _ask_error_docs(504, "모델 응답 시간 초과"),
    },
)
def ask(
    payload: Annotated[AskRequest, Body(openapi_examples=ASK_REQUEST_EXAMPLES)],
) -> AskResponse:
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
