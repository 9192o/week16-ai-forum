from transformers import AutoTokenizer

from rag.document import clean_body, FENCE_RE
from rag.config import EMBED_MODEL, TARGET_TOKENS, MAX_TOKENS

tokenizer = AutoTokenizer.from_pretrained(EMBED_MODEL)

def count_tokens(text):
    return len(tokenizer.tokenize(text))

def count_tokens(text):
    return len(tokenizer.tokenize(text))

def split_long(block):
    pieces, cur = [], []
    for line in block.split("\n"):
        if cur and count_tokens("\n".join(cur + [line])) > MAX_TOKENS:
            pieces.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        pieces.append("\n".join(cur))
    return pieces

def split_blocks(body):
    # 본문을 "덩어리" 리스트로: 코드 블록은 통째로 하나, 나머지는 빈 줄(문단) 기준
    blocks = []
    for i, part in enumerate(FENCE_RE.split(body)):
        if i % 2 == 1:                                    # 홀수 칸 = 코드 블록
            candidates = [part]
        else:
            candidates = [b.strip() for b in part.split("\n\n") if b.strip()]
        for b in candidates:
            if count_tokens(b) > MAX_TOKENS:
                print(f"[경고] {count_tokens(b)}토큰짜리 덩어리를 줄 단위로 나눔")
                blocks += split_long(b)
            else:
                blocks.append(b)
    return blocks


def pack(blocks):
    # 덩어리를 차례로 담다가, 다음 덩어리를 넣으면 목표를 넘을 때 chunk 하나를 닫는다
    chunks, cur, cur_tokens = [], [], 0
    for b in blocks:
        n = count_tokens(b)
        if cur and cur_tokens + n > TARGET_TOKENS:
            chunks.append(cur)
            # overlap: 방금 닫은 chunk의 마지막 덩어리를 다음 chunk 앞에 겹쳐 넣기
            # 단, 겹친 것 + 다음 덩어리가 목표 이하일 때만 (큰 코드 블록이 두 번 들어가는 것 방지)
            last = cur[-1]
            last_n = count_tokens(last)
            if last_n + n <= TARGET_TOKENS:
                cur, cur_tokens = [last], last_n
            else:
                cur, cur_tokens = [], 0
        cur.append(b)
        cur_tokens += n
    if cur:
        chunks.append(cur)
    return ["\n\n".join(c) for c in chunks]


def make_header(post):
    return f"제목: {post['title']}\n태그: {', '.join(post['tags'])}"


def make_chunks(post):
    # post = fetch_post()가 주는 모양 (id, title, tags, body, comments)
    chunks = []
    for content in pack(split_blocks(clean_body(post["body"]))):
        chunks.append({"post_id": post["id"], "kind": "body", "ord": len(chunks), "content": content})

    # 댓글: "작성자: 내용" 한 줄 = 덩어리
    lines = [f"{c['author']}: {clean_body(c['body'])}" for c in post["comments"]]
    for content in pack(lines):
        chunks.append({"post_id": post["id"], "kind": "comment", "ord": len(chunks), "content": content})
    return chunks


def embed_text(post, chunk):
    # 임베딩 모델에 넣을 최종 글: 접두어 + 머리말 + 종류 + 내용
    label = "본문" if chunk["kind"] == "body" else "댓글"
    return f"passage: {make_header(post)}\n[{label}]\n\n{chunk['content']}"


if __name__ == "__main__":
    from db import get_conn
    from routes.posts import fetch_post

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM posts ORDER BY id")
        posts = [fetch_post(cur, row["id"]) for row in cur.fetchall()]

    sizes, over = [], 0
    for post in posts:
        for ch in make_chunks(post):
            n = count_tokens(embed_text(post, ch)) + 2   # +2 = 모델이 붙이는 특수 토큰
            sizes.append(n)
            over += n > 512
    sizes.sort()
    print(f"글 {len(posts)}개 → chunk {len(sizes)}개 / 512 초과 {over}개")
    print(f"chunk 토큰 수(머리말 포함): 최소 {sizes[0]}, 중간 {sizes[len(sizes)//2]}, 최대 {sizes[-1]}")

    post = max(posts, key=lambda p: len(p["body"]))
    chunks = make_chunks(post)
    print(f"\n=== 예시: {post['title']} → {len(chunks)}개")
    for ch in chunks[:3]:
        print(f"--- [{ch['kind']} {ch['ord']}] {count_tokens(ch['content'])}토큰")
        print(ch["content"][:120].replace("\n", " "), "...")