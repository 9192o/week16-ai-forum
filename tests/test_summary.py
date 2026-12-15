"""AI 요약 검증. 실행: python -m unittest tests.test_summary -v   (LLM은 가짜)"""
import threading
from unittest import mock

import board
import llm
import post_ai
from app import app
from tests.test_rag import RagTestCase

NEW_POST = {"title": "새 글", "body": "본문", "author": "나", "tags": ["a"], "link_url": "https://example.com"}


class SummaryTest(RagTestCase):
    def setUp(self):
        super().setUp()
        self.ask.return_value = {"summary": " React로 만든 앱이에요. "}

    def press_button(self, post_id=1, **body):
        r = app.test_client().post(f"/api/posts/{post_id}/summary", json=body)
        return r.status_code, r.get_json()

    def test_made_once_then_reused(self):
        for _ in range(2):
            status, data = self.press_button()
            self.assertEqual((status, data["summary"]), (200, "React로 만든 앱이에요."))
        self.assertEqual(self.ask.call_count, 1)

    def test_list_and_detail_show_the_same_summary(self):
        self.press_button()
        client = app.test_client()
        card = next(p for p in client.get("/api/posts").get_json()["posts"] if p["id"] == 1)
        self.assertEqual(card["ai_summary"], client.get("/api/posts/1").get_json()["post"]["ai_summary"])

    def test_comments_are_not_summarized(self):
        board.add_comment(self.conn, 1, {"author": "동료", "body": "댓글 내용"})
        self.press_button()
        self.assertNotIn("댓글 내용", self.ask.call_args.args[1])

    def test_failure_tells_which_tool_and_why_and_can_retry(self):
        self.ask.side_effect = llm.AIError("ai_timeout", "AI가 답하지 않았어요.")
        status, data = self.press_button()
        self.assertEqual((status, data["error"]["message"]), (503, "요약을 만들지 못했어요. 게시글 요약 tool(summarize_post): AI가 답하지 않았어요."))
        self.assertEqual(data["error"]["used_tools"][0]["status"], "failed")
        self.ask.side_effect = None
        self.assertEqual(self.press_button()[0], 200)

    def test_empty_summary_is_not_saved(self):
        self.ask.return_value = {"summary": "  "}
        self.assertEqual(self.press_button()[0], 503)
        self.assertIsNone(board.get_summary(self.conn, 1))

    def test_two_requests_at_once_call_ai_once(self):
        # 새 글 저장(뒤에서 요약) + 곧바로 열린 상세 화면(요약 요청)이 겹치는 상황
        started, release = threading.Event(), threading.Event()

        def slow(*args, **kwargs):
            started.set()
            release.wait(5)
            return {"summary": "하나뿐인 요약"}
        self.ask.side_effect = slow
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.press_button()[1]["summary"])) for _ in range(2)]
        threads[0].start()
        self.assertTrue(started.wait(5))
        threads[1].start()
        threads[1].join(0.2)
        self.assertTrue(threads[1].is_alive())  # 두 번째는 첫 번째가 끝나기를 기다린다
        release.set()
        for t in threads:
            t.join(5)
        self.assertEqual((results, self.ask.call_count), (["하나뿐인 요약"] * 2, 1))

    def test_missing_post(self):
        self.assertEqual(self.press_button(999)[0], 404)

    def test_again_makes_a_new_summary(self):
        self.press_button()
        self.ask.return_value = {"summary": "새 요약"}
        self.assertEqual(self.press_button(again=True)[1]["summary"], "새 요약")
        self.assertEqual((board.get_summary(self.conn, 1), self.ask.call_count), ("새 요약", 2))

    def test_failed_again_keeps_the_old_summary(self):
        self.press_button()
        self.ask.side_effect = llm.AIError("ai_timeout", "AI가 답하지 않았어요.")
        self.assertEqual(self.press_button(again=True)[0], 503)
        self.assertEqual(board.get_summary(self.conn, 1), "React로 만든 앱이에요.")

    def test_new_post_gets_summary_but_comment_does_not(self):
        client = app.test_client()
        client.post("/api/posts/1/comments", json={"author": "동료", "body": "좋아요"})
        self.ask.assert_not_called()
        post_id = client.post("/api/posts", json=NEW_POST).get_json()["id"]
        self.assertEqual(board.get_summary(self.conn, post_id), "React로 만든 앱이에요.")

    def test_fill_all_stops_when_every_post_would_fail(self):
        self.ask.side_effect = llm.AIError("no_credit", "크레딧이 부족해요")
        with mock.patch("builtins.print"):
            post_ai.fill_all(self.conn)
        self.assertEqual(self.ask.call_count, 1)

    def test_fill_all_skips_one_bad_post(self):
        self.ask.side_effect = [{"summary": "하나"}, llm.AIError("ai_failed", "실패"), {"summary": "셋"}]
        with mock.patch("builtins.print"):
            post_ai.fill_all(self.conn)
        self.assertEqual([board.get_summary(self.conn, i) for i in (1, 2, 3)], ["하나", None, "셋"])


class BackgroundTest(RagTestCase):
    def test_saving_does_not_wait_for_ai(self):
        mock.patch.stopall()  # 이 테스트는 진짜 스레드를 쓴다 (아래에서 _work만 바꿔 실제 AI는 부르지 않는다)
        release, done = threading.Event(), threading.Event()

        def slow(post_id, summarize):
            release.wait(5)
            done.set()
        with mock.patch("post_ai._work", slow):
            post_ai.start(1, summarize=True)
            self.assertFalse(done.is_set())  # AI는 아직 일하는 중인데 이미 돌아왔다
            release.set()
            self.assertTrue(done.wait(5))


if __name__ == "__main__":
    import unittest
    unittest.main()
