import re

FENCE_RE = re.compile(r"(```.*?```)", re.S)     # 코드블럭 남기기(여러줄)
INLINE_RE = re.compile(r"(`[^`|n]+`)")      # 코드블럭 남기기(한줄)

MD_IMG_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")                 # ![설명](주소)
LINK_RE = re.compile(r"\[((?:[^\[\]]|\[[^\]]*\])+)\]\([^)]*\)")   # [글자](주소), 글자 안에 [..] 한 겹 허용
HTML_IMG_RE = re.compile(r"<img\b[^>]*>", re.I)
BR_RE = re.compile(r"<br\s*/?>", re.I)
TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
BLANK_RE = re.compile(r"\n{3,}")

def _md_img(m):
    alt = m.group(1).strip()
    return f"[이미지]: {alt}]" if alt else "[이미지]"

def strip_html(text):
    text = HTML_IMG_RE.sub("[이미지]", text)
    text = BR_RE.sub("\n", text)
    text = TAG_RE.sub("", text)
    return text

def clean_text(text):
    # 코드 블록이 아닌 부분만 들어온다
    # 마크다운 문법: 한 줄 코드를 감쌀 수 있으니 떼어 내기 전에 처리
    text = MD_IMG_RE.sub(_md_img, text)     # 이미지가 링크보다 먼저 (![..](..)도 [..](..) 모양이라서)
    text = LINK_RE.sub(r"\1", text)         # 글자만 남기고 주소 삭제
    # HTML 태그: 한 줄 코드는 건드리면 안 되니 떼어 낸 뒤 처리
    pieces = INLINE_RE.split(text)
    for i in range(0, len(pieces), 2):      # 짝수 칸 = 코드가 아닌 조각
        pieces[i] = strip_html(pieces[i])
    return BLANK_RE.sub("\n\n", "".join(pieces))


def clean_body(body):
    parts = FENCE_RE.split(body)
    for i in range(0, len(parts), 2):       # 짝수 칸 = 코드 블록이 아닌 부분
        parts[i] = clean_text(parts[i])
    return "".join(parts).strip()


if __name__ == "__main__":
    import json

    posts = json.load(open("seed/velog_posts.json", encoding="utf-8"))
    total_img = 0
    for p in posts:
        before = p["body"]
        after = clean_body(before)
        # 검사 1: 코드 블록이 그대로인가
        assert FENCE_RE.findall(before) == FENCE_RE.findall(after), p["title"]
        for outside in FENCE_RE.split(after)[::2]:
            # 검사 2: 한 줄 코드 밖에 태그가 안 남았나
            assert not TAG_RE.search(INLINE_RE.sub("", outside)), p["title"]
            # 검사 3: 이미지 문법, 링크 주소가 안 남았나
            assert "![" not in outside, p["title"]
            assert "](http" not in outside, p["title"]
        total_img += after.count("[이미지")
    print("글", len(posts), "개 통과 / [이미지] 표시", total_img, "개")

    after = "\n".join(clean_body(p["body"]) for p in posts)
    for word in ("tracemalloc", "PEP 3101", "3주차 학습내용"):
        i = after.find(word)
        print("예:", after[max(0, i - 5): i + 45].replace("\n", " "))