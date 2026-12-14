import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.app import create_app
from backend.rag_answer import INSUFFICIENT_ANSWER


def gemini_response(answer, ids, *, sufficient=True):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps({
        "sufficient": sufficient, "answer": answer, "chunk_ids": ids,
    })}]}}]}


class RagAnswerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": Path(directory.name) / "forum.sqlite3"})
        self.client = self.app.test_client()
        self.post_id = self.client.post("/api/posts", json={"title": "파드", "body": "본문"}).get_json()["id"]

    def chunk(self, index, score):
        return {
            "post_id": self.post_id, "chunk_id": f"{self.post_id}:{index}", "title": "파드",
            "section": "네트워킹", "text": "같은 파드의 컨테이너는 localhost로 통신할 수 있다.",
            "detail_url": f"/posts/{self.post_id}", "source_url": "https://example.org/pods",
            "score": score,
        }

    def test_answer_uses_ranked_evidence_and_deduplicates_cited_posts(self):
        first, second, weak = (self.chunk(1, .83), self.chunk(2, .79), self.chunk(3, .40))
        question = "같은 파드 안에서 localhost로 통신할 수 있어?"
        model_reply = gemini_response("네, 같은 파드에서는 가능합니다.", [first["chunk_id"], second["chunk_id"]])
        with patch("backend.rag_answer.search_chunks", return_value=[first, second, weak]) as retrieve:
            with patch("backend.rag_answer.request_gemini", return_value=model_reply) as generate:
                response = self.client.post("/api/rag/ask", json={"question": question})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {
            "sufficient": True, "answer": "네, 같은 파드에서는 가능합니다.",
            "sources": [{"post_id": self.post_id, "title": "파드", "detail_url": f"/posts/{self.post_id}",
                         "source_url": "https://example.org/pods"}],
        })
        retrieve.assert_called_once_with(question)
        payload = generate.call_args.args[1]
        context = json.loads(payload["contents"][0]["parts"][0]["text"])
        self.assertEqual(context["question"], question)
        self.assertEqual([part["chunk_id"] for part in context["passages"]],
                         [first["chunk_id"], second["chunk_id"]])

    def test_no_evidence_skips_generation_and_model_can_reject_context(self):
        question = "한양에서 쌀 한 섬의 가격은 얼마였어?"
        expected = {"sufficient": False, "answer": INSUFFICIENT_ANSWER, "sources": []}
        with patch("backend.rag_answer.search_chunks", return_value=[self.chunk(1, .50)]):
            with patch("backend.rag_answer.request_gemini") as generate:
                self.assertEqual(self.client.post("/api/rag/ask", json={"question": question}).get_json(), expected)
                generate.assert_not_called()
        with patch("backend.rag_answer.search_chunks", return_value=[self.chunk(1, .75)]):
            for answer in (gemini_response("", [], sufficient=False), gemini_response("임의 답변", ["invented"])):
                with patch("backend.rag_answer.request_gemini", return_value=answer):
                    self.assertEqual(self.client.post("/api/rag/ask", json={"question": question}).get_json(), expected)

    def test_rejects_empty_question(self):
        with patch("backend.rag_answer.search_chunks") as retrieve:
            response = self.client.post("/api/rag/ask", json={"question": "   "})
            self.assertEqual(response.status_code, 400)
            retrieve.assert_not_called()
