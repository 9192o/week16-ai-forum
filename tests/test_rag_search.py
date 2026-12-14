import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app import create_app
from backend.gemini import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL
from backend.rag_search import search_chunks


class RagSearchTests(unittest.TestCase):
    def test_search_filters_deleted_post_before_filling_top_five(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = create_app({"TESTING": True, "DATABASE": root / "forum.sqlite3"})
            client = app.test_client()
            query = [1, 0] + [0] * (EMBEDDING_DIMENSIONS - 2)
            question = "같은 파드 안에서 localhost로 통신할 수 있어?"
            chunks = []
            ids = []
            for title, x, y in [
                ("삭제할 글", 1, 0), ("파드 네트워킹", 8, 1), ("쿠버네티스 통신", 4, 1),
                ("컨테이너", 3, 1), ("네트워크", 2, 1), ("HTTP", 1, 1), ("정렬", 0, 1),
            ]:
                post_id = client.post("/api/posts", json={"title": title, "body": "본문"}).get_json()["id"]
                ids.append(post_id)
                chunks.append({
                    "post_id": post_id, "chunk_id": f"{post_id}:1", "title": title,
                    "section": "개요", "text": "본문", "detail_url": f"/posts/{post_id}",
                    "source_url": None, "vector": [x, y] + [0] * (EMBEDDING_DIMENSIONS - 2),
                })
            (root / "rag_index.json").write_text(json.dumps({
                "model": EMBEDDING_MODEL, "dimensions": EMBEDDING_DIMENSIONS, "chunks": list(reversed(chunks)),
            }), encoding="utf-8")
            self.assertEqual(client.delete(f"/api/posts/{ids[0]}").status_code, 204)

            with patch("backend.rag_search.embed_text", return_value=query) as embed:
                with app.app_context():
                    results = search_chunks(question)
                embed.assert_called_once_with(f"task: search result | query: {question}")
                self.assertEqual([r["post_id"] for r in results], ids[1:6])
                self.assertTrue(all("vector" not in r for r in results))
                result = app.test_cli_runner().invoke(args=["rag-search", question])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertIn("파드 네트워킹 › 개요", result.output)
                self.assertNotIn("삭제할 글", result.output)

            for post_id in ids[1:]:
                self.assertEqual(client.delete(f"/api/posts/{post_id}").status_code, 204)
            with patch("backend.rag_search.embed_text") as embed, app.app_context():
                self.assertEqual(search_chunks(question), [])
                embed.assert_not_called()
