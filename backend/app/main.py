from asyncio import create_task, to_thread
from contextlib import asynccontextmanager
from threading import Event

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .db import connect_db
from .rag_index import run_index_worker
from .routers.comments import router as comments_router
from .routers.posts import router as posts_router
from .routers.rag import ASK_RESPONSE_EXAMPLES, SEARCH_RESPONSE_EXAMPLES
from .routers.rag import router as rag_router
from .schemas import HealthResponse


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = Event()
    worker = create_task(to_thread(run_index_worker, stop))
    try:
        yield
    finally:
        stop.set()
        await worker


app = FastAPI(title="AI Forum API", lifespan=lifespan)
app.include_router(posts_router)
app.include_router(comments_router)
app.include_router(rag_router)

_default_openapi = app.openapi


def openapi_with_rag_examples():
    schema = _default_openapi()
    # FastAPI drops nulls from inline examples when it builds the schema.
    for endpoint, examples in (
        ("search", SEARCH_RESPONSE_EXAMPLES),
        ("ask", ASK_RESPONSE_EXAMPLES),
    ):
        response = schema["paths"][f"/api/rag/{endpoint}"]["post"]["responses"]["200"]
        response["content"]["application/json"]["examples"] = examples
    return schema


app.openapi = openapi_with_rag_examples


@app.get(
    "/api/health",
    tags=["시스템"],
    summary="API 및 SQLite 상태 확인",
    description=(
        "SQLite에 연결해 `SELECT sqlite_version()`을 실행합니다. "
        "요청 파라미터와 인증은 필요하지 않습니다. "
        "이 검사로 게시판 테이블이나 시드 데이터의 상태까지 확인할 수는 없습니다."
    ),
    response_model=HealthResponse,
    response_description="API가 응답하고 SQLite 연결 및 조회가 성공했습니다.",
    responses={
        500: {
            "description": "SQLite 연결 또는 조회 중 서버 오류가 발생했습니다.",
            "content": {
                "text/plain": {
                    "schema": {"type": "string"},
                    "example": "Internal Server Error",
                },
            },
        },
    },
)
def health() -> dict[str, str]:
    with connect_db() as conn:
        conn.execute("SELECT sqlite_version()").fetchone()
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    detail = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={"detail": detail},
    )
