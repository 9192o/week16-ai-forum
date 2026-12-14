import unittest

from backend.rag_chunks import MAX_SIZE, OVERLAP_SIZE, chunk_documents, embedding_text


class RagChunkTests(unittest.TestCase):
    def test_chunks_keep_sections_fences_table_headers_and_source_links(self):
        code_lines = [f"  execute_step_{i:03d}('코드 샘플')" for i in range(110)]
        table_rows = [f"| 행-{i:03d} | 설명입니다 |" for i in range(140)]
        table_header = "| 이름 | 내용 |\n| --- | --- |"
        paragraph = "가" * 950 + "겹치는 근거"
        other = "나" * 600
        comment = "댓글에서만 찾을 수 있는 해결책"
        document = {
            "post_id": 42, "title": "실습", "tags": ["검색태그"], "comments": [comment],
            "detail_url": "/posts/42", "source_url": "https://example.org/article",
            "body": "\n\n".join([
                "## 설명", paragraph, other, "## 코드",
                "```python\n# 예시 제목\n" + "\n".join(code_lines) + "\n```",
                "## 표", table_header + "\n" + "\n".join(table_rows),
                "## 마지막", "새 절 시작",
            ]),
        }
        chunks = list(chunk_documents([document]))
        self.assertEqual(chunks, list(chunk_documents([document])))
        self.assertEqual([chunk["chunk_id"] for chunk in chunks], [f"42:{i}" for i in range(1, len(chunks) + 1)])
        self.assertTrue(all(len(chunk["text"]) <= MAX_SIZE for chunk in chunks))
        self.assertTrue(all(chunk["detail_url"] == "/posts/42" and chunk["source_url"] == document["source_url"]
                            for chunk in chunks))
        explanation = [chunk["text"] for chunk in chunks if chunk["section"] == "설명"]
        self.assertEqual(explanation[1], paragraph[-OVERLAP_SIZE:] + "\n\n" + other)
        self.assertEqual([chunk["text"] for chunk in chunks if chunk["section"] == "마지막"],
                         ["새 절 시작"])

        code = [chunk["text"] for chunk in chunks if chunk["section"] == "코드" and "```python" in chunk["text"]]
        self.assertGreater(len(code), 1)
        code_contents = [text[text.index("```python\n"):].splitlines()[1:-1] for text in code]
        self.assertEqual([line for lines in code_contents for line in lines], ["# 예시 제목", *code_lines])
        self.assertTrue(all(text.endswith("\n```") for text in code))

        tables = [chunk["text"] for chunk in chunks if chunk["section"] == "표" and table_header in chunk["text"]]
        self.assertGreater(len(tables), 1)
        self.assertEqual([line for text in tables for line in text.splitlines() if line.startswith("| 행-")], table_rows)
        self.assertEqual(len([chunk for chunk in chunks if chunk["kind"] == "comment"]), 1)
        self.assertEqual(chunks[-1]["text"], comment)
        self.assertIn("태그: 검색태그", embedding_text(chunks[-1]))
        self.assertNotIn("검색태그", embedding_text(chunks[-1], include_tags=False))
