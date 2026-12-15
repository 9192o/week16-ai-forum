from fastapi import APIRouter

from ..rag_search import search_with_fallback
from ..schemas import RequestValidationResponse, SearchRequest, SearchResponse

router = APIRouter(
    prefix="/api/rag",
    tags=["RAG"],
)


@router.post(
    "/search",
    summary="유사 게시글 검색",
    description=(
        "질의와 유사한 게시글을 최대 5개 반환합니다. "
        "인덱스 준비 중이거나 임베딩 서버에 연결할 수 없거나 시간이 초과되면 "
        "제목·본문 키워드 검색 결과와 전환 사유를 반환합니다."
    ),
    response_description="검색 방식, 키워드 전환 사유 및 게시글 카드 목록",
    responses={
        422: {"model": RequestValidationResponse, "description": "검색어 입력 오류"}
    },
)
def search(payload: SearchRequest) -> SearchResponse:
    return search_with_fallback(payload.query)
