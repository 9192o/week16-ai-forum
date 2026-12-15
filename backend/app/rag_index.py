import json
import sqlite3
from hashlib import sha256
from math import isfinite
from struct import pack
from uuid import uuid4

from .chunking import MAX_CHUNK_TOKENS, chunk_comment, chunk_post
from .db import connect_db
from .model_clients import EMBEDDING_MODEL_ID, EMBEDDING_MODEL_URL, embed_text

# Bump this when the chunk boundaries or embedding input format change.
CHUNKING_VERSION = 1


def enqueue_index_job(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute(
        """
        INSERT INTO rag_index_jobs (post_id, version)
        VALUES (?, ?)
        ON CONFLICT(post_id) DO UPDATE SET
            version = excluded.version,
            retry_count = excluded.retry_count,
            next_attempt_at = excluded.next_attempt_at
        """,
        (post_id, uuid4().hex),
    )


def _prepare_index() -> str:
    config_key = json.dumps(
        {
            "model": EMBEDDING_MODEL_ID,
            "server": EMBEDDING_MODEL_URL.rstrip("/"),
            "chunking_version": CHUNKING_VERSION,
            "max_chunk_tokens": MAX_CHUNK_TOKENS,
        },
        sort_keys=True,
    )
    with connect_db(begin_immediate=True) as conn:
        state = conn.execute(
            "SELECT config_key FROM rag_index_state WHERE id = 1"
        ).fetchone()
        if state != (config_key,):
            conn.execute("DELETE FROM rag_chunks")
            conn.execute(
                """
                INSERT INTO rag_index_state (id, config_key, is_ready)
                VALUES (1, ?, 0)
                ON CONFLICT(id) DO UPDATE SET
                    config_key = excluded.config_key,
                    is_ready = 0
                """,
                (config_key,),
            )
    return config_key


def _require_index_config(conn: sqlite3.Connection, config_key: str) -> None:
    state = conn.execute(
        "SELECT config_key FROM rag_index_state WHERE id = 1"
    ).fetchone()
    if state != (config_key,):
        raise RuntimeError("RAG index configuration changed. Rerun indexing.")


def _read_post(
    conn: sqlite3.Connection, post_id: int
) -> tuple[str, str, list[str], list[tuple[int, str]]] | None:
    post = conn.execute(
        "SELECT title, content FROM posts WHERE id = ?", (post_id,)
    ).fetchone()
    if post is None:
        return None

    tags = [
        tag
        for (tag,) in conn.execute(
            "SELECT tag FROM post_tags WHERE post_id = ? ORDER BY tag", (post_id,)
        )
    ]
    comments = conn.execute(
        "SELECT id, content FROM comments WHERE post_id = ? ORDER BY id", (post_id,)
    ).fetchall()
    return post[0], post[1], tags, comments


def _index_post(post_id: int, config_key: str) -> int:
    with connect_db() as conn:
        conn.execute("BEGIN")
        _require_index_config(conn, config_key)
        source = _read_post(conn, post_id)
        if source is None:
            raise LookupError(f"Post {post_id} does not exist.")
        cached = {
            (comment_id, start, end, input_hash): embedding
            for comment_id, start, end, input_hash, embedding in conn.execute(
                """
                SELECT comment_id, start_offset, end_offset, input_hash, embedding
                FROM rag_chunks WHERE post_id = ?
                """,
                (post_id,),
            )
        }

    title, body, tags, comments = source
    chunks = chunk_post(post_id, title, tags, body)
    for comment_id, content in comments:
        chunks.extend(chunk_comment(post_id, comment_id, title, content))

    rows = {}
    for chunk in chunks:
        input_hash = sha256(chunk.embedding_text.encode("utf-8")).hexdigest()
        key = (chunk.comment_id, chunk.start, chunk.end, input_hash)
        embedding = cached.get(key)
        if embedding is None:
            vector = embed_text(chunk.embedding_text)
            if not vector or not all(map(isfinite, vector)):
                raise ValueError(f"Invalid embedding for post {post_id}.")
            embedding = pack(f"<{len(vector)}f", *vector)
        rows[key] = embedding

    with connect_db(begin_immediate=True) as conn:
        _require_index_config(conn, config_key)
        if _read_post(conn, post_id) != source:
            raise RuntimeError(
                f"Post {post_id} changed during indexing. Rerun indexing."
            )

        if rows.keys() != cached.keys():
            conn.execute("DELETE FROM rag_chunks WHERE post_id = ?", (post_id,))
            conn.executemany(
                """
                INSERT INTO rag_chunks
                    (post_id, comment_id, start_offset, end_offset, input_hash, embedding)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ((post_id, *key, embedding) for key, embedding in rows.items()),
            )
    return len(rows)


def index_post(post_id: int) -> int:
    """Index one post and its comments. Return the number of chunks."""
    return _index_post(post_id, _prepare_index())


def build_initial_index() -> int:
    """Index existing posts and mark the index ready after a complete pass."""
    config_key = _prepare_index()
    with connect_db() as conn:
        post_ids = [
            post_id for (post_id,) in conn.execute("SELECT id FROM posts ORDER BY id")
        ]

    chunk_count = sum(_index_post(post_id, config_key) for post_id in post_ids)

    with connect_db(begin_immediate=True) as conn:
        _require_index_config(conn, config_key)
        current_ids = [
            post_id for (post_id,) in conn.execute("SELECT id FROM posts ORDER BY id")
        ]
        if current_ids != post_ids:
            raise RuntimeError(
                "The list of posts changed during indexing. Rerun indexing."
            )
        conn.execute("UPDATE rag_index_state SET is_ready = 1 WHERE id = 1")
    return chunk_count


if __name__ == "__main__":
    print(f"RAG index ready: {build_initial_index()} chunks.")
