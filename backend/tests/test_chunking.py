import pytest

from app.rag.chunking import MAX_CHUNK_TOKENS, chunk_comment, chunk_post


def test_short_posts_and_each_comment_keep_their_source():
    body = "리스트에 값을 넣습니다.\n\n```python\nitems.append(1)\n```"
    post, = chunk_post(10, "리스트", ["python"], body, count_tokens=len)
    assert (post.post_id, post.comment_id) == (10, None)
    assert body[post.start:post.end] == body
    assert post.embedding_text == f"리스트\npython\n\n{body}"

    comments = [
        chunk_comment(10, comment_id, "리스트", body, count_tokens=len)[0]
        for comment_id in (20, 21)
    ]
    assert [(item.post_id, item.comment_id) for item in comments] == [(10, 20), (10, 21)]
    assert all(item.embedding_text == f"리스트\n\n{body}" for item in comments)


@pytest.mark.parametrize("opening,closing", [
    ("\n\nPython 코드\n", ""),
    ("\r\n\r\n```python\r\n", "```\r\n\r\n추가 설명입니다."),
    ("\n\n~~~python\n", ""),
])
def test_long_documents_split_at_code_boundary_and_preserve_offsets(opening, closing):
    explanation = "원인을 재현합니다."
    code = "def first():\n    print('가')\n" + "async def second():\n    " + "나" * 1000 + "\n"
    body = explanation + opening + code + closing

    chunks = chunk_post(10, "제목", ["태그"], body, count_tokens=len)

    assert body[chunks[1].start:].startswith(opening.lstrip("\r\n"))
    assert any(body[item.start:].startswith("async def second") for item in chunks)
    assert chunks[0].start == 0
    assert chunks[-1].end == len(body)
    assert all(left.end == right.start for left, right in zip(chunks, chunks[1:]))
    for item in chunks:
        assert item.embedding_text == f"제목\n태그\n\n{body[item.start:item.end]}"
        assert len(item.embedding_text) <= MAX_CHUNK_TOKENS


def test_long_metadata_leaves_space_for_the_body():
    body = "본문 " * 200
    chunks = chunk_post(1, "제목" * 400, ["태그"], body, count_tokens=len)

    assert "".join(body[item.start:item.end] for item in chunks) == body
    assert all(len(item.embedding_text) <= MAX_CHUNK_TOKENS for item in chunks)
