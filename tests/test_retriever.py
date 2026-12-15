"""rag/retriever.py 규칙 검증. 실행: python -m unittest tests.test_retriever -v

숫자 3개짜리 가짜 벡터를 쓴다. 손으로 계산한 값과 비교할 수 있고, API 키가 없어도 돌아간다.
벡터의 세 자리를 [React, 백엔드, RAG]와 관련된 정도라고 생각하면 읽기 쉽다.
"""
import json
import math
import unittest

import db
from rag import retriever


class CosineTest(unittest.TestCase):
    def test_hand_calculated_value(self):
        # a·b = 1×1 + 0×1 + 1×0 = 1,  |a| = |b| = √2  →  1 / (√2 × √2) = 0.5
        self.assertAlmostEqual(retriever.cosine_similarity([1, 0, 1], [1, 1, 0]), 0.5)

    def test_same_right_angle_and_opposite_direction(self):
        self.assertAlmostEqual(retriever.cosine_similarity([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertAlmostEqual(retriever.cosine_similarity([1, 0, 0], [0, 1, 0]), 0.0)
        self.assertAlmostEqual(retriever.cosine_similarity([1, 0, 0], [-1, 0, 0]), -1.0)

    def test_length_does_not_matter_only_direction(self):
        self.assertAlmostEqual(retriever.cosine_similarity([1, 2, 3], [10, 20, 30]), 1.0)

    def test_zero_vector_is_zero(self):
        self.assertEqual(retriever.cosine_similarity([0, 0, 0], [1, 2, 3]), 0.0)

    def test_different_length_raises(self):
        with self.assertRaises(ValueError):
            retriever.cosine_similarity([1, 2], [1, 2, 3])


class RetrieveTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_schema(self.conn)
        for i, title in [(1, "React 할 일 앱"), (2, "Spring 쇼핑몰"), (3, "RAG 챗봇")]:
            self.conn.execute("INSERT INTO posts (id, title, body, author, created_at) VALUES (?, ?, 'b', 'a', '2026-12-01')", (i, title))
        self.add(1, 1, [1, 0, 0])
        self.add(2, 1, [0, 1, 0], index=1)   # 같은 글의 다른 조각: React 질문과는 관련 없음
        self.add(3, 2, [0.6, 0.8, 0])
        self.add(4, 3, [0, 0, 1])
        self.add(5, 3, None, index=1)        # 아직 임베딩하지 않은 조각

    def tearDown(self):
        self.conn.close()

    def add(self, chunk_id, post_id, vector, index=0):
        self.conn.execute(
            "INSERT INTO chunks (id, post_id, kind, chunk_index, text, embedding) VALUES (?, ?, 'post', ?, 't', ?)",
            (chunk_id, post_id, index, json.dumps(vector) if vector else None),
        )

    def test_top_k_is_sorted_and_limited(self):
        r = retriever.retrieve(self.conn, [1, 0, 0], min_score=0.5, k=2)
        self.assertEqual([h.chunk_id for h in r.hits], [1, 3])
        self.assertAlmostEqual(r.hits[1].score, 0.6)

    def test_chunks_without_embedding_are_skipped(self):
        r = retriever.retrieve(self.conn, [1, 0, 0], min_score=0.5, k=10)
        self.assertNotIn(5, [h.chunk_id for h in r.hits])

    def test_post_appears_once_with_its_best_score(self):
        # 글 1은 조각이 2개(1.0, 0.0)지만 출처에는 한 번만, 최고점 1.0으로 나온다
        r = retriever.retrieve(self.conn, [1, 0, 0], min_score=0.5, k=10)
        self.assertEqual([p.post_id for p in r.posts], [1, 2, 3])
        self.assertAlmostEqual(r.posts[0].score, 1.0)

    def test_insufficient_when_best_score_is_below_threshold(self):
        # 세 방향 모두와 어중간한 질문: 1등은 글 2, 점수 (0.6 + 0.8) / √3 ≈ 0.808
        query = [1, 1, 1]
        self.assertFalse(retriever.retrieve(self.conn, query, min_score=0.80).insufficient)
        weak = retriever.retrieve(self.conn, query, min_score=0.85)
        self.assertTrue(weak.insufficient)
        self.assertAlmostEqual(weak.best_score, 1.4 / math.sqrt(3))
        self.assertEqual(weak.posts[0].post_id, 2)   # 근거가 부족해도 "가장 가까운 글"은 보여 줄 수 있어야 한다

    def test_no_embedded_chunks_is_insufficient(self):
        self.conn.execute("UPDATE chunks SET embedding = NULL")
        r = retriever.retrieve(self.conn, [1, 0, 0], min_score=0.5)
        self.assertEqual((r.hits, r.best_score, r.insufficient), ([], None, True))

    def test_min_score_is_required(self):
        with self.assertRaises(TypeError):
            retriever.retrieve(self.conn, [1, 0, 0])


if __name__ == "__main__":
    unittest.main()
