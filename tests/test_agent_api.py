"""/api/agent/run 입력 검증. 실행: python -m unittest tests.test_agent_api -v"""
import unittest

from app import MAX_REQUEST, app


class AgentApiTest(unittest.TestCase):
    def post(self, **body):
        r = app.test_client().post("/api/agent/run", json=body)
        return r.status_code, r.get_json()["error"]["code"]

    def test_bad_input_is_rejected(self):
        page = {"type": "list"}
        cases = [
            {"page": page},
            {"request": "  ", "page": page},
            {"request": 3, "page": page},
            {"request": "가" * (MAX_REQUEST + 1), "page": page},
            {"request": "질문"},
            {"request": "질문", "page": {"type": "admin"}},
            {"request": "질문", "page": {"type": "detail"}},
            {"request": "질문", "page": {"type": "detail", "post_id": "8"}},
            {"request": "질문", "page": {"type": "detail", "post_id": True}},
        ]
        for body in cases:
            with self.subTest(body=str(body)[:60]):
                self.assertEqual(self.post(**body), (400, "invalid_input"))

    def test_not_json(self):
        r = app.test_client().post("/api/agent/run", data="질문")
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (400, "invalid_json"))

    def test_unknown_mode(self):
        self.assertEqual(self.post(request="질문", page={"type": "list"}, mode="hack"), (400, "invalid_input"))


if __name__ == "__main__":
    unittest.main()
