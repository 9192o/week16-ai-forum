from struct import pack, unpack
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from app import db
from app.rag import chunking
from app.rag import index as rag_index
from app.main import app


@pytest.fixture
def indexed_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "forum.sqlite3")
    db.init_db()
    with db.connect_db() as conn:
        conn.execute(
            "INSERT INTO posts VALUES (1, '제목', '본문', '작성자', 'hash', CURRENT_TIMESTAMP)"
        )
        conn.execute(
            """
            INSERT INTO comments (id, post_id, content, author, password_hash)
            VALUES (1, 1, '댓글', '작성자', 'hash')
            """
        )

    def chunk_post(post_id, title, tags, body):
        return chunking.chunk_post(post_id, title, tags, body, count_tokens=len)

    def chunk_comment(post_id, comment_id, title, body):
        return chunking.chunk_comment(post_id, comment_id, title, body, count_tokens=len)

    monkeypatch.setattr(rag_index, "chunk_post", chunk_post)
    monkeypatch.setattr(rag_index, "chunk_comment", chunk_comment)


def test_initial_index_reuses_vectors_and_rebuilds_for_new_config(indexed_db, monkeypatch):
    calls = []

    def embed(text):
        calls.append(text)
        return [1.0, 0.5]

    monkeypatch.setattr(rag_index, "embed_text", embed)
    assert rag_index.index_post(1) == 2
    with db.connect_db() as conn:
        assert conn.execute("SELECT is_ready FROM rag_index_state").fetchone() == (0,)

    assert rag_index.build_initial_index() == 2
    assert rag_index.build_initial_index() == 2
    assert calls == ["제목\n\n본문", "제목\n\n댓글"]
    with db.connect_db() as conn:
        assert conn.execute("SELECT is_ready FROM rag_index_state").fetchone() == (1,)
        rows = conn.execute(
            "SELECT comment_id, start_offset, end_offset, embedding FROM rag_chunks ORDER BY id"
        ).fetchall()
    assert [(cid, start, end) for cid, start, end, _ in rows] == [(None, 0, 2), (1, 0, 2)]
    assert [unpack("<2f", row[3]) for row in rows] == [(1.0, 0.5)] * 2

    monkeypatch.setattr(rag_index, "EMBEDDING_MODEL_ID", "different-model")
    assert rag_index.build_initial_index() == 2
    assert len(calls) == 4


def test_failed_embedding_leaves_no_partial_rows_for_post(indexed_db, monkeypatch):
    def embed(text):
        if text.endswith("댓글"):
            raise RuntimeError("embedding failed")
        return [1.0]

    monkeypatch.setattr(rag_index, "embed_text", embed)
    with pytest.raises(RuntimeError, match="embedding failed"):
        rag_index.build_initial_index()
    with db.connect_db() as conn:
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone() == (0,)
        assert conn.execute("SELECT is_ready FROM rag_index_state").fetchone() == (0,)


def test_source_edit_during_embedding_discards_stale_result(indexed_db, monkeypatch):
    def embed(text):
        with db.connect_db() as conn:
            conn.execute("UPDATE posts SET content = '수정' WHERE id = 1")
        return [1.0]

    monkeypatch.setattr(rag_index, "embed_text", embed)
    with pytest.raises(RuntimeError, match="changed during indexing"):
        rag_index.index_post(1)
    with db.connect_db() as conn:
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone() == (0,)


def test_worker_discards_old_version_and_refreshes_comment_title(indexed_db, monkeypatch):
    monkeypatch.setattr(rag_index, "embed_text", lambda _text: [1.0])
    assert rag_index.build_initial_index() == 2
    with db.connect_db() as conn:
        conn.execute("UPDATE posts SET title = 'intermediate' WHERE id = 1")
        rag_index.enqueue_index_job(conn, 1)

    def edit_during_embedding(_text):
        with db.connect_db() as conn:
            conn.execute("UPDATE posts SET title = 'latest' WHERE id = 1")
            rag_index.enqueue_index_job(conn, 1)
        return [2.0]

    monkeypatch.setattr(rag_index, "embed_text", edit_during_embedding)
    assert rag_index.process_next_index_job()
    with db.connect_db() as conn:
        assert conn.execute("SELECT retry_count FROM rag_index_jobs").fetchall() == [(0,)]
        assert conn.execute("SELECT DISTINCT embedding FROM rag_chunks").fetchall() == [
            (pack("<f", 1.0),)
        ]

    refreshed = []

    def embed_latest(text):
        refreshed.append(text)
        return [3.0]

    monkeypatch.setattr(rag_index, "embed_text", embed_latest)
    assert rag_index.process_next_index_job()
    assert len(refreshed) == 2
    assert all(text.startswith("latest\n\n") for text in refreshed)
    assert not rag_index.process_next_index_job()


def test_worker_retries_after_fastapi_restart(indexed_db, monkeypatch):
    monkeypatch.setattr(rag_index, "embed_text", lambda _text: [1.0])
    rag_index.build_initial_index()
    with db.connect_db() as conn:
        conn.execute("UPDATE comments SET content = 'edited' WHERE id = 1")
        rag_index.enqueue_index_job(conn, 1)

    def unavailable(_text):
        raise TimeoutError("embedding timed out")

    monkeypatch.setattr(rag_index, "embed_text", unavailable)
    with TestClient(app):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            with db.connect_db() as conn:
                job = conn.execute(
                    "SELECT retry_count, next_attempt_at > CURRENT_TIMESTAMP FROM rag_index_jobs"
                ).fetchone()
            if job[0]:
                break
            sleep(0.01)
        assert job == (1, 1)

    calls = []

    def recovered(text):
        calls.append(text)
        return [2.0]

    monkeypatch.setattr(rag_index, "embed_text", recovered)
    with db.connect_db() as conn:
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone() == (2,)
        conn.execute("UPDATE rag_index_jobs SET next_attempt_at = CURRENT_TIMESTAMP")
    with TestClient(app):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            with db.connect_db() as conn:
                pending = conn.execute("SELECT count(*) FROM rag_index_jobs").fetchone()[0]
            if not pending:
                break
            sleep(0.01)
        assert pending == 0
    assert len(calls) == 1 and calls[0].endswith("edited")


def test_deleted_sources_disappear_before_worker_removes_vectors(indexed_db, monkeypatch):
    monkeypatch.setattr(rag_index, "embed_text", lambda _text: [1.0])
    rag_index.build_initial_index()
    with db.connect_db() as conn:
        conn.execute("DELETE FROM comments WHERE id = 1")
        assert conn.execute("SELECT comment_id FROM rag_searchable_chunks").fetchall() == [
            (None,)
        ]

    with db.connect_db() as conn:
        conn.execute(
            "INSERT INTO comments (id, post_id, author, content, password_hash) "
            "VALUES (1, 1, 'author', 'new comment', 'hash')"
        )
        rag_index.enqueue_index_job(conn, 1)
        assert conn.execute("SELECT count(*) FROM rag_searchable_chunks").fetchone() == (0,)
        conn.execute("DELETE FROM posts WHERE id = 1")
        rag_index.enqueue_index_job(conn, 1)
        assert conn.execute("SELECT count(*) FROM rag_searchable_chunks").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone() == (2,)

    def unexpected_embedding(_text):
        pytest.fail("Deleting an index requires no embedding")

    monkeypatch.setattr(rag_index, "embed_text", unexpected_embedding)
    assert rag_index.process_next_index_job()
    with db.connect_db() as conn:
        assert conn.execute("SELECT count(*) FROM rag_chunks").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM rag_index_jobs").fetchone() == (0,)
