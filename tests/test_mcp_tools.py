import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import click

from backend.app import create_app
from backend import db, mcp_tools


class McpToolTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = create_app({"DATABASE": Path(folder.name) / "forum.sqlite3", "TESTING": True})
        self.client = self.app.test_client()

    def post(self, title, body="설명", tags=()):
        response = self.client.post("/api/posts", json={
            "title": title, "body": body, "tags": list(tags), "author": "공개 닉네임",
        })
        self.assertEqual(response.status_code, 201)
        return response.get_json()["id"]

    def test_get_post_preserves_visible_comments_after_post_deletion(self):
        post_id = self.post("공개 글")
        response = self.client.post(f"/api/posts/{post_id}/comments", json={"body": "공개 댓글", "author": "댓글 닉네임"})
        self.assertEqual(response.status_code, 201)
        with self.app.app_context():
            self.assertEqual(mcp_tools.get_post(post_id)["author"], "공개 닉네임")
        self.assertEqual(self.client.delete(f"/api/posts/{post_id}").status_code, 204)
        with self.app.app_context():
            post = mcp_tools.get_post(post_id)
            self.assertTrue(post["deleted"])
            self.assertEqual(post["body"], "")
            self.assertEqual(post["comments"][0]["author"], "댓글 닉네임")
            with self.assertRaisesRegex(mcp_tools.ToolFailure, "찾을 수"):
                mcp_tools.get_post(987)

    def test_search_filters_korean_dates_and_ranks_matches(self):
        both = self.post("캐시", "프록시 설명", ["HTTPS"])
        single = self.post("캐시 소개")
        older = self.post("캐시 프록시", tags=["HTTP"])
        with self.app.app_context():
            connection = db.get_db()
            with connection:
                connection.execute("UPDATE posts SET created_at=? WHERE id IN (?,?)",
                                   ("2026-12-13T15:00:00+00:00", both, single))
                connection.execute("UPDATE posts SET created_at=? WHERE id=?",
                                   ("2026-12-13T14:59:59+00:00", older))
            result = mcp_tools.search_posts("캐시 프록시", "HTTP", "2026-12-14", "2026-12-14")
            self.assertEqual([p["id"] for p in result["posts"]], [both, single])
            self.assertEqual(result["posts"][0]["matched_conditions"]["tags"], ["HTTPS"])
            self.assertIn("프록시", result["posts"][0]["preview"])
            with self.assertRaises(mcp_tools.ToolFailure):
                mcp_tools.search_posts()

    def test_suggest_tags_validates_counts_and_marks_existing_tags(self):
        self.post("캐시", tags=["HTTP"])
        model_data = {"tags": [
            {"name": "http", "reason": "기존 주제"},
            {"name": "캐시 재검증", "reason": "세부 주제"},
            {"name": "HTTP", "reason": "중복"},
        ], "reason": ""}
        response = {"candidates": [{"content": {"parts": [{"text": json.dumps(model_data)}]}}]}
        with self.app.app_context(), patch("backend.mcp_tools.request_gemini", return_value=response):
            result = mcp_tools.suggest_tags(title="HTTP 캐시 재검증")
            self.assertEqual([(t["name"], t["is_existing"]) for t in result["tags"]],
                             [("HTTP", True), ("캐시 재검증", False)])
        with self.app.app_context(), patch("backend.mcp_tools.request_gemini", side_effect=click.ClickException("429")):
            with self.assertRaises(mcp_tools.ToolFailure) as caught:
                mcp_tools.suggest_tags(body="캐시 본문")
            self.assertEqual(caught.exception.code, "upstream_error")

    def test_search_caps_results_and_ignores_deleted_posts(self):
        ids = [self.post(f"캐시 {number}") for number in range(12)]
        self.assertEqual(self.client.delete(f"/api/posts/{ids[-1]}").status_code, 204)
        with self.app.app_context():
            found = mcp_tools.search_posts(keyword="캐시")["posts"]
            self.assertEqual([post["id"] for post in found], list(reversed(ids[1:-1])))
            self.assertEqual(mcp_tools.search_posts(keyword="미등록 주제"), {"posts": []})

    def test_suggest_tags_distinguishes_missing_input_from_insufficient_context(self):
        data = {"tags": [], "reason": "글의 주제를 알 수 없어요."}
        response = {"candidates": [{"content": {"parts": [{"text": json.dumps(data)}]}}]}
        with self.app.app_context(), patch("backend.mcp_tools.request_gemini", return_value=response) as request:
            with self.assertRaises(mcp_tools.ToolFailure) as caught:
                mcp_tools.suggest_tags()
            self.assertEqual(caught.exception.code, "invalid_input")
            request.assert_not_called()
            self.assertEqual(mcp_tools.suggest_tags(body="질문 있습니다."), data)
