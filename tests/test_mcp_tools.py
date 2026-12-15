"""MCP tool 검증. 실행: python -m unittest tests.test_mcp_tools -v

과제 8장 필수인 입력값 검증, 오류 응답, 호출 로그와 시간 제한을 확인한다.
tool은 다른 스레드에서 DB를 새로 열기 때문에 :memory: 대신 임시 파일 DB를 쓴다(:memory:는 연결마다 다른 DB).
"""
import json
import logging
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

import board
import db
from mcp_tools import tools
from mcp_tools.registry import Registry

POST_ID = {"type": "object", "properties": {"post_id": {"type": "integer", "minimum": 1}}, "required": ["post_id"]}
NO_INPUT = {"type": "object", "properties": {}}


class ToolTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        with closing(self.connect()) as conn:
            db.init_schema(conn)
            for title, tags, day in [
                ("React 할 일 앱", ["React", "TypeScript"], "2026-12-01T09:00:00"),
                ("Spring 쇼핑몰", ["Spring", "MySQL"], "2026-12-10T16:40:00"),
                ("React 게임", ["React"], "2026-12-14T23:30:00"),
            ]:
                board.create_post(conn, {"title": title, "tags": tags, "body": "본문", "author": "정글",
                                         "link_url": "https://example.com"}, created_at=day)
            board.add_comment(conn, 1, {"author": "동료", "body": "좋아요"})

    def connect(self):
        return db.connect(self.path)

    def call(self, name, args=None, registry=tools, **kwargs):
        return registry.call(name, args, connect=self.connect, **kwargs)

    def logs(self):
        with closing(self.connect()) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM tool_logs ORDER BY id")]

    def assertFailed(self, response, code, *fields):
        self.assertFalse(response["ok"], response)
        self.assertEqual(response["error"]["code"], code)
        self.assertTrue(response["error"]["message"])
        self.assertEqual(sorted(response["error"].get("fields", {})), sorted(fields))


class GetPostTest(ToolTestCase):
    def test_returns_body_and_comments(self):
        r = self.call("get_post", {"post_id": 1})
        self.assertTrue(r["ok"])
        self.assertEqual(r["data"]["title"], "React 할 일 앱")
        self.assertEqual(r["data"]["comments"][0]["body"], "좋아요")

    def test_missing_post_is_not_found(self):
        self.assertFailed(self.call("get_post", {"post_id": 999}), "not_found")

    def test_bad_input_is_rejected(self):
        self.assertFailed(self.call("get_post"), "invalid_input", "post_id")
        for bad in ("1", 1.0, True, None, 0, -1):
            with self.subTest(post_id=bad):
                self.assertFailed(self.call("get_post", {"post_id": bad}), "invalid_input", "post_id")


class SearchPostsTest(ToolTestCase):
    def titles(self, **args):
        r = self.call("search_posts", args)
        self.assertTrue(r["ok"], r)
        return [p["title"] for p in r["data"]["posts"]]

    def test_keyword_and_tags(self):
        self.assertEqual(self.titles(query="React"), ["React 게임", "React 할 일 앱"])
        self.assertEqual(self.titles(tags=["react", "typescript"]), ["React 할 일 앱"])
        self.assertEqual(self.titles(query="Svelte"), [])

    def test_english_matches_only_at_word_start(self):
        found = [("RAG 챗봇", "RAG", True), ("chrome.storage에 저장", "RAG", False), ("Django와 MongoDB", "go", False),
                 ("React로 만든", "reac", True), ("MySQL", "SQL", True), ("JavaScript", "script", True),
                 ("웹서버", "서버", True), ("100% 달성", "100%", True), ("1000 달성", "100%", False), ("C++ 코드", "C++", True)]
        for text, term, expected in found:
            with self.subTest(text=text, term=term):
                self.assertIs(board.has_term(text, term), expected)

    def test_date_to_includes_that_day(self):
        self.assertEqual(self.titles(date_from="2026-12-10", date_to="2026-12-14"), ["React 게임", "Spring 쇼핑몰"])
        self.assertEqual(self.titles(date_to="2026-12-10"), ["Spring 쇼핑몰", "React 할 일 앱"])

    def test_limit_keeps_total(self):
        data = self.call("search_posts", {"limit": 1})["data"]
        self.assertEqual((len(data["posts"]), data["total"]), (1, 3))

    def test_bad_input_is_rejected(self):
        cases = [
            ({"keyword": "React"}, ["keyword"]),
            ({"query": "가" * 101}, ["query"]),
            ({"tags": "React"}, ["tags"]),
            ({"tags": ["React", 3, " "]}, ["tags[1]", "tags[2]"]),
            ({"tags": ["a"] * 11}, ["tags"]),
            ({"limit": 11}, ["limit"]),
            ({"date_from": "20261201"}, ["date_from"]),
            ({"date_from": "2026-02-30"}, ["date_from"]),
            ({"date_from": "2026-12-14", "date_to": "2026-12-01"}, ["date_from"]),
            ({"limit": 0, "date_to": "어제"}, ["date_to", "limit"]),  # 여러 개가 틀리면 모두 알려 준다
        ]
        for args, fields in cases:
            with self.subTest(args=args):
                self.assertFailed(self.call("search_posts", args), "invalid_input", *fields)

    def test_input_must_be_object(self):
        self.assertFailed(self.call("search_posts", ["React"]), "invalid_input")


class RegistryTest(ToolTestCase):
    def test_unknown_tool(self):
        self.assertFailed(self.call("delete_post", {"post_id": 1}), "unknown_tool")

    def test_bad_input_never_runs_the_tool(self):
        r, ran = Registry(), []
        r.register("spy", "", POST_ID)(lambda conn, args: ran.append(args) or {})
        self.call("spy", {"post_id": "x"}, registry=r)
        self.assertEqual(ran, [])
        self.call("spy", {"post_id": 1}, registry=r)
        self.assertEqual(ran, [{"post_id": 1}])

    def test_timeout_returns_without_waiting(self):
        r, release, finished = Registry(), threading.Event(), threading.Event()

        def slow(conn, args):
            release.wait(5)
            conn.close()  # 임시 DB 파일을 지울 수 있게
            finished.set()
            return {}
        r.register("slow", "", NO_INPUT, timeout=0.05)(slow)
        self.assertFailed(self.call("slow", registry=r), "timeout")
        self.assertFalse(finished.is_set())  # tool은 아직 도는데 응답은 이미 받았다
        self.assertEqual(self.logs()[0]["status"], "failed")
        release.set()
        self.assertTrue(finished.wait(5))

    def test_crash_detail_goes_to_log_not_to_response(self):
        r = Registry()

        @r.register("broken", "", NO_INPUT)
        def broken(conn, args):
            conn.execute("SELECT * FROM secret_table")
        logging.disable(logging.CRITICAL)  # 일부러 낸 오류라 화면에 찍지 않는다
        self.addCleanup(logging.disable, logging.NOTSET)
        response = self.call("broken", registry=r)
        self.assertFailed(response, "internal_error")
        self.assertNotIn("secret_table", json.dumps(response))
        self.assertIn("secret_table", self.logs()[0]["error"])

    def test_uri_format(self):
        r = Registry()
        r.register("link", "", {"type": "object", "properties": {"url": {"type": "string", "format": "uri"}}})(lambda c, a: a)
        self.assertTrue(self.call("link", {"url": "https://github.com/a/b"}, registry=r)["ok"])
        for bad in ("github.com/a/b", "javascript:alert(1)", ""):
            with self.subTest(url=bad):
                self.assertFailed(self.call("link", {"url": bad}, registry=r), "invalid_input", "url")

    def test_register_rejects_mistakes(self):
        r = Registry()
        r.register("a", "", NO_INPUT)(lambda c, a: {})
        with self.assertRaises(ValueError):
            r.register("a", "", NO_INPUT)
        with self.assertRaises(ValueError):  # maxLength를 잘못 씀
            r.register("b", "", {"type": "object", "properties": {"q": {"type": "string", "maxLen": 3}}})

    def test_list_tools_has_mcp_shape(self):
        listed = {t["name"]: t for t in tools.list_tools()}
        self.assertLessEqual({"search_posts", "get_post"}, set(listed))
        for t in listed.values():
            self.assertEqual(set(t), {"name", "description", "inputSchema"})


class LogTest(ToolTestCase):
    def test_success_and_failure_are_both_logged(self):
        with closing(self.connect()) as conn, conn:
            conn.execute("INSERT INTO agent_runs (id, request) VALUES ('run-1', '질문')")
        ok = self.call("get_post", {"post_id": 1}, run_id="run-1")
        self.call("get_post", {"post_id": 999})
        self.call("get_post", {"post_id": "x"})
        self.call("nope")
        logs = self.logs()
        self.assertEqual([l["status"] for l in logs], ["ok", "failed", "failed", "failed"])
        self.assertEqual((logs[0]["run_id"], logs[0]["error"]), ("run-1", None))
        self.assertEqual(json.loads(logs[0]["input"]), {"post_id": 1})
        self.assertEqual(json.loads(logs[0]["output"]), ok)
        self.assertIsNotNone(logs[0]["duration_ms"])
        self.assertEqual([l["error"].split(":")[0] for l in logs[1:]], ["not_found", "invalid_input", "unknown_tool"])


if __name__ == "__main__":
    unittest.main()
