"""외부 링크 → 글 초안의 재료(제목, 소개, 태그, 이미지). "AI 초안 만들기"가 쓴다.

    GitHub 저장소  → GitHub API 2번: 저장소 정보(이름·설명·토픽·언어) + README 앞부분
    그 밖의 주소   → HTML의 <title>과 OG 태그(카톡에 링크를 붙이면 뜨는 미리보기 정보)만. 본문은 긁어 오지 않는다

왜 안전장치가 이렇게 많은가:
여기서는 "사용자가 적은 주소"에 우리 서버가 대신 접속한다. 그대로 두면 http://localhost:5000이나 회사 내부 서버 주소를 넣어
밖에서는 볼 수 없는 정보를 우리 서버를 통해 훔쳐볼 수 있다(SSRF 공격). 그래서
1) http/https만 받는다.
2) 주소를 IP로 바꿔 보고, 인터넷에 공개된 IP일 때만 접속한다. localhost·사내망(192.168.x.x 등)은 막는다.
3) 확인한 바로 그 IP로 접속한다. 접속할 때 이름을 다시 물어보면, 그사이 내부 IP로 바꿔치기할 수 있다(DNS rebinding).
4) 다른 주소로 넘겨도(redirect) 넘어간 주소를 처음부터 다시 검사한다.
5) 시간과 크기를 제한한다. 끝없이 긴 응답이나 일부러 느린 서버에 붙잡히지 않게 한다.
"""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import board

TIMEOUT = 5.0            # 초. 접속 한 번, 읽기 한 번에 기다리는 시간
DEADLINE = 10.0          # 초. 주소 하나를 다 읽는 데 쓰는 시간. 1바이트씩 천천히 보내는 서버는 TIMEOUT만으로 못 막는다
MAX_BYTES = 512 * 1024   # 필요한 정보는 HTML 앞부분에 있다. 넘는 만큼은 읽지 않고 버린다
MAX_REDIRECTS = 3
README_CHARS = 4000      # LLM에게 줄 README 길이(비용). 프로젝트 소개는 보통 맨 앞에 있다
HEADERS = {"User-Agent": "portfolio-board", "Accept-Encoding": "identity"}  # 압축하지 않고 보내 달라고 한다


class LinkError(Exception):
    """링크를 읽지 못한 이유. message는 링크 칸 아래에 그대로 보여 준다."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Material:
    """초안의 재료. 링크에 실제로 있던 내용만 담는다."""
    source: str                    # 'github' 또는 'web'
    name: str = ""
    description: str = ""
    author: str = ""
    tags: list[str] = field(default_factory=list)
    readme: str = ""
    image: str = ""


# ---------------------------------------------------------------- 안전하게 접속하기

def public_ip(host: str, port: int) -> str:
    """이름을 IP로 바꾸고, 공개된 IP인지 확인한다. IPv4만 쓴다: 확인할 주소 종류가 적을수록 빈틈도 적다."""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise LinkError("unreachable", "주소를 찾을 수 없어요. 주소가 맞는지 확인해 주세요.") from None
    # 여러 IP 중 하나라도 내부 주소면 막는다. 공개 IP와 내부 IP를 섞어 두는 속임수가 있다.
    for ip in map(ipaddress.ip_address, found):
        if not ip.is_global or ip.is_multicast:
            raise LinkError("blocked", "인터넷에 공개된 주소만 읽을 수 있어요.")
    return sorted(found)[0]


def _request(url: str, headers: dict) -> tuple[int, http.client.HTTPMessage, bytes]:
    """주소 하나를 한 번 읽는다. redirect는 따라가지 않고 그대로 돌려준다."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:   # 포트가 숫자가 아닌 경우 등
        raise LinkError("invalid_url", "주소 형식이 올바르지 않아요.") from None
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        raise LinkError("invalid_url", "http:// 또는 https://로 시작하는 주소만 읽을 수 있어요.")

    ip = public_ip(host, port)
    end = time.monotonic() + DEADLINE
    sock = None
    try:
        sock = socket.create_connection((ip, port), timeout=TIMEOUT)   # 이름이 아니라 방금 확인한 IP로 접속한다
        if parts.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)  # 인증서는 이름으로 확인한다
        conn = http.client.HTTPConnection(host, port)
        conn.sock = sock
        target = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~") + (f"?{quote(parts.query, safe='/%:@!$&()*+,;=~?')}" if parts.query else "")
        conn.request("GET", target, headers={**HEADERS, **headers, "Host": parts.netloc.encode("idna").decode()})
        response = conn.getresponse()
        body = b""
        while len(body) < MAX_BYTES and time.monotonic() < end:
            part = response.read1(64 * 1024)
            if not part:
                break
            body += part
        return response.status, response.headers, body[:MAX_BYTES]
    except TimeoutError:
        raise LinkError("timeout", "링크가 너무 느려서 읽지 못했어요.") from None
    except (OSError, UnicodeError, http.client.HTTPException):   # 연결 거부, 인증서 오류, 엉뚱한 응답
        raise LinkError("unreachable", "링크에 접속하지 못했어요. 주소가 맞는지 확인해 주세요.") from None
    finally:
        if sock:
            sock.close()


def fetch(url: str, headers: dict | None = None) -> tuple[int, http.client.HTTPMessage, bytes, str]:
    """redirect를 따라가며 읽는다. 넘어간 주소도 _request가 처음부터 다시 검사한다."""
    for _ in range(MAX_REDIRECTS + 1):
        status, got, body = _request(url, headers or {})
        if status not in (301, 302, 303, 307, 308) or not got.get("Location"):
            return status, got, body, url
        url = urljoin(url, got["Location"])
    raise LinkError("unreachable", "링크가 다른 주소로 너무 여러 번 넘어가요.")


# ---------------------------------------------------------------- GitHub 저장소

GITHUB = re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)", re.I)


def _github_api(path: str, accept: str) -> tuple[int, bytes]:
    status, headers, body, _ = fetch(f"https://api.github.com/repos/{path}", {"Accept": accept})
    if status == 429 or (status == 403 and headers.get("X-RateLimit-Remaining") == "0"):
        raise LinkError("rate_limited", "GitHub에서 정보를 가져올 수 있는 횟수(1시간에 60번)를 다 썼어요. 잠시 뒤 다시 시도해 주세요.")
    return status, body


def readme_image(readme: str, repo: str) -> str:
    """README에 나오는 첫 그림. 실제 화면 캡처인 경우가 많아 썸네일로 알맞다. 배지(빌드 상태 같은 작은 그림)는 건너뛴다."""
    for markdown, html in re.findall(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)|<img[^>]+?src=[\"']([^\"']+)", readme, re.I):
        src = unescape(markdown or html)
        path = urlsplit(src).path.lower()
        if "badge" in src.lower() or not (path.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")) or "/user-attachments/" in path):
            continue
        # README의 그림 주소는 "docs/main.png"처럼 저장소 안의 위치일 때가 많다 → 누구나 열 수 있는 주소로 바꾼다
        url = urljoin(f"https://raw.githubusercontent.com/{repo}/HEAD/", src.lstrip("/") if not src.startswith("//") else src)
        return re.sub(r"^(https://github\.com/[^/]+/[^/]+)/blob/", r"\1/raw/", url)
    return ""


def clean_readme(readme: str) -> str:
    """그림과 HTML 태그를 뺀다. 내용은 없으면서 LLM에게 줄 글자 수만 차지한다."""
    text = re.sub(r"<!--.*?-->|\[?!\[[^\]]*\]\([^)]*\)(?:\]\([^)]*\))?|</?[a-zA-Z][^>]*>", "", readme, flags=re.S)
    return re.sub(r"\n\s*\n+", "\n\n", unescape(text)).strip()[:README_CHARS]


def read_github(owner: str, name: str) -> Material:
    name = name.removesuffix(".git")
    status, body = _github_api(f"{owner}/{name}", "application/vnd.github+json")
    if status != 200:   # 비공개 저장소도 GitHub은 "없음(404)"으로 답한다. 있는지 없는지조차 알려 주지 않으려는 것이다
        raise LinkError("not_found", "저장소를 읽지 못했어요. 비공개 저장소이거나 주소가 맞지 않을 수 있어요.")
    info = json.loads(body)
    status, body = _github_api(f"{owner}/{name}/readme", "application/vnd.github.raw+json")
    readme = body.decode("utf-8", "replace") if status == 200 else ""   # README가 없는 저장소도 있다
    material = Material(
        source="github", name=info["name"], description=info.get("description") or "", author=info["owner"]["login"],
        tags=[t for t in [info.get("language"), *info.get("topics", [])] if t], readme=clean_readme(readme),
        # README에 그림이 없으면 GitHub이 저장소마다 만들어 주는 대표 이미지를 쓴다
        image=readme_image(readme, info["full_name"]) or f"https://opengraph.githubassets.com/1/{info['full_name']}",
    )
    if not (material.description or material.readme):
        raise LinkError("no_content", "저장소에 설명과 README가 없어서 초안을 쓸 내용이 없어요.")
    return material


# ---------------------------------------------------------------- 배포 주소 (OG 태그)

class _Head(HTMLParser):
    """<title>과 <meta>만 모은다."""

    def __init__(self):
        super().__init__()
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("content"):
            self.meta.setdefault((a.get("property") or a.get("name") or "").lower(), a["content"].strip())
        self._in_title = tag == "title" and not self.title   # 본문 그림(svg) 안의 <title>은 무시한다

    def handle_data(self, data):
        if self._in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False


def _decode(body: bytes, headers) -> str:
    declared = headers.get_content_charset() or (m[1].decode() if (m := re.search(rb"charset=[\"']?([\w-]+)", body[:2048], re.I)) else "utf-8")
    try:
        return body.decode(declared, "replace")
    except LookupError:   # 세상에 없는 인코딩 이름을 적은 페이지
        return body.decode("utf-8", "replace")


def read_web(url: str) -> Material:
    status, headers, body, final_url = fetch(url, {"Accept": "text/html"})
    if status != 200:
        raise LinkError("not_found", f"페이지를 읽지 못했어요. 주소가 바뀌었거나 로그인이 필요한 페이지일 수 있어요({status}).")
    if headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
        raise LinkError("no_content", "웹 페이지가 아니라서 읽을 수 없어요.")
    head = _Head()
    head.feed(_decode(body, headers))
    meta = head.meta
    description = meta.get("og:description") or meta.get("description") or meta.get("twitter:description") or ""
    if not description:
        # 제목만으로 초안을 쓰게 하면 LLM이 나머지를 지어낸다. 소개가 없으면 만들지 않는다.
        raise LinkError("no_content", "페이지에 소개 정보(OG 태그)가 없어서 초안을 쓸 내용이 없어요.")
    image = meta.get("og:image") or meta.get("twitter:image") or ""
    return Material(source="web", name=(meta.get("og:title") or head.title).strip(), description=description,
                    image=urljoin(final_url, image) if image else "")


def read(url: str) -> Material:
    github = GITHUB.match(url)
    material = read_github(*github.groups()) if github else read_web(url)
    if len(material.image) > board.LIMITS["url"] or not board.is_http_url(material.image):
        material.image = ""
    return material
