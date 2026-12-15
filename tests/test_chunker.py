"""rag/chunker.py 규칙 검증. 실행: python -m unittest tests.test_chunker -v

외부 라이브러리 없이 표준 unittest만 쓴다(설치할 것이 없게).
"""
import sqlite3
import unittest

import db
from rag import chunker


def para(n: int, ch: str = "가") -> str:
    """길이가 정확히 n자인 문단."""
    return ch * n


def make_post(body: str, comments=None, **kw) -> dict:
    return {"id": 1, "title": "Pintos 회고", "author": "minji_os", "tags": ["C", "OS"], "body": body,
            "comments": comments or [], **kw}


class SplitBodyTest(unittest.TestCase):
    def test_short_post_is_one_chunk(self):
        # 우리 글 대부분(가운데 값 244자)은 한 조각으로 끝나야 한다
        self.assertEqual(len(chunker.split_body(para(244))), 1)

    def test_pintos_layout_splits_into_paragraphs_1_3_and_4_6(self):
        # 실습 문제와 같은 문단 길이: 53, 219, 149, 291, 142, 51
        paragraphs = [para(53, "a"), para(219, "b"), para(149, "c"), para(291, "d"), para(142, "e"), para(51, "f")]
        pieces = chunker.split_body("\n\n".join(paragraphs))
        self.assertEqual(len(pieces), 2)
        self.assertEqual(pieces[0], "\n\n".join(paragraphs[:3]))
        self.assertEqual(pieces[1], "\n\n".join(paragraphs[3:]))

    def test_every_piece_respects_limit_even_with_one_huge_paragraph(self):
        # 문단 하나가 한도보다 길면 문장 → 글자 수 순으로 더 잘라서, 어떤 조각도 한도를 넘지 않는다
        sentences = " ".join(["이것은 긴 문단의 문장입니다."] * 60)   # 약 1000자, 문단 하나
        no_spaces = para(1300)                                      # 띄어쓰기 없는 긴 글
        for body in (sentences, no_spaces):
            pieces = chunker.split_body(body)
            self.assertGreater(len(pieces), 1)
            self.assertTrue(all(len(p) <= chunker.MAX_CHARS for p in pieces))

    def test_empty_body_has_no_pieces(self):
        self.assertEqual(chunker.split_body("  \n\n  "), [])


class ChunksForPostTest(unittest.TestCase):
    def test_every_body_chunk_has_header(self):
        post = make_post("\n\n".join([para(300), para(300)]))
        chunks = [c for c in chunker.chunks_for_post(post) if c.kind == "post"]
        self.assertEqual(len(chunks), 2)
        for i, c in enumerate(chunks):
            self.assertEqual(c.chunk_index, i)
            self.assertTrue(c.text.startswith("제목: Pintos 회고\n태그: C, OS\n글쓴이: minji_os"))

    def test_each_comment_is_its_own_chunk(self):
        post = make_post(para(100), comments=[{"id": 7, "author": "hyun_dev", "body": "도움 됐어요"},
                                              {"id": 8, "author": "jun", "body": "좋아요"}])
        comments = [c for c in chunker.chunks_for_post(post) if c.kind == "comment"]
        self.assertEqual([c.comment_id for c in comments], [7, 8])
        self.assertIn("글 제목: Pintos 회고", comments[0].text)
        self.assertIn("hyun_dev: 도움 됐어요", comments[0].text)


class RebuildTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_schema(self.conn)
        self.conn.execute("INSERT INTO posts (id, title, body, author, created_at) VALUES (1, 't', 'b', 'a', '2026-12-01')")

    def tearDown(self):
        self.conn.close()

    def test_rebuild_replaces_old_chunks(self):
        # 글을 고쳐서 조각 수가 바뀌어도, 예전 조각이 남지 않고 새 조각만 있어야 한다
        chunker.rebuild_post_chunks(self.conn, make_post("\n\n".join([para(400), para(400)])))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], 2)
        chunker.rebuild_post_chunks(self.conn, make_post(para(100)))
        rows = self.conn.execute("SELECT kind, chunk_index, embedding FROM chunks").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("post", 0, None)])


if __name__ == "__main__":
    unittest.main()
