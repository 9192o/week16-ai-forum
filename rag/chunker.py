"""게시글 → RAG 문서 조각(chunk). RAG "미리 해 두기"의 첫 단계.

흐름: 글 하나 → [본문 조각 1~n개] + [댓글 하나당 조각 1개] → chunks 테이블 (embedding은 다음 단계에서 채운다)

왜 자르나: 임베딩은 글 한 덩어리를 벡터 하나로 요약한다. 여러 주제가 섞인 긴 글을 통째로 넣으면
         벡터가 주제들의 "평균"이 되어 흐려지고, 특정 질문과 잘 안 맞는다.
왜 너무 작게는 안 자르나: "가장 오래 걸린 부분입니다." 한 문장만으로는 무슨 이야기인지 알 수 없다.
→ 의미 단위(문단)로 자르되, 정한 크기(MAX_CHARS)까지는 이어 붙이고, 조각마다 제목·태그 머리말을 붙인다.

LangChain 같은 라이브러리 없이 직접 구현했다(과제 조건). 규칙이 단순해서 발표 때 손으로 따라가며 설명할 수 있다.
"""
import re
import sqlite3
from dataclasses import dataclass

# 본문 조각 하나의 최대 글자 수(머리말 제외).
# 왜 500: 우리 글은 132~915자(가운데 값 244자)라서, 대부분은 한 조각으로 끝나고 가장 긴 글(915자)만 2조각이 된다.
#        한 조각이 한두 개 주제만 담을 만큼 작고, 문단 몇 개가 함께 들어갈 만큼 크다.
MAX_CHARS = 500

PARAGRAPH_SEP = "\n\n"


@dataclass
class Chunk:
    post_id: int
    kind: str              # 'post'(본문) 또는 'comment'(댓글) — schema.sql chunks.kind와 같다
    comment_id: int | None  # 댓글 조각일 때만. 답변의 출처를 "몇 번 글의 댓글"까지 보여 줄 수 있다
    chunk_index: int       # 본문 조각의 순서(0부터). 댓글은 하나당 한 조각이라 항상 0
    text: str              # 임베딩할 글자. 머리말 + 내용


def split_paragraphs(body: str) -> list[str]:
    """빈 줄로 문단을 나눈다. 글쓴이가 빈 줄로 나눈 곳 = 생각이 바뀌는 곳이라고 본다."""
    return [p.strip() for p in re.split(r"\n\s*\n", body or "") if p.strip()]


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    """MAX_CHARS보다 긴 문단 하나는 문장 단위로 다시 자른다. 문장도 넘치면(띄어쓰기 없는 긴 글 등) 글자 수로 끊는다.
    왜: 긴 문단 하나 때문에 조각이 한도를 넘으면, 그 조각만 벡터가 흐려지는 같은 문제가 생긴다."""
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n", paragraph) if s.strip()]
    pieces: list[str] = []
    for s in sentences:
        while len(s) > max_chars:          # 최후의 수단: 글자 수로 자른다
            pieces.append(s[:max_chars])
            s = s[max_chars:]
        pieces.append(s)
    return _pack(pieces, max_chars, sep=" ")


def _pack(parts: list[str], max_chars: int, sep: str) -> list[str]:
    """조각들을 순서대로 담다가, 다음 것을 넣으면 max_chars를 넘을 때 새 묶음을 시작한다(앞에서부터 욕심내서 채우기).
    왜 순서대로: 글은 앞뒤 흐름이 있어서, 순서를 섞으면 맥락이 깨진다."""
    groups: list[str] = []
    current = ""
    for part in parts:
        candidate = f"{current}{sep}{part}" if current else part
        if current and len(candidate) > max_chars:
            groups.append(current)
            current = part
        else:
            current = candidate
    if current:
        groups.append(current)
    return groups


def split_body(body: str, max_chars: int = MAX_CHARS) -> list[str]:
    """본문 → 조각 글자 목록. 문단을 단위로 묶고, 너무 긴 문단만 먼저 잘게 나눈다."""
    units: list[str] = []
    for p in split_paragraphs(body):
        units.extend(_split_long(p, max_chars) if len(p) > max_chars else [p])
    return _pack(units, max_chars, sep=PARAGRAPH_SEP)


def post_header(post: dict) -> str:
    """조각마다 붙이는 머리말.
    왜: 두 번째 조각만 떼어 보면 "가장 오래 걸린 부분입니다"처럼 어느 글 이야기인지 알 수 없다.
        제목·태그·글쓴이가 같이 임베딩되어야 "Pintos 글에서 donation은?" 같은 질문에도 걸리고,
        LLM에게 context로 줄 때도 출처가 보인다."""
    tags = ", ".join(post.get("tags") or []) or "없음"
    return f"제목: {post['title']}\n태그: {tags}\n글쓴이: {post['author']}"


def chunks_for_post(post: dict, max_chars: int = MAX_CHARS) -> list[Chunk]:
    """board.get_post()가 돌려주는 글 하나(본문·태그·댓글 포함) → Chunk 목록."""
    header = post_header(post)
    chunks = [
        Chunk(post["id"], "post", None, i, f"{header}\n\n{piece}")
        for i, piece in enumerate(split_body(post["body"], max_chars))
    ]
    # 댓글은 하나씩 따로 조각으로 만든다.
    # 왜: 댓글은 쓴 사람도, 성격(질문·피드백·경험담)도 본문과 다르다. 본문에 섞으면 본문 벡터가 흐려지고,
    #     따로 두면 "이 글에 어떤 피드백이 달렸어?" 같은 질문에 댓글이 직접 걸린다.
    #     댓글은 평균 46자로 짧아서 더 자를 필요는 없다. 글 제목을 앞에 붙여 어느 글의 댓글인지 남긴다.
    for c in post.get("comments") or []:
        text = f"[댓글] 글 제목: {post['title']}\n{c['author']}: {c['body'].strip()}"
        chunks.append(Chunk(post["id"], "comment", c["id"], 0, text))
    return chunks


def rebuild_post_chunks(conn: sqlite3.Connection, post: dict) -> list[Chunk]:
    """글 하나의 chunk를 지우고 새로 만든다(embedding은 NULL — 임베딩 단계에서 채운다).
    왜 고치지 않고 지웠다가 다시 만드나: 글이 바뀌면 문단 경계가 바뀌어 조각 수 자체가 달라질 수 있다.
    어느 조각이 어느 조각으로 바뀌었는지 맞추는 것보다, 글 단위로 통째로 다시 만드는 편이 단순하고 틀릴 일이 없다."""
    chunks = chunks_for_post(post)
    conn.execute("DELETE FROM chunks WHERE post_id = ?", (post["id"],))
    conn.executemany(
        "INSERT INTO chunks (post_id, kind, comment_id, chunk_index, text) VALUES (?, ?, ?, ?, ?)",
        [(c.post_id, c.kind, c.comment_id, c.chunk_index, c.text) for c in chunks],
    )
    return chunks


def rebuild_all(conn: sqlite3.Connection) -> dict[int, list[Chunk]]:
    """모든 글의 chunk를 다시 만든다. 한 트랜잭션으로 묶어서, 중간에 실패하면 예전 상태 그대로 남는다."""
    import board  # Flask 앱 밖(명령줄)에서도 쓰려고 함수 안에서 가져온다

    ids = [r["id"] for r in conn.execute("SELECT id FROM posts ORDER BY id")]
    result: dict[int, list[Chunk]] = {}
    with conn:
        for post_id in ids:
            result[post_id] = rebuild_post_chunks(conn, board.get_post(conn, post_id))
    return result


if __name__ == "__main__":
    # `python -m rag.chunker`: 33개 글을 잘라 chunks 테이블에 넣고 요약을 보여 준다.
    from contextlib import closing

    import db

    with closing(db.connect()) as conn:
        result = rebuild_all(conn)
    body = [c for cs in result.values() for c in cs if c.kind == "post"]
    comments = [c for cs in result.values() for c in cs if c.kind == "comment"]
    multi = {pid: sum(c.kind == "post" for c in cs) for pid, cs in result.items() if sum(c.kind == "post" for c in cs) > 1}
    print(f"글 {len(result)}개 → 본문 조각 {len(body)}개 + 댓글 조각 {len(comments)}개 = {len(body) + len(comments)}개")
    print(f"본문이 2조각 이상인 글: {multi or '없음'}")
