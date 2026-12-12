import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.app import create_app
from backend.db import SEED_POSTS_PATH


class SeedTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "test.sqlite3"
        app = create_app({"TESTING": True, "DATABASE": self.database})
        self.runner = app.test_cli_runner()
        self.client = app.test_client()
        self.seed_data = json.loads(SEED_POSTS_PATH.read_text(encoding="utf-8"))

    def snapshot(self):
        with closing(sqlite3.connect(self.database)) as connection:
            return (
                connection.execute("SELECT * FROM posts ORDER BY id").fetchall(),
                connection.execute("SELECT * FROM comments ORDER BY id").fetchall(),
            )

    def test_seed_twice_preserves_posts_comments_and_original_links(self):
        self.assertGreaterEqual(len(self.seed_data), 30)
        self.assertEqual(len({post["source_url"] for post in self.seed_data}), len(self.seed_data))
        self.assertGreaterEqual(sum(bool(post["comments"]) for post in self.seed_data), 2)
        post = self.client.post("/api/posts", json={
            "title": self.seed_data[0]["title"], "body": "사용자가 작성한 글",
        })
        self.assertEqual(post.status_code, 201)
        user_post_id = post.get_json()["id"]

        first = self.runner.invoke(args=["seed"])
        self.assertEqual(first.exit_code, 0, first.output)
        posts, comments = self.snapshot()
        self.assertEqual(len(posts), len(self.seed_data) + 1)
        self.assertEqual(len(comments), sum(len(post.get("comments", [])) for post in self.seed_data))
        self.assertGreater(len(comments), 0)

        second = self.runner.invoke(args=["seed"])
        self.assertEqual(second.exit_code, 0, second.output)
        self.assertIn(f"0개 추가, {len(self.seed_data)}개 건너뜀", second.output)
        self.assertEqual(self.snapshot(), (posts, comments))
        user_post = self.client.get(f"/api/posts/{user_post_id}").get_json()
        self.assertEqual(user_post["body"], "사용자가 작성한 글")

        with closing(sqlite3.connect(self.database)) as connection:
            post_ids = dict(connection.execute("SELECT seed_key, id FROM posts WHERE seed_key IS NOT NULL"))
        for source in self.seed_data:
            with self.subTest(seed_key=source["seed_key"]):
                detail = self.client.get(f"/api/posts/{post_ids[source['seed_key']]}").get_json()
                self.assertIn(source["source_url"], detail["body"])
                self.assertCountEqual(
                    [(comment["author"], comment["body"]) for comment in detail["comments"]],
                    [(comment["author"], comment["body"]) for comment in source["comments"]],
                )

    def test_failure_rolls_back_new_posts_and_comments_and_allows_retry(self):
        post = self.client.post("/api/posts", json={"title": "기존 글", "body": "본문"})
        post_id = post.get_json()["id"]
        comment = self.client.post(f"/api/posts/{post_id}/comments", json={"body": "기존 댓글"})
        self.assertEqual(comment.status_code, 201)
        original = self.snapshot()

        with closing(sqlite3.connect(self.database)) as connection:
            connection.executescript("""
                CREATE TRIGGER reject_seed_comment BEFORE INSERT ON comments
                WHEN EXISTS (
                    SELECT 1 FROM comments JOIN posts ON posts.id = comments.post_id
                    WHERE posts.seed_key IS NOT NULL AND posts.id != NEW.post_id
                )
                BEGIN
                    SELECT RAISE(ABORT, 'later seed comment failed');
                END;
            """)

        failed = self.runner.invoke(args=["seed"])
        self.assertEqual(failed.exit_code, 1, failed.output)
        self.assertIn("later seed comment failed", failed.output)
        self.assertEqual(self.snapshot(), original)

        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("DROP TRIGGER reject_seed_comment")
        retry = self.runner.invoke(args=["seed"])
        self.assertEqual(retry.exit_code, 0, retry.output)
        posts, comments = self.snapshot()
        self.assertEqual(len(posts), len(self.seed_data) + len(original[0]))
        self.assertGreater(len(comments), len(original[1]))
