"""나눠 받는 답(posts, sections) 검증. 실행: python -m unittest tests.test_agent_shape -v

LLM만 가짜다. "LLM이 이런 모양으로 답했다"는 대본을 주고, 서버가 화면에 넘기는 모양을 본다.
"""
import json

from rag.answer import INSUFFICIENT
from tests.test_agent import DETAIL, AgentTestCase, use


def done(answer="답이에요", posts=(), sections=(), sufficient=True):
    """새 모양의 마지막 답: posts는 [(글 번호, 이유)], sections는 [(갈래, [항목])]"""
    return {"reason": "충분해서", "tool": "finish", "args": "", "sufficient": sufficient, "answer": answer,
            "posts": [{"id": i, "why": why} for i, why in posts],
            "sections": [{"title": t, "items": list(items)} for t, items in sections]}


class ShapeTest(AgentTestCase):
    def test_why_goes_to_each_reference(self):
        self.script("board_qa", use("search_posts", query="React"), done("1개 찾았어요", [(1, " 할 일 앱이에요 ")]))
        _, data = self.run_api("React 프로젝트 찾아줘")
        self.assertEqual((data["answer"], data["sections"]), ("1개 찾았어요", []))
        self.assertEqual([(r["id"], r["title"], r["why"]) for r in data["references"]], [(1, "React 할 일 앱", "할 일 앱이에요")])

    def test_made_up_post_is_dropped_and_duplicate_keeps_first(self):
        self.script("board_qa", use("search_posts", query="React"), done("찾았어요", [(999, "지어낸 글"), (1, "처음"), (1, "두 번째")]))
        _, data = self.run_api()
        self.assertEqual([(r["id"], r["why"]) for r in data["references"]], [(1, "처음")])

    def test_only_made_up_posts_means_insufficient(self):
        self.script("board_qa", use("search_posts", query="React"), done("지어낸 답", [(999, "없는 글")], [("갈래", ["항목"])]))
        _, data = self.run_api()
        self.assertEqual((data["insufficient"], data["answer"], data["sections"], data["references"]), (True, INSUFFICIENT, [], []))

    def test_sections_are_cleaned(self):
        many = [(f"갈래{i}", ["항목"]) for i in range(9)]
        self.script("board_qa", use("get_post", post_id=1),
                    done("정리했어요", [(1, "")], [(" 기술 스택 ", [" React ", "", "  "]), ("빈 갈래", ["", " "]), *many]))
        _, data = self.run_api("기술 스택 정리해줘", DETAIL)
        self.assertEqual(data["sections"][0], {"title": "기술 스택", "items": ["React"]})
        self.assertNotIn("빈 갈래", [s["title"] for s in data["sections"]])
        self.assertEqual(len(data["sections"]), 4)   # agent.MAX_SECTIONS
        self.assertEqual(data["references"][0]["why"], "")

    def test_sections_without_answer_is_still_an_answer(self):
        # 실제로 있었던 일: 기술 스택을 물었더니 answer는 비우고 sections만 채웠다
        self.script("board_qa", use("get_post", post_id=1), done("", [(1, "")], [("기술 스택", ["React"])]))
        _, data = self.run_api("기술 스택 정리해줘", DETAIL)
        self.assertEqual((data["insufficient"], data["answer"], len(data["sections"])), (False, "", 1))

    def test_log_keeps_the_whole_answer_as_text(self):
        self.script("board_qa", use("search_posts", query="React"), done("1개 찾았어요", [(1, "할 일 앱이에요")], [("기술", ["React"])]))
        self.run_api()
        self.assertEqual(self.last_run()["final_answer"], "1개 찾았어요\n- React 할 일 앱: 할 일 앱이에요\n[기술]\n- React")

    def test_schema_asks_for_posts_and_sections(self):
        self.script("board_qa", use("search_posts", query="React"), done("있어요", [(1, "")]))
        self.run_api()
        from agent import prompts
        schema = prompts.decide_schema(["finish"])
        self.assertEqual(schema["required"][-2:], ["posts", "sections"])
        self.assertNotIn("post_ids", schema["properties"])
