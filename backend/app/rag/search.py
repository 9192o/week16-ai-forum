from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from sqlite3 import Connection

import numpy as np
from openai import APIConnectionError, APITimeoutError

from ..db import connect_db
from ..model_clients import embed_text
from ..forum.post_queries import list_post_rows
from .index import is_index_ready
from ..schemas import SearchResponse, SearchResultCard, SourceExcerpt

MIN_SIMILARITY = 0.5


class IndexNotReadyError(RuntimeError):
    """The vector index is not ready for the current embedding configuration."""


@dataclass(frozen=True, slots=True)
class ScoredChunk:
    post_id: int
    comment_id: int | None
    start_offset: int
    end_offset: int
    score: float


def cosine_similarity(a: np.ndarray, b: np.ndarray):
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / denom) if denom > 0 else 0.0


def score_chunks(
    conn: Connection,
    query_vector: list[float] | np.ndarray,
) -> list[ScoredChunk]:
    query = np.asarray(query_vector, dtype=np.float32)

    rows = conn.execute(
        """
        SELECT post_id, comment_id, start_offset, end_offset, embedding
        FROM rag_searchable_chunks
        """
    )

    scored_chunks: list[ScoredChunk] = []
    for post_id, comment_id, start_offset, end_offset, embedding in rows:
        document = np.frombuffer(embedding, dtype="<f4")
        if document.shape != query.shape:
            raise ValueError("Query and document embeddings must have the same shape.")

        scored_chunks.append(
            ScoredChunk(
                post_id=post_id,
                comment_id=comment_id,
                start_offset=start_offset,
                end_offset=end_offset,
                score=cosine_similarity(query, document),
            )
        )

    return scored_chunks


@contextmanager
def scored_search(query: str) -> Iterator[tuple[Connection, list[ScoredChunk]]]:
    with connect_db() as conn:
        if not is_index_ready(conn):
            raise IndexNotReadyError("RAG index is not ready.")

    vector = np.asarray(
        embed_text(
            "Instruct: Retrieve programming forum posts and comments that help answer the query.\n"
            f"Query: {query}"
        ),
        dtype=np.float32,
    )
    if vector.ndim != 1 or not np.isfinite(vector).all() or not vector.any():
        raise ValueError("Query embedding must be a finite, nonzero vector.")

    with connect_db() as conn:
        conn.execute("BEGIN")
        if not is_index_ready(conn):
            raise IndexNotReadyError("RAG index is not ready.")
        yield conn, score_chunks(conn, vector)


def search_chunks(query: str) -> list[ScoredChunk]:
    with scored_search(query) as (_, chunks):
        return chunks


def select_post_chunks(
    chunks: list[ScoredChunk],
    *,
    min_score: float,
) -> list[list[ScoredChunk]]:
    by_post: dict[int, dict[bool, ScoredChunk]] = {}

    for chunk in sorted(chunks, key=lambda chunk: chunk.score, reverse=True):
        if chunk.score < min_score:
            break

        if chunk.post_id not in by_post:
            if len(by_post) == 5:
                continue
            by_post[chunk.post_id] = {}

        is_comment = chunk.comment_id is not None
        by_post[chunk.post_id].setdefault(is_comment, chunk)

    return [list(by_kind.values()) for by_kind in by_post.values()]


def read_source_text(
    conn: Connection, post_id: int, comment_id: int | None
) -> tuple[str, str, str | None]:
    return conn.execute(
        """
        SELECT posts.title, posts.content, comments.content
        FROM posts
        LEFT JOIN comments ON comments.post_id = posts.id AND comments.id = ?
        WHERE posts.id = ?
        """,
        (comment_id, post_id),
    ).fetchone()


def search_posts(query: str, *, min_score: float) -> list[SearchResultCard]:
    return [card for card, _ in search_ranked_posts(query, min_score=min_score)]


def search_ranked_posts(
    query: str, *, min_score: float = MIN_SIMILARITY
) -> list[tuple[SearchResultCard, float]]:
    with scored_search(query) as (conn, chunks):
        cards = []
        for group in select_post_chunks(chunks, min_score=min_score):
            post_id = group[0].post_id
            comment_id = next(
                (chunk.comment_id for chunk in group if chunk.comment_id is not None),
                None,
            )
            title, post_body, comment_body = read_source_text(conn, post_id, comment_id)

            excerpts = []
            for chunk in group:
                body = post_body if chunk.comment_id is None else comment_body
                excerpts.append(
                    SourceExcerpt(
                        post_id=post_id,
                        post_title=title,
                        comment_id=chunk.comment_id,
                        excerpt=body[chunk.start_offset : chunk.end_offset],
                    )
                )
            card = SearchResultCard(post_id=post_id, post_title=title, excerpts=excerpts)
            cards.append((card, group[0].score))
        return cards


def _search_keyword_posts(query: str) -> list[SearchResultCard]:
    with connect_db() as conn:
        conn.execute("BEGIN")
        cards = []
        for post_id, title, _, _ in list_post_rows(conn, q=query, limit=5):
            body, match_position = conn.execute(
                "SELECT content, instr(lower(content), lower(?)) FROM posts WHERE id = ?",
                (query, post_id),
            ).fetchone()
            excerpts = []
            if match_position:
                start = match_position - 1
                excerpts.append(
                    SourceExcerpt(
                        post_id=post_id,
                        post_title=title,
                        comment_id=None,
                        excerpt=body[max(0, start - 60) : start + len(query) + 60],
                    )
                )
            cards.append(
                SearchResultCard(post_id=post_id, post_title=title, excerpts=excerpts)
            )
        return cards


def search_with_fallback(
    query: str, *, min_score: float = MIN_SIMILARITY
) -> SearchResponse:
    response, _ = search_with_score(query, min_score=min_score)
    return response


def search_with_score(
    query: str, *, min_score: float = MIN_SIMILARITY, keyword: str | None = None
) -> tuple[SearchResponse, float | None]:
    query = query.strip()
    if not query:
        raise ValueError("A nonblank search query is required.")

    try:
        ranked = search_ranked_posts(query, min_score=min_score)
    except IndexNotReadyError:
        reason = "index_preparing"
    except APITimeoutError:
        reason = "model_timeout"
    except APIConnectionError:
        reason = "model_unavailable"
    else:
        return (
            SearchResponse(mode="semantic", fallback_reason=None, results=[card for card, _ in ranked]),
            ranked[0][1] if ranked else None,
        )

    return (
        SearchResponse(
            mode="keyword", fallback_reason=reason, results=_search_keyword_posts(keyword or query)
        ),
        None,
    )
