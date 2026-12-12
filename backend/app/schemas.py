from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: Literal["ok"] = Field(
        description="SQLite 연결 및 조회 성공",
        examples=["ok"],
    )


class Comment(BaseModel):
    id: int
    post_id: int
    author: str
    content: str
    created_at: datetime


class PostSummary(BaseModel):
    id: int
    title: str
    author: str
    tags: list[str]
    created_at: datetime


class PostDetail(PostSummary):
    content: str
    comments: list[Comment]
