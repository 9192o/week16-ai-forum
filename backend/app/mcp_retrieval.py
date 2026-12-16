import re
from collections import Counter
from typing import Annotated

from openai import APIError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .db import connect_db
from .rag_search import IndexNotReadyError, search_ranked_posts, search_with_score
from .schemas import SearchResultCard


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


DraftTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
DraftContent = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class DraftInput(ToolInput):
    title: DraftTitle
    content: DraftContent


class TagSuggestions(BaseModel):
    tags: list[str] = Field(max_length=3)


class DuplicateResult(BaseModel):
    score: int | None = Field(
        ge=0, le=100,
        description="검색 유사도 기반 점수. 의미 검색 후보가 없거나 키워드 결과만 있으면 null입니다.",
    )
    candidates: list[SearchResultCard] = Field(max_length=5)


def draft_query(title: str | None, content: str) -> str:
    return (f"{title}\n{content}" if title else content)[:1000]


def recommend_tags(title: str | None, content: str) -> list[str]:
    draft = f"{title}\n{content}" if title else content
    with connect_db() as conn:
        known_tags = conn.execute("SELECT DISTINCT tag FROM post_tags ORDER BY tag").fetchall()
    mentions = []
    for (tag,) in known_tags:
        match = re.search(rf"(?<!\w){re.escape(tag)}(?!\w)", draft, re.IGNORECASE)
        if match:
            mentions.append((match.start(), tag))
    direct = [tag for _, tag in sorted(mentions)[:3]]
    if len(direct) == 3 or not known_tags:
        return direct

    try:
        ranked = search_ranked_posts(draft_query(title, content))
    except (IndexNotReadyError, APIError, ValueError):
        return direct

    counts: Counter[str] = Counter()
    best_rank: dict[str, int] = {}
    with connect_db() as conn:
        conn.execute("BEGIN")
        for rank, (card, _) in enumerate(ranked):
            for (tag,) in conn.execute("SELECT tag FROM post_tags WHERE post_id = ?", (card.post_id,)):
                if tag not in direct:
                    counts[tag] += 1
                    best_rank.setdefault(tag, rank)
    related = sorted(counts, key=lambda tag: (-counts[tag], best_rank[tag], tag))
    return direct + related[: 3 - len(direct)]


def suggest_tags(args: DraftInput) -> TagSuggestions:
    return TagSuggestions(tags=recommend_tags(args.title, args.content))


def detect_duplicate(args: DraftInput) -> DuplicateResult:
    response, score = search_with_score(draft_query(args.title, args.content), keyword=args.title)
    return DuplicateResult(
        score=round(min(score, 1.0) * 100) if score is not None else None,
        candidates=response.results,
    )
