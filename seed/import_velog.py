"""내 velog 글을 읽어 seed/velog_posts.json 으로 저장한다 (velog 에는 아무것도 쓰지 않는다).

실행: .venv\\Scripts\\python seed\\import_velog.py
velog 공개 GraphQL API(v2.velog.io/graphql)로 글 목록과 본문을 읽기만 한다.
결과 파일은 레포에 커밋해 두므로, seed.py 는 인터넷 없이도 돌아간다.
"""
import json
import sys
import urllib.request
from pathlib import Path

USERNAME = "evoluzine"
API = "https://v2.velog.io/graphql"
OUT = Path(__file__).with_name("velog_posts.json")

# 블로그 메타 태그는 게시판 주제 분석(주간 리포트 등)을 흐리므로 뺀다
DROP_TAGS = {"13기", "SW-AI", "정글", "크래프톤"}
# 표기만 다른 태그는 하나로 맞춘다
RENAME_TAGS = {"c언어": "C", "debugging": "디버깅", "python": "Python", "github": "GitHub"}

LIST_QUERY = """
query Posts($username: String, $cursor: ID, $limit: Int) {
  posts(username: $username, cursor: $cursor, limit: $limit) { id url_slug }
}"""
POST_QUERY = """
query Post($username: String, $url_slug: String) {
  post(username: $username, url_slug: $url_slug) { title body released_at tags url_slug }
}"""


def gql(query: str, variables: dict) -> dict:
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "ai-forum-seed/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        payload = json.load(res)
    if payload.get("errors"):
        raise RuntimeError(payload["errors"])
    return payload["data"]


def clean_tags(tags: list[str]) -> list[str]:
    out = []
    for t in tags:
        t = RENAME_TAGS.get(t, t)
        if t not in DROP_TAGS and t not in out:
            out.append(t)
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    # 글 목록 (cursor 로 페이지를 넘긴다)
    slugs, cursor = [], None
    while True:
        page = gql(LIST_QUERY, {"username": USERNAME, "cursor": cursor, "limit": 50})["posts"]
        if not page:
            break
        slugs += [p["url_slug"] for p in page]
        cursor = page[-1]["id"]

    posts = []
    for slug in slugs:
        p = gql(POST_QUERY, {"username": USERNAME, "url_slug": slug})["post"]
        posts.append({
            "title": p["title"],
            "body": p["body"],
            "author": USERNAME,
            "tags": clean_tags(p["tags"]),
            "created_at": p["released_at"],
            "url": f"https://velog.io/@{USERNAME}/{p['url_slug']}",
        })
        print(f"{len(posts):2d}. {p['title']}")

    posts.sort(key=lambda x: x["created_at"])
    OUT.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(posts)}개 저장 → {OUT}")


if __name__ == "__main__":
    main()
