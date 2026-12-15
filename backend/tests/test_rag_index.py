from struct import unpack

import pytest

from app import chunking, db, rag_index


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
