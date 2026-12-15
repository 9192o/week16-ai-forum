"""AI 초안 만들기 검증: 링크 읽기(안전장치 포함)와 /api/draft. 실행: python -m unittest tests.test_draft -v

인터넷과 OpenAI를 쓰지 않는다. 접속하는 부분(_request 또는 DNS)만 가짜로 바꾼다.
"""
import json
import unittest
from email.message import Message
from unittest import mock

import link_reader
import llm
from app import app
from link_reader import LinkError
from tests.test_rag import RagTestCase

DRAFT = {"title": "할 일 앱", "body": "할 일을 관리하는 앱입니다.", "tags": ["react", "#Flask", "react"]}
README = """# Todo
[![build](https://img.shields.io/badge/ok.svg)](https://ci) ![badge](https://x.com/badge.png)
<img src="docs/main.png" width="600">
할 일을 관리합니다."""


def page(body, status=200, kind="text/html; charset=utf-8", **headers):
    got = Message()
    for k, v in {"Content-Type": kind, **headers}.items():
        got[k] = v
    return status, got, body if isinstance(body, bytes) else body.encode()


def serve(pages):
    """주소 → 응답 표로 인터넷을 흉내 낸다."""
    return mock.patch("link_reader._request", side_effect=lambda url, headers: pages[url])


def github(info=None, readme=README, status=200, **headers):
    info = {"name": "todo", "full_name": "me/todo", "description": "할 일 앱", "owner": {"login": "me"}, "language": "Python", "topics": ["flask"]} | (info or {})
    api = "https://api.github.com/repos/me/todo"
    return serve({api: page(json.dumps(info), status, "application/json", **headers), f"{api}/readme": page(readme or "", 200 if readme else 404)})


class SafetyTest(unittest.TestCase):
    def assertLinkError(self, code, url):
        with self.assertRaises(LinkError) as e:
            link_reader.fetch(url)
        self.assertEqual(e.exception.code, code)

    def dns(self, *ips):
        return mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", (ip, 80)) for ip in ips])

    def test_private_addresses_are_blocked(self):
        for ip in ("127.0.0.1", "10.0.0.5", "192.168.0.1", "172.16.0.1", "169.254.169.254", "0.0.0.0", "100.64.0.1", "224.0.0.1"):
            with self.subTest(ip=ip), self.dns(ip), mock.patch("socket.create_connection") as connect:
                self.assertLinkError("blocked", "http://innocent.example/")
                connect.assert_not_called()

    def test_one_private_ip_among_public_is_blocked(self):
        with self.dns("93.184.216.34", "127.0.0.1"):
            self.assertLinkError("blocked", "http://mixed.example/")

    def test_connects_to_the_checked_ip(self):
        # 이름으로 다시 접속하면 그사이 내부 IP로 바뀔 수 있다(DNS rebinding)
        with self.dns("93.184.216.34"), mock.patch("socket.create_connection", side_effect=ConnectionRefusedError) as connect:
            self.assertLinkError("unreachable", "http://a.example/")
        self.assertEqual(connect.call_args.args[0], ("93.184.216.34", 80))

    def test_redirect_target_is_checked_again(self):
        real = link_reader._request
        def fake(url, headers):
            return page("", 302, Location="http://127.0.0.1:5000/") if "a.example" in url else real(url, headers)
        with mock.patch("link_reader._request", side_effect=fake), mock.patch("socket.create_connection") as connect:
            self.assertLinkError("blocked", "http://a.example/")
            connect.assert_not_called()

    def test_endless_redirect_stops(self):
        with serve({"http://a.example/": page("", 302, Location="/")}):
            self.assertLinkError("unreachable", "http://a.example/")

    def test_bad_urls(self):
        for url in ("ftp://a.example/", "file:///etc/passwd", "http://me:pw@a.example/", "http://a.example:abc/", "http:///x"):
            with self.subTest(url=url):
                self.assertLinkError("invalid_url", url)


class ReadTest(unittest.TestCase):
    def assertReadFails(self, code, url):
        with self.assertRaises(LinkError) as e:
            link_reader.read(url)
        self.assertEqual(e.exception.code, code)

    def test_github(self):
        for url in ("https://github.com/me/todo", "http://www.github.com/me/todo.git", "https://github.com/me/todo/tree/main/src"):
            with self.subTest(url=url), github():
                m = link_reader.read(url)
                self.assertEqual((m.source, m.name, m.author, m.tags), ("github", "todo", "me", ["Python", "flask"]))
                self.assertEqual(m.image, "https://raw.githubusercontent.com/me/todo/HEAD/docs/main.png")  # 배지는 건너뛴다
                self.assertEqual(m.readme, "# Todo\n\n할 일을 관리합니다.")

    def test_github_without_readme(self):
        with github(readme=None):
            self.assertEqual(link_reader.read("https://github.com/me/todo").image, "https://opengraph.githubassets.com/1/me/todo")
        with github({"description": None}, readme=None):
            self.assertReadFails("no_content", "https://github.com/me/todo")

    def test_github_failures(self):
        with github(status=404):
            self.assertReadFails("not_found", "https://github.com/me/todo")
        with github(status=403, **{"X-RateLimit-Remaining": "0"}):
            self.assertReadFails("rate_limited", "https://github.com/me/todo")

    def test_lookalike_host_is_not_github(self):
        with serve({"https://github.com.evil.example/me/todo": page("<title>x</title>")}):
            self.assertReadFails("no_content", "https://github.com.evil.example/me/todo")

    def test_web_page(self):
        url = "https://a.example/app/"
        html = '<title>제목</title><meta name="description" content="소개 &amp; 설명"><meta property="og:image" content="og.png"><svg><title>그림</title></svg>'
        with serve({url: page(html)}):
            m = link_reader.read(url)
        self.assertEqual((m.name, m.description, m.image), ("제목", "소개 & 설명", "https://a.example/app/og.png"))
        with serve({url: page('<meta charset="euc-kr"><meta name=description content="한글">'.encode("euc-kr"), kind="text/html")}):
            self.assertEqual(link_reader.read(url).description, "한글")

    def test_web_failures(self):
        url = "https://a.example/"
        for code, response in (("no_content", page("<title>Vite + React</title>")), ("no_content", page(b"%PDF", kind="application/pdf")), ("not_found", page("", 404))):
            with self.subTest(code=code), serve({url: response}):
                self.assertReadFails(code, url)

    def test_script_address_is_not_used_as_image(self):
        url = "https://a.example/"
        with serve({url: page('<meta name="description" content="소개"><meta property="og:image" content="javascript:alert(1)">')}):
            self.assertEqual(link_reader.read(url).image, "")


class DraftApiTest(RagTestCase):
    def post(self, link="https://github.com/me/todo"):
        r = app.test_client().post("/api/draft", json={"link_url": link})
        return r.status_code, r.get_json()

    def test_draft(self):
        self.ask.return_value = DRAFT
        with github():
            status, data = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(data["draft"], {
            "source": "github", "title": "할 일 앱", "body": "할 일을 관리하는 앱입니다.", "tags": ["react", "Flask"],
            "author": "me", "thumbnail_url": "https://raw.githubusercontent.com/me/todo/HEAD/docs/main.png"})
        self.assertIn("할 일을 관리합니다.", self.ask.call_args.args[1])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 3)  # 저장은 하지 않는다

    def test_link_failure_goes_to_link_field(self):
        with github(status=404):
            status, data = self.post()
        self.assertEqual((status, data["error"]["code"]), (503, "not_found"))
        self.assertIn("비공개 저장소", data["error"]["fields"]["link_url"])
        self.ask.assert_not_called()   # 읽지 못했으면 AI를 부르지 않는다(비용)

    def test_bad_input_and_ai_failure(self):
        for bad in ("", "abc", None, 3):
            with self.subTest(link=bad):
                status, data = self.post(bad)
                self.assertEqual((status, list(data["error"]["fields"])), (400, ["link_url"]))
        self.ask.side_effect = llm.AIError("no_credit", "크레딧이 부족해요.")
        with github():
            status, data = self.post()
        self.assertEqual((status, data["error"]["code"]), (503, "no_credit"))
