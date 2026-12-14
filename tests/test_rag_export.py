import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app import create_app


class RagExportTests(unittest.TestCase):
    def test_export_preserves_searchable_content_and_omits_deleted_records(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            app = create_app({"TESTING": True, "DATABASE": database})
            client = app.test_client()
            body = "원문: https://example.org/inside\n\n```py\n    print(42)\n```\n"
            url = "https://example.org/article#section"
            post_id = client.post("/api/posts", json={
                "title": "검색용 글", "body": body + "\n\n원문: " + url,
                "tags": ["검색"], "author": "검색에서 제외할 닉네임",
            }).get_json()["id"]
            path = f"/api/posts/{post_id}"
            for comment in ["첫 댓글", "삭제할 댓글", "  마지막 댓글\n  둘째 줄"]:
                result = client.post(path + "/comments", json={"body": comment, "author": "댓글 닉네임"})
                if comment == "삭제할 댓글":
                    deleted_comment_id = result.get_json()["id"]
            self.assertEqual(client.delete(f"{path}/comments/{deleted_comment_id}").status_code, 204)

            other_id = client.post("/api/posts", json={"title": "출처 없음", "body": "본문"}).get_json()["id"]
            deleted_id = client.post("/api/posts", json={"title": "삭제할 글", "body": "본문"}).get_json()["id"]
            client.post(f"/api/posts/{deleted_id}/comments", json={"body": "삭제된 글의 댓글"})
            self.assertEqual(client.delete(f"/api/posts/{deleted_id}").status_code, 204)

            before = database.read_bytes()
            output = database.with_name("rag_documents.json")
            for _ in range(2):
                result = app.test_cli_runner().invoke(args=["export-rag"])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(database.read_bytes(), before)
                self.assertEqual(json.loads(output.read_text(encoding="utf-8")), [
                    {"post_id": post_id, "title": "검색용 글", "body": body, "tags": ["검색"],
                     "comments": ["  마지막 댓글\n  둘째 줄", "첫 댓글"],
                     "detail_url": f"/posts/{post_id}", "source_url": url},
                    {"post_id": other_id, "title": "출처 없음", "body": "본문", "tags": [],
                     "comments": [], "detail_url": f"/posts/{other_id}", "source_url": None},
                ])
                self.assertEqual(client.get(f"/posts/{post_id}").status_code, 200)
