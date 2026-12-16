import json
from struct import pack

import httpx2
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError

from app import db
from app.rag import answer as rag_answer
from app.rag import index as rag_index
from app.rag import search as rag_search
from app.main import app
from app.schemas import AskRequest, AskResponse, RagErrorResponse


@pytest.fixture
def answer_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "forum.sqlite3")
    db.init_db()
    monkeypatch.setattr(rag_search, "embed_text", lambda _text: [1.0, 0.0])
    monkeypatch.setattr(rag_answer, "count_answer_tokens", len)
    monkeypatch.setattr(rag_answer, "answer_context_size", lambda: 4096)


def seed_answer():
    rag_index.build_initial_index()
    body = "리스트를 고치고 싶어요.\n\n```python\nvalues = []\nvalues.append(1)\n```"
    with db.connect_db() as conn:
        conn.execute(
            "INSERT INTO posts (id, title, content, author, password_hash) VALUES (1, '리스트', ?, '학생', 'hash')",
            (body,),
        )
        conn.execute(
            "INSERT INTO comments (id, post_id, author, content, password_hash) "
            "VALUES (9, 1, '조교', 'append는 원소 하나를 추가합니다.\r\n리스트 전체는 extend를 보세요.', 'hash')"
        )
        start = body.index("values.append")
        conn.executemany(
            "INSERT INTO rag_chunks (post_id, comment_id, start_offset, end_offset, input_hash, embedding) "
            "VALUES (1, ?, ?, ?, 'hash', ?)",
            [(None, start, start + len("values.append(1)"), pack("<2f", 1.0, 0.0)),
             (9, 0, 50, pack("<2f", 0.4, 0.9165))],
        )


def test_answer_selects_top_five_chunks_and_best_missing_comment():
    direct = [rag_search.ScoredChunk(1, None, i, i + 1, 0.99 - i / 100) for i in range(4)]
    direct.append(rag_search.ScoredChunk(2, 8, 0, 1, 0.9))
    best_comment = rag_search.ScoredChunk(1, 9, 0, 1, 0.6)
    other = [rag_search.ScoredChunk(1, 10, 0, 1, 0.55), rag_search.ScoredChunk(2, None, 0, 1, 0.8)]
    assert rag_answer.select_answer_chunks([*other, best_comment, *reversed(direct)]) == [
        *direct, best_comment,
    ]


def test_answer_prompt_keeps_direct_evidence_inside_context_budget(answer_db, monkeypatch):
    question = "무엇을 수정해야 하나요?"
    base = len(rag_answer.SYSTEM_PROMPT + "\n" + rag_answer._user_prompt(question, {}))
    limit = base + 360
    monkeypatch.setattr(
        rag_answer, "answer_context_size", lambda: limit + rag_answer.ANSWER_MAX_TOKENS + 48
    )
    body = "설명입니다. " * 100
    candidates = [
        rag_answer.EvidenceCandidate(rag_search.ScoredChunk(i, None, 0, len(body), 1.0), "제목", body)
        for i in (1, 2)
    ]
    evidence = rag_answer._pack_evidence(question, candidates, [])
    assert set(evidence) == {1, 2}
    assert all(body.startswith(item.excerpt) and len(item.excerpt) < len(body)
               for item in evidence.values())
    assert len(rag_answer.SYSTEM_PROMPT + "\n" + rag_answer._user_prompt(question, evidence)) <= limit


@pytest.mark.parametrize("status", ["answered", "partial", "insufficient_evidence"])
def test_ask_checks_quotes_and_uses_original_metadata(answer_db, monkeypatch, status):
    seed_answer()
    quote = "append는 원소 하나를 추가합니다.\r\n리스트 전체는 extend를 보세요."

    def generate(_system, prompt, *, schema):
        request = json.loads(prompt)
        assert request["question"] == "리스트 질문"
        assert "```python\nvalues = []\nvalues.append(1)\n```" in request["sources"][0]["text"]
        assert request["sources"][1]["text"] == quote
        assert schema["additionalProperties"] is False
        # A write can proceed during generation, after the original snapshot has closed.
        with db.connect_db() as conn:
            conn.execute("UPDATE posts SET title = '새 제목' WHERE id = 1")
            conn.execute("DELETE FROM comments WHERE id = 9")
        return json.dumps({"status": "answered", "message": "", "items": [
            {"kind": "explanation", "text": "리스트에 추가할 수 있어요.", "citations": [
                {"source_id": 2, "quote": quote if status != "insufficient_evidence" else "가짜 인용"},
                {"source_id": 1, "quote": quote},
                {"source_id": 999, "quote": quote},
            ]},
            *([{"kind": "solution", "text": "가짜 답변", "citations": [
                {"source_id": 2, "quote": "가짜 인용"},
            ]}] if status == "partial" else []),
        ]})

    monkeypatch.setattr(rag_answer, "generate_answer", generate)
    response = TestClient(app).post("/api/rag/ask", json={"question": "  리스트 질문  "})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == status
    if status == "insufficient_evidence":
        assert data["items"] == [] and data["message"]
    else:
        item, = data["items"]
        assert item["excerpts"] == [{
            "post_id": 1, "post_title": "리스트", "comment_id": 9, "excerpt": quote,
        }]
        assert (data["message"] is None) == (status == "answered")


@pytest.mark.parametrize(("fault", "code", "expected"), [
    ("unready", "index_preparing", 503),
    ("timeout", "model_timeout", 504),
    ("offline", "model_unavailable", 502),
    ("invalid_embedding", "model_bad_response", 502),
    ("invalid_json", "model_bad_response", 502),
])
def test_ask_errors_have_no_keyword_fallback(answer_db, monkeypatch, fault, code, expected):
    if fault != "unready":
        seed_answer()

    if fault == "offline":
        def offline(_text):
            raise APIConnectionError(request=httpx2.Request("POST", "http://localhost/embeddings"))

        monkeypatch.setattr(rag_search, "embed_text", offline)
    if fault == "invalid_embedding":
        monkeypatch.setattr(rag_search, "embed_text", lambda _text: [])

    def generate(*args, **kwargs):
        if fault == "timeout":
            raise APITimeoutError(request=httpx2.Request("POST", "http://localhost/completions"))
        assert fault == "invalid_json"
        return "{"

    monkeypatch.setattr(rag_answer, "generate_answer", generate)
    client = TestClient(app)
    response = client.post("/api/rag/ask", json={"question": "리스트"})
    assert response.status_code == expected
    detail = response.json()["detail"]
    assert detail["code"] == code and detail["message"]
    operation = client.get("/openapi.json").json()["paths"]["/api/rag/ask"]["post"]
    content = operation["responses"][str(expected)]["content"]["application/json"]
    assert content["schema"] == {"$ref": "#/components/schemas/RagErrorResponse"}
    documented = RagErrorResponse.model_validate(content["examples"][code]["value"])
    assert response.json() == documented.model_dump()


def test_ask_input_and_openapi_and_empty_index(answer_db, monkeypatch):
    rag_index.build_initial_index()

    def no_generation(*args, **kwargs):
        pytest.fail("Empty retrieval must not invoke the answer model.")

    monkeypatch.setattr(rag_answer, "generate_answer", no_generation)
    client = TestClient(app)
    invalid_payloads = {
        "missing": {},
        "blank": {"question": "   "},
        "too_long": {"question": "x" * 4001},
        "extra_field": {"question": "리스트", "tag": "python"},
    }
    for payload in [*invalid_payloads.values(), {"question": 1}]:
        response = client.post("/api/rag/ask", json=payload)
        assert response.status_code == 422
        assert set(response.json()["detail"][0]) == {"loc", "msg", "type"}
    response = client.post("/api/rag/ask", json={"question": f" {'x' * 4000} "})
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"

    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert schema["components"]["schemas"]["AskRequest"]["properties"]["question"]["maxLength"] == 4000
    operation = schema["paths"]["/api/rag/ask"]["post"]
    requests = operation["requestBody"]["content"]["application/json"]["examples"]
    assert set(requests) == {"answered", "partial", "insufficient_evidence"}
    for example in requests.values():
        AskRequest.model_validate(example["value"])

    responses = operation["responses"]
    assert set(responses) == {"200", "422", "502", "503", "504"}
    examples = responses["200"]["content"]["application/json"]["examples"]
    for status, example in examples.items():
        assert AskResponse.model_validate(example["value"]).status == status
    assert examples["answered"]["value"]["message"] is None

    validation = responses["422"]["content"]["application/json"]
    assert validation["schema"] == {"$ref": "#/components/schemas/RequestValidationResponse"}
    assert set(validation["examples"]) == set(invalid_payloads)
    for name, payload in invalid_payloads.items():
        assert client.post("/api/rag/ask", json=payload).json() == validation["examples"][name]["value"]
