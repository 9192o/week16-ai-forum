"""Agent 루프 검증. 실행: python -m unittest tests.test_agent -v

LLM만 가짜다. 각 테스트가 "LLM이 이렇게 고른다"는 대본을 주고, 우리 코드가 제대로 막고 실행하는지 본다.
tool, 로그, 검색은 모두 진짜 코드다(임시 DB).
"""
import json
from unittest import mock

import board
import llm
from agent import agent, prompts
from app import app
from rag import embedder
from rag.answer import INSUFFICIENT
from tests.test_rag import LIMITS, RagTestCase

DETAIL = {"type": "detail", "post_id": 1}


def use(tool, **args):
    return {"reason": "필요해서", "tool": tool, "args": json.dumps(args), "sufficient": False, "answer": "", "post_ids": []}


def done(answer="답이에요", *post_ids, sufficient=True):
    return {"reason": "충분해서", "tool": "finish", "args": "", "sufficient": sufficient, "answer": answer, "post_ids": list(post_ids)}


class AgentTestCase(RagTestCase):
    """글 3개: 1번 React 할 일 앱, 2번 쇼핑몰(재고), 3번 강의 챗봇(RAG)"""

    def setUp(self):
        super().setUp()
        p = mock.patch("rag.similarity.POST", LIMITS)
        p.start()
        self.addCleanup(p.stop)
        self.prompts = []

    def script(self, kind, *decisions, **others):
        """kind: 분류 결과(또는 AIError), decisions: 차례대로 고를 행동, others: tool 안에서 부르는 LLM의 답"""
        todo = list(decisions)
        self.schemas = []

        def fake(instructions, prompt, schema, *, name="result", **_):
            if name == "decide":
                self.prompts.append(prompt)
                self.schemas.append(schema["properties"]["tool"]["enum"])
                reply = todo.pop(0)
            else:
                reply = {"classify": {"request_type": kind} if isinstance(kind, str) else kind, **others}[name]
            if isinstance(reply, Exception):
                raise reply
            return reply
        self.ask.side_effect = fake

    def run_api(self, request="질문", page=None, **extra):
        r = app.test_client().post("/api/agent/run", json={"request": request, "page": page or {"type": "list"}, **extra})
        return r.status_code, r.get_json()

    def last_run(self):
        return dict(self.conn.execute("SELECT * FROM agent_runs ORDER BY rowid DESC LIMIT 1").fetchone())

    def tool_logs(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM tool_logs ORDER BY id")]


class FlowTest(AgentTestCase):
    def test_board_question(self):
        self.script("board_qa", use("search_posts", query="React"), done("React 할 일 앱이 있어요", 1))
        status, data = self.run_api("React 프로젝트 찾아줘")
        self.assertEqual((status, data["request_type"], data["answer"], data["insufficient"]), (200, "board_qa", "React 할 일 앱이 있어요", False))
        self.assertEqual([r["title"] for r in data["references"]], ["React 할 일 앱"])
        self.assertEqual(data["used_tools"], [{"name": "search_posts", "status": "ok", "reason": None}])

    def test_result_changes_next_action(self):
        # 키워드 검색이 0개 → 의미 검색으로 바꾼다. 이게 RAG와 다른 Agent의 특징이다.
        self.script("board_qa", use("search_posts", query="마이너스"), use("rag_search", question="재고가 마이너스"), done("쇼핑몰 글이에요", 2))
        _, data = self.run_api()
        self.assertEqual([t["name"] for t in data["used_tools"]], ["search_posts", "rag_search"])
        self.assertEqual((data["references"][0]["id"], data["references"][0]["level"]), (2, "high"))
        self.assertIn('"total": 0', self.prompts[1])  # 앞의 결과를 보고 다음을 정한다

    def test_references_have_thumbnails_but_llm_does_not_see_them(self):
        with self.conn:
            self.conn.execute("UPDATE posts SET thumbnail_url = 'https://img.example/1.png' WHERE id = 1")
        self.script("board_qa", use("search_posts", query="React"), done("있어요", 1))
        _, data = self.run_api()
        self.assertEqual([r["thumbnail_url"] for r in data["references"]], ["https://img.example/1.png"])
        self.assertNotIn("img.example", "".join(self.prompts))   # 답에 쓸모없는 주소로 토큰을 쓰지 않는다

    def test_detail_page_is_given_to_llm(self):
        self.script("board_qa", use("get_post", post_id=1), done("React예요", 1))
        self.run_api("이 프로젝트 기술 스택은?", DETAIL)
        self.assertIn("1번 「React 할 일 앱」", self.prompts[0])

    def test_comment_summary(self):
        board.add_comment(self.conn, 1, {"author": "동료", "body": "좋아요"})
        self.script("comment_summary", use("summarize_thread", post_id=1), done("동료가 칭찬했어요", 1), thread_summary={"summary": "칭찬"})
        _, data = self.run_api("댓글 피드백 정리해줘", DETAIL)
        self.assertEqual((data["request_type"], data["references"][0]["id"]), ("comment_summary", 1))

    def test_duplicate_check_uses_draft_not_llm_args(self):
        self.script("duplicate_check", use("detect_duplicate", title="LLM이 바꿔 쓴 제목"), done("거의 같은 글이 있어요", 1))
        draft = {"title": "React 앱", "body": "React로 만든 앱", "tags": ["태그"], "author": "정글"}
        _, data = self.run_api("비슷한 프로젝트가 이미 있을까?", {"type": "write"}, draft=draft)
        self.assertEqual(json.loads(self.tool_logs()[0]["input"])["title"], "React 앱")
        self.assertEqual((data["references"][0]["id"], data["references"][0]["level"]), (1, "high"))

    def test_writing_help_needs_no_source(self):
        self.script("writing_help", use("suggest_tags"), done("React를 추천해요"), tags={"tags": ["#React"]})
        _, data = self.run_api("태그 추천해줘", {"type": "write"}, draft={"title": "React 앱", "body": "본문"})
        self.assertEqual((data["insufficient"], data["references"]), (False, []))


class GuardTest(AgentTestCase):
    def test_first_action_must_be_a_tool(self):
        self.script("board_qa", use("search_posts", query="React"), done("있어요", 1))
        self.run_api()
        self.assertNotIn("finish", self.schemas[0])
        self.assertIn("finish", self.schemas[1])

    def test_stops_after_max_steps(self):
        searches = [use("search_posts", query=f"React{i}") for i in range(agent.MAX_STEPS)]
        self.script("board_qa", *searches, done("못 찾았어요", sufficient=False))
        _, data = self.run_api()
        self.assertEqual(len(self.tool_logs()), agent.MAX_STEPS)
        self.assertEqual(self.schemas[-1], ["finish"])  # 마지막에는 답만 할 수 있다
        self.assertTrue(data["insufficient"])

    def test_same_call_is_not_repeated(self):
        same = use("search_posts", query="React", limit=3)
        reordered = {**same, "args": '{"limit": 3, "query": "React"}'}
        self.script("board_qa", same, reordered, same, done("있어요", 1))
        status, _ = self.run_api()
        self.assertEqual((status, len(self.tool_logs())), (200, 1))
        self.assertEqual([s.get("status") for s in json.loads(self.last_run()["steps"])], [None, "ok", "skipped", "skipped", None])

    def test_made_up_source_is_dropped(self):
        self.script("board_qa", use("search_posts", query="React"), done("지어낸 답", 999))
        _, data = self.run_api()
        self.assertEqual((data["insufficient"], data["answer"]), (True, INSUFFICIENT))

    def test_weak_search_shows_nearest_but_not_as_evidence(self):
        self.script("board_qa", use("rag_search", question="Svelte 글"), done("이 글이에요", 1))
        _, data = self.run_api("Svelte로 만든 포트폴리오 있어?")
        self.assertTrue(data["insufficient"])
        self.assertEqual([r["level"] for r in data["references"]], ["low"])
        self.assertNotIn("본문\\n", self.prompts[1])  # 근거가 부족한 글의 내용은 LLM에게 주지 않는다

    def test_nearest_is_shown_when_llm_finds_no_answer(self):
        # 점수는 기준을 넘었지만 LLM이 읽어 보고 "답이 없다"고 한 경우 (실제로 Svelte 질문에서 일어난 일)
        self.script("board_qa", use("rag_search", question="React"), done("", sufficient=False))
        _, data = self.run_api("React 질문")
        self.assertEqual((data["insufficient"], data["answer"]), (True, INSUFFICIENT))
        self.assertEqual([r["level"] for r in data["references"]], ["low"])


class FailureTest(AgentTestCase):
    def test_failure_reason_is_in_answer(self):
        self.script("board_qa", use("get_post", post_id=999), use("search_posts", query="React"), done("있어요", 1))
        _, data = self.run_api()
        self.assertIn("있어요", data["answer"])
        self.assertIn("상세 조회 tool(get_post): 999번 게시글이 없어요.", data["answer"])
        self.assertTrue(data["answer"].endswith(data["note"]))  # 화면이 이 부분만 떼어 내고 목록으로 보여 준다
        self.assertEqual([t["status"] for t in data["used_tools"]], ["failed", "ok"])

    def test_fixed_input_clears_the_failure(self):
        self.script("board_qa", {**use("get_post"), "args": "3번 글"}, use("get_post", post_id=3), done("RAG 챗봇이에요", 3))
        _, data = self.run_api()
        self.assertEqual(data["used_tools"], [{"name": "get_post", "status": "ok", "reason": None}])
        self.assertEqual([l["status"] for l in self.tool_logs()], ["failed", "ok"])  # 실수도 로그에는 남는다

    def test_all_tools_failed(self):
        self.script("board_qa", use("get_post", post_id=999), done("그럴듯한 답", 999))
        status, data = self.run_api()
        self.assertEqual((status, data["error"]["code"]), (503, "tool_failed"))
        self.assertEqual(data["error"]["used_tools"][0]["status"], "failed")
        self.assertNotIn("그럴듯한", data["error"]["message"])

    def test_ai_error_inside_tool_keeps_its_reason(self):
        self.embed.side_effect = llm.AIError("ai_timeout", "AI가 답하지 않았어요.")
        self.script("board_qa", use("rag_search", question="질문"), done("답", 1))
        _, data = self.run_api()
        self.assertTrue(data["error"]["message"].endswith("의미 검색 tool(rag_search): AI가 답하지 않았어요."))

    def test_classify_falls_back_to_keywords(self):
        self.script(llm.AIError("ai_busy", "바빠요"), use("summarize_thread", post_id=1), done("댓글이 없어요", 1))
        with self.assertLogs("agent.agent", "WARNING"):
            _, data = self.run_api("댓글 피드백 정리해줘", DETAIL)
        self.assertEqual(data["request_type"], "comment_summary")

    def test_llm_down_is_reported_and_logged(self):
        self.script("board_qa", use("search_posts", query="React"), llm.AIError("no_credit", "크레딧이 부족해요"))
        status, data = self.run_api()
        self.assertEqual((status, data["error"]["code"], data["error"]["used_tools"][0]["name"]), (503, "no_credit", "search_posts"))
        self.assertIn("no_credit", self.last_run()["final_answer"])


class ReviewTest(AgentTestCase):
    """AI 검토: 과제 10장 통합 시나리오"""
    DRAFT = {"title": "React 앱", "body": "React로 만든 앱", "tags": ["태그"], "author": "정글"}

    def review(self, draft=None, *, tags=("React", "태그"), reply=None):
        self.script("", tags=tags if isinstance(tags, Exception) else {"tags": list(tags)},
                    review=reply or {"suggestion": "기존 글을 고쳐 보세요", "improved_title": "더 좋은 제목"})
        return self.run_api("이 글을 올려도 될까요?", {"type": "write"}, mode="review", draft=draft or self.DRAFT)

    def test_all_six_parts_of_the_scenario(self):
        status, data = self.review()
        self.assertEqual(status, 200)
        self.assertEqual(data["review"], {
            "level": "high", "verdict": "중복 가능성 높음",           # 중복 가능성 판단
            "suggestion": "기존 글을 고쳐 보세요",                     # 새 글 또는 기존 글 제안
            "improved_title": "더 좋은 제목",                         # 개선된 제목
            "suggested_tags": ["React"],                             # 추천 태그 (이미 단 '태그'는 빠진다)
        })
        self.assertEqual((data["references"][0]["id"], len(data["references"])), (1, 2))  # 관련 게시글 목록
        self.assertEqual([t["name"] for t in data["used_tools"]],                          # 사용한 tool 목록
                         ["search_posts", "detect_duplicate", "get_post", "suggest_tags"])

    def test_verdict_comes_from_tool_not_llm(self):
        prompt_of = lambda: next(c.args[1] for c in self.ask.call_args_list if c.kwargs["name"] == "review")
        self.review()
        self.assertIn("[판단]\n중복 가능성 높음", prompt_of())

    def test_new_project_does_not_read_unrelated_post(self):
        _, data = self.review({"title": "새로운 것", "body": "아무와도 안 닮은 글", "tags": ["없는태그"]})
        self.assertEqual((data["review"]["level"], data["review"]["verdict"]), ("low", "새 프로젝트"))
        self.assertNotIn("get_post", [t["name"] for t in data["used_tools"]])

    def test_side_tool_failure_still_gives_a_review(self):
        status, data = self.review(tags=llm.AIError("ai_timeout", "AI가 답하지 않았어요."))
        self.assertEqual((status, data["review"]["suggested_tags"]), (200, []))
        self.assertIn("태그 추천 tool(suggest_tags): AI가 답하지 않았어요.", data["review"]["suggestion"])

    def test_no_verdict_means_no_review(self):
        with mock.patch("rag.similarity.POST", None):
            status, data = self.review()
        self.assertEqual((status, data["error"]["code"]), (503, "tool_failed"))
        self.assertTrue(data["error"]["message"].startswith("유사도 판단 tool(detect_duplicate): "))
        self.assertEqual([t["status"] for t in data["error"]["used_tools"]], ["ok", "failed"])

    def test_review_is_logged(self):
        _, data = self.review()
        run = self.last_run()
        self.assertEqual((run["id"], run["request_type"], run["final_answer"]), (data["run_id"], "duplicate_check", "기존 글을 고쳐 보세요"))
        self.assertEqual({l["run_id"] for l in self.tool_logs()}, {run["id"]})

    def test_empty_draft_is_rejected(self):
        for draft in ({"title": " ", "body": "본문"}, {"title": "제목"}, {"title": 3, "body": "본문"}):
            with self.subTest(draft=draft):
                self.assertEqual(self.review(draft)[0], 400)


class LogTest(AgentTestCase):
    def test_run_and_tool_logs_are_linked(self):
        self.script("board_qa", use("search_posts", query="React"), done("있어요", 1))
        _, data = self.run_api("React 찾아줘")
        run = self.last_run()
        self.assertEqual((run["id"], run["request"], run["request_type"], run["final_answer"]), (data["run_id"], "React 찾아줘", "board_qa", "있어요"))
        self.assertEqual([s["step"] for s in json.loads(run["steps"])], ["classify", "tool"])
        self.assertEqual(self.tool_logs()[0]["run_id"], run["id"])


class KeywordTest(AgentTestCase):
    def test_suggested_questions(self):
        cases = {
            "React로 만든 프로젝트 찾아줘": "board_qa", "이 프로젝트에 쓰인 기술 스택 정리해줘": "board_qa",
            "댓글 피드백 정리해줘": "comment_summary", "본문을 어떻게 구성하면 좋을까?": "writing_help",
            "비슷한 프로젝트가 이미 있을까?": "duplicate_check", "이 질문을 새 글로 올려도 될까?": "duplicate_check",
        }
        for request, kind in cases.items():
            with self.subTest(request=request):
                self.assertEqual(agent.classify_by_keyword(request), kind)

    def test_guides_point_to_real_tools(self):
        registered = {t["name"] for t in agent.tools.list_tools()}
        self.assertEqual(set(prompts.GUIDES), set(prompts.REQUEST_TYPES))
        for allowed, _ in prompts.GUIDES.values():
            self.assertLessEqual(set(allowed), registered)


class ToolTest(AgentTestCase):
    def call(self, name, **args):
        return agent.tools.call(name, args, connect=agent.db.connect)

    def test_detect_duplicate_excludes_itself(self):
        twin = board.create_post(self.conn, {"title": "React 할 일 앱 2", "body": "React로 만든 앱", "author": "정글", "tags": ["태그"], "link_url": "https://example.com"})
        embedder.refresh_post(self.conn, twin)
        self.embed.reset_mock()
        data = self.call("detect_duplicate", post_id=1)["data"]
        self.embed.assert_not_called()  # 저장된 벡터를 다시 쓴다
        self.assertEqual((data["level"], data["verdict"]), ("high", "중복 가능성 높음"))
        self.assertEqual((data["matches"][0]["id"], data["matches"][0]["shared_tags"], data["matches"][0]["same_author"]), (twin, ["태그"], True))

    def test_empty_draft_is_rejected(self):
        for name in ("detect_duplicate", "suggest_tags"):
            with self.subTest(name=name):
                self.assertEqual(self.call(name)["error"]["code"], "invalid_input")

    def test_no_comments_never_calls_llm(self):
        self.assertEqual(self.call("summarize_thread", post_id=1)["data"]["summary"], "아직 댓글이 없어요.")
        self.ask.assert_not_called()

    def test_tags_follow_existing_spelling(self):
        self.script("", tags={"tags": ["#태그", "react", "REACT", "새태그"]})
        self.assertEqual(self.call("suggest_tags", title="a")["data"]["tags"], ["태그", "react", "새태그"])


if __name__ == "__main__":
    import unittest
    unittest.main()
