import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import click

from backend.agent import AgentRun
from backend.app import create_app


class AgentTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.app = create_app({"DATABASE": self.path / "forum.sqlite3", "TESTING": True})
        self.client = self.app.test_client()

    def post(self):
        return self.client.post("/api/posts", json={
            "title": "문맥 교환", "body": "프로세스의 실행 상태를 교체합니다.",
        }).get_json()["id"]

    def ask(self, **payload):
        return self.client.post("/api/agent", json=payload)

    @patch("backend.agent.generate")
    @patch("backend.agent.search_chunks")
    def test_draft_checks_two_unique_posts_and_records_partial_failure(self, search, generate):
        post_id = self.post()
        search.return_value = [{"post_id": post_id}, {"post_id": post_id}, {"post_id": 999}]
        generate.return_value = {"answer": "주제가 비슷해요.", "title": "개선 제목",
                                 "tags": ["OS", "os"], "duplicate_post_id": 0,
                                 "related_post_ids": [post_id, 999]}
        result = self.ask(mode="draft", title="문맥 교환 비용", body="비용은 왜 발생하나요?").get_json()
        self.assertEqual(result["duplicate_status"], "incomplete")
        self.assertIsNone(result["action"])
        self.assertEqual(result["tags"], ["OS"])
        self.assertEqual([item["post_id"] for item in result["sources"]], [post_id])
        self.assertEqual([tool["status"] for tool in result["tools"]], ["ok", "ok", "failed"])
        self.assertIn("게시글을 찾을 수 없어요", result["answer"])
        self.assertEqual(generate.call_count, 1)
        log = (self.path / "agent_runs.jsonl").read_text()
        self.assertNotIn("비용은 왜 발생하나요", log)
        self.assertEqual(json.loads(log)["request_id"], result["request_id"])

    @patch("backend.agent.generate")
    @patch("backend.agent.search_chunks", side_effect=click.ClickException("Gemini API 한도 초과"))
    def test_search_failure_is_not_an_empty_result(self, search, generate):
        result = self.ask(mode="draft", title="문맥 교환").get_json()
        self.assertEqual(result["duplicate_status"], "incomplete")
        self.assertIn("한도 초과", result["answer"])
        generate.assert_not_called()

    @patch("backend.agent.generate", return_value={"intent": "board_question"})
    @patch("backend.agent.search_chunks", return_value=[])
    def test_board_question_searches_and_returns_insufficient_answer(self, search, generate):
        result = self.ask(question="질문에 답해 줘").get_json()
        self.assertFalse(result["sufficient"])
        self.assertEqual(result["tools"][0]["name"], "rag_search")

    @patch("backend.agent.generate", side_effect=[
        {"intent": "writing_help", "draft": "자료구조 정리"},
        {"answer": "구체적인 제목이에요.", "title": "자료구조 기초"},
    ])
    @patch("backend.agent.mcp_tools.suggest_tags", return_value={"tags": [{"name": "자료구조"}]})
    def test_writing_help_calls_tag_tool(self, tags, generate):
        result = self.ask(question="자료구조 정리라는 초안의 제목과 태그 추천해줘").get_json()
        tags.assert_called_once_with(body="자료구조 정리")
        self.assertEqual(result["tags"], ["자료구조"])
        self.assertEqual(result["suggested_title"], "자료구조 기초")

    @patch("backend.agent.generate")
    def test_comment_summary_uses_real_post_and_asks_for_missing_number(self, generate):
        post_id = self.post()
        comment = self.client.post(f"/api/posts/{post_id}/comments", json={"body": "비용도 중요해요."})
        self.assertEqual(comment.status_code, 201)
        generate.side_effect = [{"intent": "comment_summary", "post_id": post_id},
                                {"answer": "비용이 중요하다는 의견이 있어요."},
                                {"intent": "comment_summary", "post_id": 0}]
        result = self.ask(question=f"{post_id}번 글 댓글 요약").get_json()
        self.assertEqual(result["tools"][0]["name"], "get_post")
        self.assertEqual(result["sources"][0]["detail_url"], f"/posts/{post_id}")
        self.assertEqual(generate.call_args.args[1]["comments"], ["비용도 중요해요."])
        missing = self.ask(question="댓글 요약").get_json()
        self.assertIn("게시글 번호", missing["answer"])
        self.assertEqual(missing["tools"], [])

    @patch("backend.agent.generate", return_value={
        "answer": "기존 댓글에 답이 있어요.", "title": "문맥 교환", "tags": [],
        "related_post_ids": [], "duplicate_post_id": 1,
    })
    @patch("backend.agent.search_chunks", return_value=[{"post_id": 1}])
    def test_confirmed_duplicate_keeps_its_source_and_suggests_comment(self, search, generate):
        post_id = self.post()
        self.assertEqual(post_id, 1)
        result = self.ask(mode="draft", title="문맥 교환 질문").get_json()
        self.assertEqual(result["duplicate_status"], "likely_duplicate")
        self.assertEqual(result["action"], "comment")
        self.assertEqual(result["sources"][0]["post_id"], post_id)

    def test_duplicate_tool_and_fifth_call_are_blocked(self):
        run = AgentRun()
        tool = Mock(return_value={})
        run.call("get_post", tool, post_id=1)
        run.call("get_post", tool, post_id=1)
        for post_id in range(2, 6):
            run.call("get_post", tool, post_id=post_id)
        self.assertEqual(tool.call_count, 4)
        self.assertEqual([event["status"] for event in run.events],
                         ["skipped_duplicate", "limit_reached"])
