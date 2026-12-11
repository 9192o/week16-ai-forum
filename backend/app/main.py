from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, Field

from .db import connect_db

app = FastAPI(title="AI Forum API")


class HealthResponse(BaseModel):
    status: Literal["ok"] = Field(
        description="SQLite 연결 및 조회 성공",
        examples=["ok"],
    )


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
    with connect_db() as connection:
        connection.execute("SELECT sqlite_version()").fetchone()
    return {"status": "ok"}
