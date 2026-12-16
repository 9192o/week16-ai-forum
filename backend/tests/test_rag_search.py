from struct import pack

import httpx2
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError

from app import db
from app.rag import index as rag_index
from app.rag import search as rag_search
from app.main import app
from app.schemas import SearchResponse


@pytest.fixture
def search_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "forum.sqlite3")
    db.init_db()


def test_search_chunks_checks_readiness_and_scores_query_embedding(search_db, monkeypatch):
    calls = []

    def embed(text):
        calls.append(text)
        return [1.0, 0.0]

    monkeypatch.setattr(rag_search, "embed_text", embed)
    with pytest.raises(rag_search.IndexNotReadyError):
        rag_search.search_chunks("append")
    assert not calls

    rag_index.build_initial_index()
    with db.connect_db() as conn:
        conn.execute("INSERT INTO posts VALUES (1, 'list', 'body', 'author', 'hash', CURRENT_TIMESTAMP)")
        conn.execute(
            "INSERT INTO rag_chunks VALUES (1, 1, NULL, 0, 4, 'hash', ?)",
            (pack("<2f", 1.0, 0.0),),
        )

    assert rag_search.search_chunks("append") == [rag_search.ScoredChunk(1, None, 0, 4, 1.0)]
    (text,) = calls
    assert text.startswith("Instruct: ") and text.endswith("\nQuery: append")

    def embed_during_rebuild(_text):
        with db.connect_db() as conn:
            conn.execute("UPDATE rag_index_state SET is_ready = 0")
        return [1.0, 0.0]

    monkeypatch.setattr(rag_search, "embed_text", embed_during_rebuild)
    with pytest.raises(rag_search.IndexNotReadyError):
        rag_search.search_chunks("append")


@pytest.mark.parametrize("embedding", [[], [0.0], [float("nan")], [float("inf")]])
def test_search_chunks_rejects_invalid_query_embedding(search_db, monkeypatch, embedding):
    rag_index.build_initial_index()
    monkeypatch.setattr(rag_search, "embed_text", lambda _text: embedding)
    with pytest.raises(ValueError, match="Query embedding"):
        rag_search.search_chunks("append")


def test_search_posts_slices_original_text_from_scoring_snapshot(search_db, monkeypatch):
    rag_index.build_initial_index()
    monkeypatch.setattr(rag_search, "embed_text", lambda _text: [1.0, 0.0])
    with db.connect_db() as conn:
        conn.execute("PRAGMA journal_mode = WAL").fetchone()
        conn.execute(
            "INSERT INTO posts VALUES (1, '원래 제목', ?, 'author', 'hash', CURRENT_TIMESTAMP)",
            ("앞🙂본문\r\n끝",),
        )
        conn.execute(
            "INSERT INTO comments (id, post_id, author, content, password_hash) "
            "VALUES (9, 1, 'author', '앞🙂댓글!', 'hash')"
        )
        conn.executemany(
            "INSERT INTO rag_chunks (post_id, comment_id, start_offset, end_offset, input_hash, embedding) "
            "VALUES (1, ?, ?, ?, 'hash', ?)",
            (
                (None, 2, 6, pack("<2f", 1.0, 0.0)),
                (9, 2, 4, pack("<2f", 0.8, 0.6)),
            ),
        )

    select_post_chunks = rag_search.select_post_chunks

    def select_while_editing(chunks, *, min_score):
        groups = select_post_chunks(chunks, min_score=min_score)
        with db.connect_db() as conn:
            conn.execute("UPDATE posts SET title = '새 제목', content = '새 본문' WHERE id = 1")
            conn.execute("DELETE FROM comments WHERE id = 9")
            rag_index.enqueue_index_job(conn, 1)
        return groups

    monkeypatch.setattr(rag_search, "select_post_chunks", select_while_editing)
    (card,) = rag_search.search_posts("query", min_score=0.7)
    assert card.post_id == 1
    assert card.post_title == "원래 제목"
    assert [(item.comment_id, item.excerpt) for item in card.excerpts] == [
        (None, "본문\r\n"),
        (9, "댓글"),
    ]
    assert all(item.post_id == card.post_id and item.post_title == card.post_title
               for item in card.excerpts)

    monkeypatch.setattr(rag_search, "select_post_chunks", select_post_chunks)
    assert rag_search.search_posts("query", min_score=0.7) == []


@pytest.mark.parametrize("error_type, reason", [
    (None, "index_preparing"),
    (APIConnectionError, "model_unavailable"),
    (APITimeoutError, "model_timeout"),
])
def test_search_fallback_reuses_forum_keyword_order(search_db, monkeypatch, error_type, reason):
    if error_type is not None:
        rag_index.build_initial_index()

    def embed(_text):
        assert error_type is not None
        raise error_type(request=httpx2.Request("POST", "http://127.0.0.1/v1/embeddings"))

    monkeypatch.setattr(rag_search, "embed_text", embed)
    with db.connect_db() as conn:
        conn.executemany(
            "INSERT INTO posts VALUES (?, ?, ?, 'author', 'hash', '2026-12-15')",
            [(i, "Title", "Call Append here.") for i in range(1, 7)]
            + [(7, "Append question", "More details"), (8, "Other", "Unrelated")],
        )
        conn.execute("INSERT INTO post_tags (post_id, tag) VALUES (7, 'python')")

    result = rag_search.search_with_fallback("  aPPend ", min_score=0.7)
    assert (result.mode, result.fallback_reason) == ("keyword", reason)
    assert [card.post_id for card in result.results] == [7, 6, 5, 4, 3]
    assert result.results[0].excerpts == []
    assert result.results[1].excerpts[0].excerpt == "Call Append here."
    assert rag_search.search_with_fallback("missing", min_score=0.7).results == []

    client = TestClient(app)
    response = client.post("/api/rag/search", json={"query": "  aPPend "})
    assert response.status_code == 200
    assert response.json() == result.model_dump()

    if error_type is None:
        response = client.get("/api/posts", params={"q": "append", "scope": "all"})
        assert response.status_code == 200
        assert [post["id"] for post in response.json()] == [7, 6, 5, 4, 3, 2, 1]
        response = client.get(
            "/api/posts", params={"q": "append", "scope": "title", "tag": "python"}
        )
        assert [(post["id"], post["tags"]) for post in response.json()] == [(7, ["python"])]
        response = client.get("/api/posts", params={"q": "append", "scope": "content"})
        assert [post["id"] for post in response.json()] == [6, 5, 4, 3, 2, 1]


def test_search_does_not_fall_back_for_empty_semantic_result_or_invalid_embedding(
    search_db, monkeypatch
):
    rag_index.build_initial_index()
    with db.connect_db() as conn:
        conn.execute("INSERT INTO posts VALUES (1, 'append', 'body', 'author', 'hash', CURRENT_TIMESTAMP)")

    monkeypatch.setattr(rag_search, "embed_text", lambda _text: [1.0, 0.0])
    result = rag_search.search_with_fallback("append", min_score=0.7)
    assert (result.mode, result.fallback_reason, result.results) == ("semantic", None, [])

    monkeypatch.setattr(rag_search, "embed_text", lambda _text: [])
    with pytest.raises(ValueError, match="Query embedding"):
        rag_search.search_with_fallback("append", min_score=0.7)


def test_search_api_validates_trimmed_query_and_exposes_openapi(search_db, monkeypatch):
    rag_index.build_initial_index()
    calls = []

    def embed(text):
        calls.append(text)
        return [1.0, 0.0]

    monkeypatch.setattr(rag_search, "embed_text", embed)
    client = TestClient(app)
    for payload in (
        {},
        {"query": "   "},
        {"query": "x" * 1001},
        {"query": 123},
        {"query": "append", "tag": "python"},
    ):
        response = client.post("/api/rag/search", json=payload)
        assert response.status_code == 422
        assert set(response.json()["detail"][0]) == {"loc", "msg", "type"}
    assert not calls

    response = client.post("/api/rag/search", json={"query": f" {'x' * 1000} "})
    assert response.status_code == 200
    assert response.json() == {"mode": "semantic", "fallback_reason": None, "results": []}
    assert len(calls) == 1 and calls[0].endswith(f"\nQuery: {'x' * 1000}")

    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/rag/search"]["post"]
    success_content = operation["responses"]["200"]["content"]["application/json"]
    assert success_content["schema"] == {"$ref": "#/components/schemas/SearchResponse"}
    examples = success_content["examples"]
    assert set(examples) == {
        "semantic", "semantic_empty", "index_preparing", "model_unavailable", "model_timeout",
    }
    for name, example in examples.items():
        documented = SearchResponse.model_validate(example["value"])
        expected_reason = None if name in {"semantic", "semantic_empty"} else name
        assert documented.fallback_reason == expected_reason
        assert documented.mode == ("semantic" if expected_reason is None else "keyword")

    validation_content = operation["responses"]["422"]["content"]["application/json"]
    assert validation_content["schema"] == {
        "$ref": "#/components/schemas/RequestValidationResponse"
    }
    for name, query in (("blank", "  "), ("too_long", "x" * 1001)):
        actual = client.post("/api/rag/search", json={"query": query})
        assert actual.json() == validation_content["examples"][name]["value"]
    assert schema["components"]["schemas"]["SearchRequest"]["properties"]["query"]["maxLength"] == 1000
