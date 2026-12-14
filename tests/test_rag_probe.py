import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app import create_app
from backend.gemini import EMBEDDING_DIMENSIONS, EMBEDDING_ENDPOINT


class RagProbeTests(unittest.TestCase):
    def test_probe_requests_search_vectors_and_displays_computed_scores(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app({"TESTING": True, "DATABASE": Path(directory) / "test.sqlite3"})
            responses = [
                io.BytesIO(json.dumps({"embedding": {
                    "values": vector + [0] * (EMBEDDING_DIMENSIONS - len(vector)),
                }}).encode())
                for vector in ([2, 0], [3, 0], [0, 4])
            ]
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
                with patch("backend.gemini.urlopen", side_effect=responses) as fetch:
                    result = app.test_cli_runner().invoke(args=["rag-embedding-check"])

        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn(f"벡터 차원: {EMBEDDING_DIMENSIONS}", result.output)
        self.assertIn("파드 네트워킹: 1.0000", result.output)
        self.assertIn("퀵 정렬: 0.0000", result.output)
        self.assertEqual(fetch.call_count, 3)
        for call, prefix in zip(fetch.call_args_list, ("task: search result | query: ", "title: 파드 네트워킹", "title: 퀵 정렬")):
            request = call.args[0]
            self.assertEqual(request.full_url, EMBEDDING_ENDPOINT)
            payload = json.loads(request.data)
            self.assertEqual(payload["output_dimensionality"], EMBEDDING_DIMENSIONS)
            self.assertTrue(payload["content"]["parts"][0]["text"].startswith(prefix))
