import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import click

from backend import rag_index
from backend.app import create_app
from backend.gemini import BATCH_EMBEDDING_ENDPOINT, EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, GeminiRateLimit


class RagIndexTests(unittest.TestCase):
    @patch("backend.rag_index.sleep")
    def test_index_resumes_after_failure_and_reuses_saved_embeddings(self, wait):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = create_app({"TESTING": True, "DATABASE": root / "forum.sqlite3"})
            runner = app.test_cli_runner()
            docs = [
                {"post_id": n, "title": f"글 {n}", "body": f"본문 {n}", "tags": ["태그"],
                 "comments": [], "detail_url": f"/posts/{n}", "source_url": f"https://example.org/{n}"}
                for n in range(1, rag_index.BATCH_SIZE + 2)
            ]
            (root / "rag_documents.json").write_text(json.dumps(docs), encoding="utf-8")
            output = root / "rag_index.json"
            watermark = '{"previous": "기존 인덱스"}'
            output.write_text(watermark, encoding="utf-8")
            requests = []
            interrupted = True

            def respond(request, timeout):
                self.assertEqual(request.full_url, BATCH_EMBEDDING_ENDPOINT)
                batch = json.loads(request.data)["requests"]
                for item in batch:
                    self.assertEqual(item["model"], f"models/{EMBEDDING_MODEL}")
                    self.assertEqual(item["output_dimensionality"], EMBEDDING_DIMENSIONS)
                    self.assertIn("태그: 태그", item["content"]["parts"][0]["text"])
                requests.append(len(batch))
                count = 0 if interrupted and len(batch) == 1 else len(batch)
                return io.BytesIO(json.dumps({"embeddings": [
                    {"values": [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)} for _ in range(count)
                ]}).encode())

            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
                with patch("backend.gemini.urlopen", side_effect=respond):
                    failed = runner.invoke(args=["build-rag-index"])
                    self.assertEqual(failed.exit_code, 1, failed.output)
                    self.assertIn("요청한 문서 수", failed.output)
                    self.assertEqual(output.read_text(encoding="utf-8"), watermark)
                    interrupted = False
                    completed = runner.invoke(args=["build-rag-index"])
                    self.assertEqual(completed.exit_code, 0, (completed.output, completed.exception))
                    rebuilt = runner.invoke(args=["build-rag-index"])
                    self.assertEqual(rebuilt.exit_code, 0, rebuilt.output)

            self.assertEqual(requests, [rag_index.BATCH_SIZE, 1, 1])
            wait.assert_called_once_with(16)
            index = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(index["dimensions"], EMBEDDING_DIMENSIONS)
            self.assertEqual([chunk["post_id"] for chunk in index["chunks"]], [d["post_id"] for d in docs])
            self.assertEqual([chunk["source_url"] for chunk in index["chunks"]], [d["source_url"] for d in docs])

    def test_rate_limit_retries_only_when_wait_is_short(self):
        def rate_limit(details):
            response = io.BytesIO(json.dumps({"error": {"details": details}}).encode())
            return GeminiRateLimit(HTTPError(BATCH_EMBEDDING_ENDPOINT, 429, "limited",
                                             {"Retry-After": "25"}, response))

        retry = rate_limit([{"retryDelay": "35.5s"}])
        with patch("backend.rag_index.embed_documents", side_effect=[retry, [[1.0]]]) as embed:
            with patch("backend.rag_index.sleep") as wait:
                self.assertEqual(rag_index.embed_batch(["본문"], 16), [[1.0]])
                self.assertEqual(embed.call_count, 2)
                wait.assert_called_once_with(36)

        daily = rate_limit([{"violations": [{"quotaId": "EmbedContentRequestsPerDayPerProject"}]}])
        with patch("backend.rag_index.embed_documents", side_effect=daily) as embed:
            with patch("backend.rag_index.sleep") as wait:
                with self.assertRaises(click.ClickException):
                    rag_index.embed_batch(["본문"], 16)
                embed.assert_called_once()
                wait.assert_not_called()
