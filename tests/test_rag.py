"""임베딩 → 검색 → 답변 흐름 검증. 실행: python -m unittest tests.test_rag -v

OpenAI를 부르지 않는다(돈·키·인터넷이 필요 없다). llm.embed와 llm.ask_json만 가짜로 바꾸고 나머지는 진짜 코드다.
가짜 임베딩: 글에 나온 낱말 수를 [React, 재고, RAG] 순서로 센 벡터.
"""
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import httpx2
import openai

import board
import config
import db
import llm
import post_ai
from app import app
from experiments.similarity_threshold import best_cut
from rag import answer, embedder
from rag.similarity import Thresholds, post_similarity

WORDS = ["React", "재고", "RAG"]
LIMITS = Thresholds(mid=0.5, high=0.9)


def fake_embed(texts):
    return [[float(t.count(w)) for w in WORDS] for t in texts]


class RagTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.db"
        real_connect = db.connect
        self.conn = real_connect(path)
        self.addCleanup(self.conn.close)
        db.init_schema(self.conn)
        for p in (mock.patch("llm.embed", side_effect=fake_embed), mock.patch("llm.ask_json"),
                  mock.patch("db.connect", lambda: real_connect(path)), mock.patch("rag.similarity.QUESTION", LIMITS)):
            started = p.start()
            self.addCleanup(p.stop)
            if p.attribute == "embed":
                self.embed = started
            if p.attribute == "ask_json":
                self.ask = started
        # 저장 뒤 AI 작업은 원래 다른 스레드에서 돈다. 테스트에서는 바로 실행해야 결과를 확인할 수 있다.
        p = mock.patch("post_ai.start", lambda post_id, *, summarize: post_ai._work(post_id, summarize))
        p.start()
        self.addCleanup(p.stop)
        for title, body in [("React 할 일 앱", "React로 만든 앱"), ("쇼핑몰", "재고 동시성 처리"), ("강의 챗봇", "RAG 챗봇")]:
            post_id = board.create_post(self.conn, {"title": title, "body": body, "author": "정글", "tags": ["태그"], "link_url": "https://example.com"})
            embedder.refresh_post(self.conn, post_id)

    def missing(self):
        return self.conn.execute("SELECT COUNT(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]


class EmbedderTest(RagTestCase):
    def test_only_missing_chunks_are_sent(self):
        self.embed.reset_mock()
        self.assertEqual(embedder.fill_missing(self.conn), 0)
        self.embed.assert_not_called()

    def test_failed_batch_keeps_earlier_ones_and_resumes(self):
        with self.conn:
            self.conn.execute("UPDATE chunks SET embedding = NULL")
        with mock.patch("rag.embedder.BATCH", 1):
            self.embed.side_effect = [fake_embed(["a"]), llm.AIError("ai_busy", "바빠요")]
            with self.assertRaises(llm.AIError):
                embedder.fill_missing(self.conn)
        self.assertEqual(self.missing(), 2)
        self.embed.side_effect = fake_embed
        self.assertEqual(embedder.fill_missing(self.conn), 2)

    def test_post_is_saved_even_if_ai_fails(self):
        self.embed.side_effect = self.ask.side_effect = llm.AIError("no_api_key", "키가 없어요")
        with self.assertLogs("rag.embedder", "WARNING"):
            r = app.test_client().post("/api/posts", json={"title": "새 글", "body": "본문", "author": "나", "tags": ["a"], "link_url": "https://example.com"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.missing(), 1)

    def test_new_comment_is_searchable(self):
        app.test_client().post("/api/posts/2/comments", json={"author": "동료", "body": "RAG RAG 이야기"})
        kinds = [r["kind"] for r in self.conn.execute("SELECT kind FROM chunks WHERE post_id = 2 AND embedding IS NOT NULL ORDER BY id")]
        self.assertEqual(kinds, ["post", "comment"])


class AnswerTest(RagTestCase):
    def ask_api(self, question="React 프로젝트 있어?"):
        r = app.test_client().post("/api/rag/ask", json={"question": question})
        return r.status_code, r.get_json()

    def test_answer_with_source(self):
        self.ask.return_value = {"sufficient": True, "answer": "있어요", "post_ids": [1]}
        status, data = self.ask_api()
        self.assertEqual((status, data["answer"], data["insufficient"]), (200, "있어요", False))
        self.assertEqual([(r["id"], r["title"], r["author"], r["level"]) for r in data["references"]], [(1, "React 할 일 앱", "정글", "high")])
        instructions, prompt = self.ask.call_args.args[:2]
        self.assertIn("[글 1 · 본문]", prompt)
        self.assertNotIn("React 할 일 앱", instructions)  # 게시글은 지시가 아니라 자료로만 들어간다

    def test_low_score_never_calls_llm(self):
        status, data = self.ask_api("Svelte로 만든 포트폴리오 있어?")
        self.ask.assert_not_called()
        self.assertEqual((status, data["insufficient"], data["answer"]), (200, True, answer.INSUFFICIENT))
        self.assertEqual([r["level"] for r in data["references"]], ["low"])

    def test_llm_can_say_not_enough(self):
        self.ask.return_value = {"sufficient": False, "answer": "", "post_ids": []}
        _, data = self.ask_api()
        self.assertTrue(data["insufficient"])
        self.assertEqual([(r["id"], r["level"]) for r in data["references"]], [(1, "low")])

    def test_made_up_source_is_dropped(self):
        self.ask.return_value = {"sufficient": True, "answer": "지어낸 답", "post_ids": [999]}
        _, data = self.ask_api()
        self.assertTrue(data["insufficient"])
        self.assertNotIn("지어낸 답", data["answer"])

    def test_no_chunks_at_all(self):
        with self.conn:
            self.conn.execute("DELETE FROM chunks")
        _, data = self.ask_api()
        self.assertEqual((data["insufficient"], data["references"]), (True, []))

    def test_ai_error_becomes_503(self):
        self.embed.side_effect = llm.AIError("no_credit", "크레딧이 부족해요")
        status, data = self.ask_api()
        self.assertEqual((status, data["error"]), (503, {"code": "no_credit", "message": "크레딧이 부족해요"}))

    def test_needs_calibrated_thresholds(self):
        with mock.patch("rag.similarity.QUESTION", None):
            self.assertEqual(self.ask_api()[1]["error"]["code"], "not_calibrated")

    def test_bad_question(self):
        for q in (None, "", "  ", 3, "가" * 501):
            with self.subTest(q=str(q)[:5]):
                self.assertEqual(self.ask_api(q)[0], 400)


class LlmTest(unittest.TestCase):
    def client(self, **kwargs):
        return mock.patch("llm._client", return_value=SimpleNamespace(**kwargs))

    def test_vectors_follow_input_order(self):
        data = [SimpleNamespace(index=1, embedding=[2.0]), SimpleNamespace(index=0, embedding=[1.0])]
        with self.client(embeddings=SimpleNamespace(create=lambda **k: SimpleNamespace(data=data))):
            self.assertEqual(llm.embed(["a", "b"]), [[1.0], [2.0]])

    def test_library_errors_are_translated(self):
        req = httpx2.Request("POST", "https://api.openai.com")
        def status(cls, code, body=None):
            return cls("x", response=httpx2.Response(code, request=req), body=body)
        cases = [
            (openai.APITimeoutError(req), "ai_timeout"),
            (openai.APIConnectionError(request=req), "ai_unreachable"),
            (status(openai.AuthenticationError, 401), "bad_api_key"),
            (status(openai.RateLimitError, 429, {"code": "insufficient_quota"}), "no_credit"),
            (status(openai.RateLimitError, 429), "ai_busy"),
        ]
        for error, code in cases:
            with self.subTest(code=code), self.client(embeddings=SimpleNamespace(create=mock.Mock(side_effect=error))):
                with self.assertRaises(llm.AIError) as ctx:
                    llm.embed(["a"])
                self.assertEqual(ctx.exception.code, code)

    def test_cut_off_json_is_an_error(self):
        reply = SimpleNamespace(output_text='{"answer": "중간에', status="incomplete")
        with self.client(responses=SimpleNamespace(create=lambda **k: reply)), self.assertLogs("llm", "ERROR"):
            with self.assertRaises(llm.AIError):
                llm.ask_json("", "", {})

    def test_missing_key(self):
        llm._client.cache_clear()
        with mock.patch.object(config, "OPENAI_API_KEY", ""), self.assertRaises(llm.AIError) as ctx:
            llm.embed(["a"])
        self.assertEqual(ctx.exception.code, "no_api_key")


class ThresholdTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual([LIMITS.level(s) for s in (0.9, 0.89, 0.5, 0.49)], ["high", "mid", "mid", "low"])

    def test_cut_goes_to_widest_gap(self):
        self.assertEqual(best_cut([0.1, 0.2], [0.6, 0.7]), (0.4, 0))

    def test_cut_minimizes_mistakes_when_overlapping(self):
        cut, wrong = best_cut([0.1, 0.2, 0.65], [0.6, 0.7, 0.8])
        self.assertEqual(wrong, 1)

    def test_post_similarity_uses_best_chunk(self):
        self.assertAlmostEqual(post_similarity([[1, 0], [0, 1]], [[0, 2]]), 1.0)


if __name__ == "__main__":
    unittest.main()
