import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.app import create_app


class PostTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {
            "TESTING": True,
            "DATABASE": Path(directory.name) / "test.sqlite3",
        }
        self.client = create_app(self.config).test_client()

    def test_create_then_read_from_the_same_database(self):
        body = "\n    코드 예시\n"
        created = self.client.post("/api/posts", json={
            "title": "  운영체제 질문  ",
            "body": body,
            "author": "  정글러  ",
            "tags": [" 운영체제 ", "", "스레드", "운영체제", " ", "OS", "CPU"],
        })
        self.assertEqual(created.status_code, 201)
        post_id = created.get_json()["id"]
        self.assertEqual(created.get_json(), {"id": post_id})

        restarted = create_app(self.config).test_client()
        response = restarted.get(f"/api/posts/{post_id}")
        self.assertEqual(response.status_code, 200)
        post = response.get_json()
        self.assertEqual(post["id"], post_id)
        self.assertEqual(post["title"], "운영체제 질문")
        self.assertEqual(post["body"], body)
        self.assertEqual(post["author"], "정글러")
        self.assertEqual(post["tags"], ["운영체제", "스레드", "OS", "CPU"])
        self.assertEqual(post["comments"], [])
        self.assertEqual(datetime.fromisoformat(post["created_at"]).utcoffset(), timedelta(0))

    def test_optional_fields_and_comment_order(self):
        created = self.client.post("/api/posts", json={"title": "질문", "body": "본문"})
        post_id = created.get_json()["id"]
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection, connection:
            connection.executemany(
                "INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                [
                    (post_id, "첫째", "첫 댓글", "2026-01-01T00:00:00+00:00"),
                    (post_id, "둘째", "둘째 댓글", "2026-01-01T00:00:01+00:00"),
                    (post_id, "셋째", "셋째 댓글", "2026-01-01T00:00:01+00:00"),
                ],
            )
        post = self.client.get(f"/api/posts/{post_id}").get_json()
        self.assertEqual(post["author"], "익명")
        self.assertEqual(post["tags"], [])
        self.assertEqual([comment["id"] for comment in post["comments"]], [3, 2, 1])

    def test_create_comment_returns_id_and_places_new_comment_first(self):
        post = self.client.post("/api/posts", json={"title": "질문", "body": "본문"})
        post_id = post.get_json()["id"]
        path = f"/api/posts/{post_id}/comments"
        body = "\n    댓글 내용\n"
        with patch("backend.db.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat("2026-01-01T00:00:00+00:00")
            older = self.client.post(path, json={"body": "첫 댓글"})
            newest = self.client.post(path, json={"body": body, "author": "  정글러  "})
        self.assertEqual(older.status_code, 201)
        self.assertEqual(newest.status_code, 201)
        newest_id = newest.get_json()["id"]
        self.assertEqual(newest.get_json(), {"id": newest_id})

        detail = self.client.get(f"/api/posts/{post_id}")
        self.assertEqual(detail.status_code, 200)
        comments = detail.get_json()["comments"]
        self.assertEqual([comment["id"] for comment in comments], [newest_id, older.get_json()["id"]])
        self.assertEqual(comments[0], {
            "id": newest_id,
            "author": "정글러",
            "body": body,
            "created_at": "2026-01-01T00:00:00.000000+00:00",
            "updated_at": None,
            "can_edit": True,
        })
        self.assertEqual(comments[1]["author"], "익명")

    def test_only_writer_can_edit_and_delete_post_and_comment(self):
        visitor = create_app(self.config).test_client()
        payload = {"title": "질문", "body": "게시글 본문", "author": "같은 닉네임"}
        post_id = self.client.post("/api/posts", json=payload).get_json()["id"]
        path = f"/api/posts/{post_id}"
        # An identical nickname does not grant ownership, even to a user with their own cookie.
        visitor.post("/api/posts", json=payload)
        comment_id = visitor.post(path + "/comments", json={"body": "댓글 본문"}).get_json()["id"]
        comment_path = f"{path}/comments/{comment_id}"
        before = self.client.get(path).get_json()
        self.assertTrue(before["can_edit"])
        self.assertFalse(before["comments"][0]["can_edit"])
        self.assertFalse(visitor.get(path).get_json()["can_edit"])
        self.assertEqual(visitor.put(path, json=payload).status_code, 403)
        self.assertEqual(visitor.delete(path).status_code, 403)
        self.assertEqual(self.client.put(comment_path, json={"body": "변경"}).status_code, 403)
        self.assertEqual(self.client.delete(comment_path).status_code, 403)

        payload["body"] = "수정한 게시글"
        self.assertEqual(self.client.put(path, json=payload).status_code, 200)
        self.assertEqual(visitor.put(comment_path, json={"body": "수정한 댓글"}).status_code, 200)
        edited = self.client.get(path).get_json()
        self.assertEqual(edited["created_at"], before["created_at"])
        self.assertEqual(edited["body"], "수정한 게시글")
        self.assertTrue(edited["updated_at"])
        self.assertEqual(edited["comments"][0]["body"], "수정한 댓글")
        self.assertTrue(edited["comments"][0]["updated_at"])

        self.assertEqual(self.client.delete(path).status_code, 204)
        deleted = visitor.get(path).get_json()
        self.assertTrue(deleted["deleted"])
        self.assertEqual(deleted["title"], "삭제된 게시글입니다")
        self.assertEqual(deleted["body"], "")
        self.assertNotIn(post_id, [post["id"] for post in visitor.get("/api/posts").get_json()["posts"]])
        self.assertEqual(visitor.post(path + "/comments", json={"body": "새 댓글"}).status_code, 409)
        self.assertEqual(deleted["comments"][0]["body"], "수정한 댓글")
        self.assertEqual(visitor.put(comment_path, json={"body": "삭제 후 수정"}).status_code, 200)
        self.assertEqual(visitor.delete(comment_path).status_code, 204)
        self.assertEqual(visitor.get(path).get_json()["comments"], [])

    def test_archived_post_with_stored_body_returns_only_deleted_notice_and_comments(self):
        post_id = self.client.post("/api/posts", json={
            "title": "보관한 글", "body": "저장된 본문", "author": "작성자", "tags": ["태그"],
        }).get_json()["id"]
        path = f"/api/posts/{post_id}"
        self.assertEqual(self.client.post(path + "/comments", json={"body": "남겨 둘 댓글"}).status_code, 201)
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection, connection:
            connection.execute("UPDATE posts SET deleted_at=CURRENT_TIMESTAMP WHERE id=?", (post_id,))

        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        detail = response.get_json()
        self.assertTrue(detail["deleted"])
        self.assertEqual(detail["title"], "삭제된 게시글입니다")
        self.assertEqual((detail["body"], detail["author"], detail["tags"]), ("", "", []))
        self.assertFalse(detail["can_edit"])
        self.assertEqual([comment["body"] for comment in detail["comments"]], ["남겨 둘 댓글"])

    def test_create_comment_for_missing_post_returns_404_without_saving(self):
        for post_id in (42, 2**63):
            with self.subTest(post_id=post_id):
                response = self.client.post(f"/api/posts/{post_id}/comments", json={"body": "댓글"})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.get_json(), {"message": "게시글을 찾을 수 없어요."})
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM comments").fetchone()[0], 0)

    def test_invalid_comment_inputs_do_not_save(self):
        post = self.client.post("/api/posts", json={"title": "질문", "body": "본문"})
        post_id = post.get_json()["id"]
        path = f"/api/posts/{post_id}/comments"
        for body in ("  \n", 123, "가" * 2_001):
            with self.subTest(body=body):
                response = self.client.post(path, json={
                    "body": body, "author": "나" * 31, "created_at": "2000-01-01",
                })
                self.assertEqual(response.status_code, 400)
                error = response.get_json()
                self.assertIn("created_at", error["message"])
                self.assertEqual(set(error["field_errors"]), {"body", "author"})
        malformed = self.client.post(path, data="[", content_type="application/json")
        self.assertEqual(malformed.status_code, 400)
        self.assertEqual(set(malformed.get_json()), {"message"})
        self.assertEqual(self.client.get(f"/api/posts/{post_id}").get_json()["comments"], [])

    def test_reports_all_field_errors_and_does_not_save(self):
        response = self.client.post("/api/posts", json={
            "title": " ",
            "body": 123,
            "author": None,
            "tags": ["운영체제", 123],
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.get_json()["field_errors"]), {"title", "body", "author", "tags"})
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 0)

    def test_reports_length_limits_and_unknown_fields(self):
        response = self.client.post("/api/posts", json={
            "title": "가" * 101,
            "body": "나" * 10_001,
            "author": "다" * 31,
            "tags": ["라" * 31],
            "created_at": "2000-01-01",
        })
        self.assertEqual(response.status_code, 400)
        error = response.get_json()
        self.assertIn("created_at", error["message"])
        self.assertEqual(set(error["field_errors"]), {"title", "body", "author", "tags"})

    def test_rejects_unreadable_json_and_non_object(self):
        for payload in ("{", "[]"):
            with self.subTest(payload=payload):
                response = self.client.post("/api/posts", data=payload, content_type="application/json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(set(response.get_json()), {"message"})

    def test_missing_post_returns_json_404(self):
        for post_id in (42, 2**63):
            with self.subTest(post_id=post_id):
                response = self.client.get(f"/api/posts/{post_id}")
                self.assertEqual(response.status_code, 404)
                self.assertEqual(set(response.get_json()), {"message"})

    def test_list_posts_returns_latest_posts_and_next_page_state(self):
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection, connection:
            connection.executemany(
                "INSERT INTO posts (title, body, author, tags, created_at) VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        f"글 {number}", "본문", "정글러", '["운영체제"]',
                        f"2026-01-01T00:00:{number:02d}.000000+00:00",
                    )
                    for number in range(1, 31)
                ],
            )

        first = self.client.get("/api/posts")
        self.assertEqual(first.status_code, 200)
        page = first.get_json()
        self.assertEqual(page, self.client.get("/api/posts?page=1").get_json())
        self.assertEqual(set(page), {"posts", "has_next", "total_pages"})
        self.assertEqual(page["total_pages"], 2)
        self.assertTrue(page["has_next"])
        self.assertEqual([post["id"] for post in page["posts"]], list(range(30, 10, -1)))
        self.assertEqual(page["posts"][0], {
            "id": 30,
            "title": "글 30",
            "author": "정글러",
            "tags": ["운영체제"],
            "created_at": "2026-01-01T00:00:30.000000+00:00",
        })

        second = self.client.get("/api/posts?page=2")
        self.assertEqual(second.status_code, 200)
        self.assertEqual([post["id"] for post in second.get_json()["posts"]], list(range(10, 0, -1)))
        self.assertFalse(second.get_json()["has_next"])
        self.assertEqual(second.get_json()["total_pages"], 2)
        third = self.client.get("/api/posts?page=3")
        self.assertEqual(third.status_code, 200)
        self.assertEqual(third.get_json(), {"posts": [], "has_next": False, "total_pages": 2})

    def test_list_posts_breaks_time_ties_by_title_then_id_across_pages(self):
        with closing(sqlite3.connect(self.config["DATABASE"])) as connection, connection:
            connection.executemany(
                "INSERT INTO posts (title, body, author, tags, created_at) VALUES (?, '', '', '[]', ?)",
                [(title, "2026-01-01T00:00:00.000000+00:00") for title in ["나"] + ["가"] * 20],
            )
        first = self.client.get("/api/posts").get_json()
        second = self.client.get("/api/posts?page=2").get_json()
        self.assertEqual([post["id"] for post in first["posts"]], list(range(21, 1, -1)))
        self.assertEqual([post["id"] for post in second["posts"]], [1])

    def test_empty_list_and_very_large_page_return_no_results(self):
        for path in ("/api/posts", f"/api/posts?page={2**63}", "/api/posts?page=" + "9" * 100):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json(), {"posts": [], "has_next": False, "total_pages": 0})

    def test_invalid_page_returns_400(self):
        for page in ("", "0", "000", "-1", "abc", "1.5"):
            with self.subTest(page=page):
                response = self.client.get("/api/posts", query_string={"page": page})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(set(response.get_json()), {"message"})

    def test_database_error_is_logged_without_exposing_details(self):
        app = create_app({**self.config, "PROPAGATE_EXCEPTIONS": False})
        with patch("backend.app.db.create_post", side_effect=sqlite3.OperationalError("test DB error")):
            with self.assertLogs(app.logger, "ERROR") as logs:
                response = app.test_client().post(
                    "/api/posts", json={"title": "질문", "body": "본문"}
                )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(), {"message": "서버에서 요청을 처리하지 못했어요."})
        self.assertIn("test DB error", "\n".join(logs.output))
