import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app import create_app
from backend.gemini import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL
from backend.rag_compare import QUESTIONS


class RagCompareTests(unittest.TestCase):
    def test_compares_same_question_vector_and_rejects_mismatched_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = create_app({"TESTING": True, "DATABASE": root / "forum.sqlite3"})
            client = app.test_client()
            runner = app.test_cli_runner()
            query = [1, 0] + [0] * (EMBEDDING_DIMENSIONS - 2)
            unrelated = [0, 1] + [0] * (EMBEDDING_DIMENSIONS - 2)
            chunks = []
            for title in ("쿠버네티스 파드", "TCP 3단계 연결 설정"):
                post = client.post("/api/posts", json={"title": title, "body": "본문"}).get_json()
                chunks.append({"post_id": post["id"], "title": title, "chunk_id": f"{post['id']}:1",
                               "section": "개요", "text": "본문"})

            def write_index(filename, include_tags, digest):
                first, second = (query, unrelated) if include_tags else (unrelated, query)
                (root / filename).write_text(json.dumps({
                    "model": EMBEDDING_MODEL, "dimensions": EMBEDDING_DIMENSIONS,
                    "include_tags": include_tags, "documents_sha256": digest,
                    "chunks": [dict(chunk, vector=vector) for chunk, vector in zip(chunks, (first, second))],
                }))

            write_index("rag_index.json", True, "same-document-export")
            write_index("rag_index_without_tags.json", False, "other-document-export")
            with patch("backend.rag_compare.embed_query", return_value=query) as embed:
                failed = runner.invoke(args=["rag-compare-tags"])
                self.assertEqual(failed.exit_code, 1)
                self.assertIn("두 인덱스의 문서가 달라요", failed.output)
                embed.assert_not_called()

                write_index("rag_index_without_tags.json", False, "same-document-export")
                with patch("backend.rag_compare.answer_ranked", return_value={"answer": "테스트 답변", "sources": []}):
                    result = runner.invoke(args=["rag-compare-tags"])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertEqual(embed.call_count, len(QUESTIONS))
                report = (root / "rag_tag_comparison.md").read_text(encoding="utf-8")
                self.assertIn("| 1 | 쿠버네티스 파드 | 1 | 2 | 2 |", report)
                self.assertEqual(sum(line.startswith(("## 1.", "## 2.", "## 3.", "## 4.", "## 5."))
                                     for line in report.splitlines()), 5)
