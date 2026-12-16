from asyncio import create_task, to_thread
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .db import connect_db
from .mcp_server import TOOLS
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


app = FastAPI(
    title="AI Forum API",
    description=(
        "게시글·댓글 CRUD, 유사 글 검색, 근거 기반 질의응답을 제공하는 API입니다.\n\n"
        "### MCP 도구\n\n"
        "MCP 클라이언트에서 `backend/`를 작업 디렉터리로 지정하고 "
        "`uv run --no-sync python -m app.mcp_server`를 실행해 `stdio`로 연결합니다. "
        "게시판과 RAG HTTP 요청은 아래 Swagger에서 실행할 수 있습니다.\n\n"
        "| 도구 | 역할 |\n| --- | --- |\n"
        + "\n".join(f"| `{name}` | {description} |" for name, (_, _, _, description) in TOOLS.items())
        + "\n\nMCP 요청 예시 · `get_post`에 `{\"post_id\": 250}`를 전달하면 "
        "게시글과 댓글을 조회합니다. 글이 없으면 `post_not_found` 오류를 반환합니다."
    ),
    lifespan=lifespan,
    docs_url=None,
)
app.include_router(posts_router)
app.include_router(comments_router)
app.include_router(rag_router)


@app.get("/docs", include_in_schema=False)
def swagger_docs(request: Request) -> HTMLResponse:
    root_path = request.scope.get("root_path", "").rstrip("/")
    oauth2_redirect_url = root_path + app.swagger_ui_oauth2_redirect_url
    html = get_swagger_ui_html(
        openapi_url=root_path + app.openapi_url,
        title=f"{app.title} - Swagger UI",
        oauth2_redirect_url=oauth2_redirect_url,
        swagger_ui_parameters=app.swagger_ui_parameters,
        init_oauth=app.swagger_ui_init_oauth,
    )
    theme_link = '<link rel="stylesheet" href="docs/christmas.css">'
    return HTMLResponse(html.body.decode("utf-8").replace("</head>", f"{theme_link}\n</head>", 1))


@app.get("/docs/christmas.css", include_in_schema=False)
def swagger_christmas_theme() -> FileResponse:
    return FileResponse(Path(__file__).with_name("swagger_christmas.css"), media_type="text/css")


app.add_api_route(
    app.swagger_ui_oauth2_redirect_url,
    get_swagger_ui_oauth2_redirect_html,
    include_in_schema=False,
)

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


frontend_dist = Path(__file__).resolve().parents[1] / "frontend_dist"
if frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
