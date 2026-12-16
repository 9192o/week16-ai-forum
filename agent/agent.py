"""Agent: 요청을 보고 어떤 tool을 쓸지 스스로 정하고, 결과를 확인하며 답을 만든다.

    요청 유형 분류 → [ 다음 행동 정하기 → tool 실행 → 결과 확인 ] × 최대 5번 → 최종 답변

RAG와 무엇이 다른가: RAG는 "검색 → 답변"이라는 정해진 길을 한 번 간다.
Agent는 결과를 보고 다음 행동을 바꾼다. 예) 키워드 검색이 0개면 의미 검색으로 바꿔 다시 찾는다.

누가 무엇을 하나:
- LLM은 "다음에 무엇을 할지"만 JSON으로 말한다. tool을 직접 실행하지 못한다.
- 실행, 횟수 제한, 반복 막기, 출처 확인은 모두 이 파일의 코드가 한다. LLM이 실수해도 멈출 수 있게 하기 위해서다.
"""
import json
import logging
import sqlite3
import uuid
from dataclasses import dataclass, field

import board
import db
import llm
from agent import prompts
from mcp_tools import tools
from rag.answer import INSUFFICIENT

log = logging.getLogger(__name__)

MAX_STEPS = 5        # tool을 고르는 횟수의 한도(과제 필수). 보통 1~2번이면 끝나고, 넘으면 지금까지 찾은 것으로 답한다
MAX_REPEATS = 2      # 같은 호출을 이만큼 되풀이하면 더 시켜도 나아지지 않는다고 보고 답변으로 넘어간다
RESULT_CHARS = 6000  # tool 결과를 LLM에게 보여 줄 최대 글자 수(토큰 비용)
DRAFT_CHARS = 1500   # 작성 중인 글을 LLM에게 보여 줄 최대 글자 수
MAX_SECTIONS, MAX_ITEMS = 4, 8   # 화면에 그릴 갈래와 항목 수의 한도. LLM이 길게 써도 말풍선이 끝없이 길어지지 않는다

# 화면의 tool 칩과 같은 쉬운 이름 (static/js/chat.js TOOL_LABELS)
TOOL_LABELS = {
    "search_posts": "게시글 검색", "rag_search": "의미 검색", "get_post": "상세 조회",
    "detect_duplicate": "유사도 판단", "summarize_thread": "댓글 요약", "suggest_tags": "태그 추천", "summarize_post": "게시글 요약",
    "create_post_draft": "AI 초안 만들기",
}


class AgentError(Exception):
    """답을 만들지 못했을 때. 어떤 tool에서 왜 멈췄는지도 화면에 보여 줄 수 있게 함께 담는다."""

    def __init__(self, code: str, message: str, used_tools: list[dict], run_id: str):
        super().__init__(message)
        self.code, self.message, self.used_tools, self.run_id = code, message, used_tools, run_id


@dataclass
class State:
    """실행 한 번 동안 쌓이는 기록."""
    request: str
    page: dict
    draft: dict
    run_id: str
    request_type: str = ""
    steps: list[dict] = field(default_factory=list)      # agent_runs.steps에 저장할 과정
    history: list[str] = field(default_factory=list)     # LLM에게 보여 줄 "지금까지 한 일"
    called: set[str] = field(default_factory=set)        # 이미 한 호출 (같은 tool + 같은 입력)
    results: dict[str, dict] = field(default_factory=dict)  # tool 이름 → 마지막 상태 {name, status, reason}
    seen: dict[int, dict] = field(default_factory=dict)  # tool이 실제로 돌려준 글. 출처로 쓸 수 있는 글은 이것뿐이다
    nearest: dict | None = None                          # 근거 부족일 때 보여 줄 가장 가까운 글

    @property
    def used_tools(self) -> list[dict]:
        return list(self.results.values())


# ---------------------------------------------------------------- 1단계: 요청 유형 분류

# 위에서부터 먼저 맞는 것을 쓴다. "댓글"이 "제목"보다 먼저인 이유: "댓글에서 제목 얘기 정리해줘"는 댓글 요약이다.
KEYWORDS = [
    ("comment_summary", ["댓글", "피드백"]),
    ("duplicate_check", ["중복", "비슷한", "올려도", "이미 있"]),
    ("writing_help", ["태그", "제목", "본문", "초안", "구성", "글쓰기"]),
]


def classify_by_keyword(request: str) -> str:
    """LLM이 분류에 실패했을 때 쓰는 규칙. 덜 똑똑하지만 항상 답이 나온다."""
    return next((kind for kind, words in KEYWORDS if any(w in request for w in words)), "board_qa")


def classify(state: State) -> str:
    try:
        reply = llm.ask_json(prompts.CLASSIFY, f"{_page_text(state)}\n\n[요청]\n{state.request}", prompts.CLASSIFY_SCHEMA, name="classify")
        kind, how = reply.get("request_type"), "llm"
    except llm.AIError as e:
        log.warning("분류 실패, 키워드 규칙 사용: %s", e.message)
        kind, how = None, "keyword"
    if kind not in prompts.REQUEST_TYPES:
        kind, how = classify_by_keyword(state.request), "keyword"
    state.steps.append({"step": "classify", "request_type": kind, "by": how})
    return kind


# ---------------------------------------------------------------- 2단계: 다음 행동 정하기

def _page_text(state: State) -> str:
    page = state.page
    if page["type"] == "detail":
        return f"[화면]\n게시글 상세. 지금 보고 있는 글은 {page['post_id']}번 「{page.get('title', '')}」"
    return "[화면]\n" + {"list": "포트폴리오 목록. 보고 있는 글 없음", "write": "글쓰기. 새 글을 쓰는 중"}[page["type"]]


def _draft_text(state: State) -> str:
    if state.page["type"] != "write":
        return ""
    d = state.draft
    if not (d.get("title") or d.get("body")):
        return "\n\n[작성 중인 글]\n아직 비어 있음"
    return (f"\n\n[작성 중인 글]\n제목: {d.get('title', '')}\n태그: {', '.join(d.get('tags', []))}\n{d.get('body', '')[:DRAFT_CHARS]}"
            "\n(detect_duplicate와 suggest_tags에는 이 글이 자동으로 들어간다. args는 {}로 쓴다)")


def decide(state: State, choices: list[str]) -> dict:
    allowed, guide = prompts.GUIDES[state.request_type]
    manual = "\n".join(f"- {t['name']}: {t['description']} 입력: {json.dumps(t['inputSchema']['properties'], ensure_ascii=False)}"
                       for t in tools.list_tools() if t["name"] in allowed)
    done = "\n\n".join(state.history) or "없음"
    prompt = (f"{_page_text(state)}{_draft_text(state)}\n\n[tool]\n{manual}\n\n[요령]\n{guide}\n\n"
              f"[지금까지 한 일]\n{done}\n\n[요청]\n{state.request}")
    return llm.ask_json(prompts.DECIDE, prompt, prompts.decide_schema(choices), name="decide")


def _fill_args(state: State, name: str, args: dict) -> dict:
    """작성 중인 글이 필요한 tool에는 코드가 글을 넣어 준다.
    왜: LLM에게 긴 본문을 다시 받아 적게 하면 느리고 비싸고, 옮기다가 내용을 바꿀 수 있다."""
    if state.page["type"] == "write" and name in ("detect_duplicate", "suggest_tags"):
        keys = ("title", "body", "author", "tags") if name == "detect_duplicate" else ("title", "body")
        return {k: state.draft[k] for k in keys if state.draft.get(k)}
    return args


# ---------------------------------------------------------------- 3단계: 실행하고 결과 확인하기

def _remember_posts(state: State, name: str, data: dict) -> None:
    """tool이 돌려준 글을 기억해 둔다. 나중에 LLM이 댄 출처가 진짜 본 글인지 확인하는 데 쓴다."""
    found = {
        "search_posts": lambda: data["posts"],
        "rag_search": lambda: data["posts"],
        "detect_duplicate": lambda: data["matches"],
        "get_post": lambda: [data],
        "summarize_thread": lambda: [data["post"]],
    }.get(name, list)()
    if name == "rag_search":
        if found:
            # 답이 "근거 부족"으로 끝났을 때만 "가장 가까운 글"로 보여 준다. 점수가 기준을 넘어도 기억해 두는 이유:
            # 점수는 넘었지만 LLM이 읽어 보고 답이 없다고 할 때가 있다(Svelte를 물었는데 Next.js 포트폴리오가 걸린 경우).
            state.nearest = {**found[0], "level": "low"}
        if data["insufficient"]:
            return
    for p in found:
        ref = {k: p[k] for k in ("id", "title", "author", "created_at", "level", "score") if k in p}
        # 같은 글을 다시 봐도 앞에서 안 유사도는 지우지 않는다 (의미 검색 → 상세 조회 순서일 때)
        state.seen[p["id"]] = {**state.seen.get(p["id"], {}), **ref}


def execute(state: State, name: str, args: dict, reason: str) -> dict:
    """tool 하나를 실행하고 결과를 기록한다. 챗봇과 AI 검토가 함께 쓴다."""
    response = tools.call(name, args, run_id=state.run_id, connect=db.connect)
    if response["ok"]:
        state.results[name] = {"name": name, "status": "ok", "reason": None}
        _remember_posts(state, name, response["data"])
    else:
        state.results[name] = {"name": name, "status": "failed", "reason": response["error"]["message"]}
    state.steps.append({"step": "tool", "tool": name, "args": args, "reason": reason,
                        "status": state.results[name]["status"], "error": state.results[name]["reason"]})
    return response


def act(state: State, decision: dict) -> bool:
    """고른 tool을 실행한다. 이미 한 호출이라 건너뛰었으면 False."""
    name = decision["tool"]
    try:
        args = json.loads(decision["args"] or "{}")
    except ValueError:
        args = decision["args"]  # JSON이 아니면 그대로 넘긴다. registry가 invalid_input으로 거절하고 이유를 남긴다
    if isinstance(args, dict):
        args = _fill_args(state, name, args)

    # 같은 tool이라도 입력이 다르면 괜찮다(React로 검색, 다음에 Vue로 검색). 키 순서만 다른 것은 같은 호출로 본다.
    call_id = f"{name} {json.dumps(args, sort_keys=True, ensure_ascii=False)}"
    if call_id in state.called:
        state.steps.append({"step": "tool", "tool": name, "args": args, "reason": decision["reason"], "status": "skipped"})
        state.history.append(f"({name}을 같은 입력으로 다시 부르려 해서 막았다. 앞의 결과를 쓰거나 다른 방법을 고른다)")
        return False
    state.called.add(call_id)
    response = execute(state, name, args, decision["reason"])
    if response["ok"]:
        shown = json.dumps(response["data"], ensure_ascii=False)[:RESULT_CHARS]
    else:
        shown = f"실패 ({response['error']['code']}): {response['error']['message']}"
    state.history.append(f"{call_id}\n→ {shown}")
    return True


def loop(state: State) -> dict:
    """tool을 쓸지 답할지 LLM에게 반복해서 묻고, 마지막 답을 돌려준다."""
    allowed, _ = prompts.GUIDES[state.request_type]
    repeats = 0
    for _ in range(MAX_STEPS):
        # 첫 번째에는 finish를 고를 수 없다. 게시판을 보지 않고 LLM이 아는 것만으로 답하는 걸 막는다(과제: tool 최소 1회).
        choices = allowed + [prompts.FINISH] if state.results else allowed
        decision = decide(state, choices)
        if decision["tool"] == prompts.FINISH:
            return decision
        if not act(state, decision):
            repeats += 1
            if repeats >= MAX_REPEATS:
                break
    # 한도에 닿았다. finish만 고를 수 있게 해서, 지금까지 찾은 것으로 답하게 한다.
    state.steps.append({"step": "limit", "reason": "반복" if repeats >= MAX_REPEATS else "최대 횟수"})
    return decide(state, [prompts.FINISH])


# ---------------------------------------------------------------- 4단계: 답 다듬기

def why(t: dict) -> str:
    """"상세 조회 tool(get_post): 99번 게시글이 없어요." 모양의 실패 이유 한 줄."""
    return f"{TOOL_LABELS.get(t['name'], t['name'])} tool({t['name']}): {t['reason'].rstrip('.')}."


def failure_note(failed: list[dict]) -> str:
    """답변 끝에 붙이는 실패 이유. 화면은 같은 이유를 tool 목록에 보여 주므로, 이 부분만 떼어 낼 수 있게 note로도 보낸다."""
    return "\n\n쓰지 못한 tool이 있어요. " + " ".join(map(why, failed)) if failed else ""


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def picked_posts(state: State, decision: dict) -> list[dict]:
    """LLM이 고른 글 중 tool이 실제로 보여 준 글만 출처로 인정한다 → 지어낸 글 번호는 여기서 사라진다.
    글마다 why(이 글을 고른 이유)를 붙여 돌려준다. 화면은 이것을 그 글의 카드 안에 쓴다.
    post_ids는 예전 모양이다. 번호만 받던 때의 대본(테스트)도 그대로 돌도록 받아 준다."""
    picked = decision.get("posts") or [{"id": i} for i in decision.get("post_ids") or []]
    reasons = {}
    for p in picked:
        if isinstance(p, dict) and p.get("id") in state.seen:
            reasons.setdefault(p["id"], _text(p.get("why")))   # 같은 글을 두 번 대면 처음 것만 쓴다
    return [{**state.seen[i], "why": text} for i, text in reasons.items()]


def clean_sections(decision: dict) -> list[dict]:
    """갈래로 나눈 정리(댓글의 칭찬·질문, 기술 스택 등). 빈 항목과 빈 갈래는 버린다."""
    sections = []
    for s in decision.get("sections") or []:
        items = [t for t in map(_text, s.get("items") or []) if t][:MAX_ITEMS]
        if items:
            sections.append({"title": _text(s.get("title")), "items": items})
    return sections[:MAX_SECTIONS]


def as_text(result: dict) -> str:
    """나눠 받은 답을 글 하나로 잇는다. agent_runs.final_answer에 남겨, 로그만 봐도 사용자가 무엇을 읽었는지 알 수 있게 한다."""
    lines = [result["answer"]]
    lines += [f"- {r['title']}: {r['why']}" for r in result["references"] if r.get("why")]
    for s in result.get("sections") or []:
        lines += [f"[{s['title']}]"] + [f"- {t}" for t in s["items"]]
    return "\n".join(lines)


def finish(state: State, decision: dict) -> dict:
    failed = [t for t in state.used_tools if t["status"] == "failed"]
    if failed and len(failed) == len(state.used_tools):
        # 성공한 tool이 하나도 없으면 답의 근거도 없다. 그럴듯한 답 대신 무엇이 왜 실패했는지 알린다.
        raise AgentError("tool_failed", "답변을 만들지 못했어요. " + " ".join(map(why, failed)),
                         state.used_tools, state.run_id)

    refs, sections = picked_posts(state, decision), clean_sections(decision)
    # 게시글 내용을 묻는 요청은 출처가 꼭 있어야 한다. 글쓰기 조언이나 "비슷한 글 없음"은 출처 없이도 답이 된다.
    needs_source = state.request_type in ("board_qa", "comment_summary")
    answer = _text(decision.get("answer"))
    insufficient = not decision["sufficient"] or not (answer or sections) or (needs_source and not refs)
    if insufficient:
        answer, refs, sections = INSUFFICIENT, [state.nearest] if state.nearest else [], []
    # 실패 이유는 LLM에게 맡기지 않고 코드가 붙인다. 부탁만 하면 가끔 빼먹는다(과제 필수 항목).
    note = failure_note(failed)
    return {
        "request_type": state.request_type, "answer": answer + note, "note": note, "insufficient": insufficient,
        "sections": sections, "references": refs, "used_tools": state.used_tools, "review": None, "run_id": state.run_id,
    }


# ---------------------------------------------------------------- AI 검토 (과제 10장 통합 시나리오)

RELATED_POSTS = 2  # 패널에 보여 줄 관련 게시글 수 (Figma 03-3)


def review(state: State) -> dict:
    """글을 올리기 전 점검. 같은 태그의 글 찾기 → 유사도 판단 → 가장 비슷한 글 읽기 → 태그 추천 → 제안 쓰기.

    챗봇과 달리 tool 순서를 코드가 정한다. 왜: 무엇을 할지 이미 정해진 일이라 LLM에게 매번 물으면
    느려지고, 가끔 유사도 판단을 빼먹을 수 있다. LLM은 사람의 말이 필요한 "제안"과 "제목"만 쓴다.
    """
    draft, post_args = state.draft, lambda *keys: {k: state.draft[k] for k in keys if state.draft.get(k)}

    same_tag = []
    if draft.get("tags"):
        found = execute(state, "search_posts", {"tags": draft["tags"][:1], "limit": 5}, "같은 태그의 글을 본다")
        same_tag = [p["title"] for p in found["data"]["posts"]] if found["ok"] else []

    checked = execute(state, "detect_duplicate", post_args("title", "body", "author", "tags"), "이미 올라온 글과 비교한다")
    if not checked["ok"]:
        # 검토의 핵심이라 이게 없으면 판단을 할 수 없다. 나머지 tool은 실패해도 할 수 있는 만큼 보여 준다.
        raise AgentError("tool_failed", why(state.results["detect_duplicate"]), state.used_tools, state.run_id)
    level, verdict, matches = (checked["data"][k] for k in ("level", "verdict", "matches"))

    closest = ""
    if level != "low":  # 비슷한 글이 있을 때만 읽는다. 무관한 글을 읽어 봐야 제안에 쓸 게 없다
        detail = execute(state, "get_post", {"post_id": matches[0]["id"]}, "가장 비슷한 글과 무엇이 다른지 본다")
        closest = detail["data"]["body"][:DRAFT_CHARS] if detail["ok"] else ""

    tagged = execute(state, "suggest_tags", post_args("title", "body"), "함께 달면 좋은 태그를 찾는다")
    mine = {t.lower() for t in draft.get("tags", [])}
    new_tags = [t for t in tagged["data"]["tags"] if t.lower() not in mine] if tagged["ok"] else []

    similar = "\n".join(f"- {m['title']} (글쓴이 {m['author']}{', 같은 글쓴이' if m['same_author'] else ''}, "
                        f"겹치는 태그: {', '.join(m['shared_tags']) or '없음'})" for m in matches) or "없음"
    reply = llm.ask_json(prompts.REVIEW, (
        f"[판단]\n{verdict}\n\n[비슷한 글]\n{similar}\n\n[가장 비슷한 글의 본문]\n{closest or '없음'}\n\n"
        f"[같은 태그의 글 제목]\n{', '.join(same_tag) or '없음'}\n\n"
        f"[작성 중인 글]\n제목: {draft['title']}\n태그: {', '.join(draft.get('tags', []))}\n{draft['body']}"
    ), prompts.REVIEW_SCHEMA, name="review")

    suggestion = reply["suggestion"].strip()
    failed = [t for t in state.used_tools if t["status"] == "failed"]
    note = failure_note(failed)
    suggestion += note
    return {
        "request_type": state.request_type, "answer": suggestion, "note": note, "insufficient": False, "sections": [],
        "references": [state.seen[m["id"]] for m in matches[:RELATED_POSTS]], "used_tools": state.used_tools,
        "review": {"level": level, "verdict": verdict, "suggestion": suggestion,
                   "improved_title": reply["improved_title"].strip()[:board.LIMITS["title"]], "suggested_tags": new_tags},
        "run_id": state.run_id,
    }


# ---------------------------------------------------------------- 실행과 기록

def run(conn: sqlite3.Connection, request: str, page: dict, draft: dict | None = None, mode: str = "chat") -> dict:
    state = State(request, page, draft or {}, run_id=str(uuid.uuid4()))
    # 먼저 한 줄 만들어 둔다. tool_logs가 이 id를 가리키고, 중간에 서버가 꺼져도 "시작은 했다"는 흔적이 남는다.
    with conn:
        conn.execute("INSERT INTO agent_runs (id, request, page_context) VALUES (?, ?, ?)",
                     (state.run_id, request, json.dumps(page, ensure_ascii=False)))
    final = None
    try:
        if mode == "review":
            state.request_type = "duplicate_check"   # 버튼을 눌러 온 요청이라 분류할 필요가 없다
            result = review(state)
        else:
            state.request_type = classify(state)
            result = finish(state, loop(state))
        result["references"] = board.add_thumbnails(conn, result["references"])
        final = as_text(result)
        return result
    except llm.AIError as e:
        final = f"[실패] {e.code}: {e.message}"
        raise AgentError(e.code, e.message, state.used_tools, state.run_id) from e
    except AgentError as e:
        final = f"[실패] {e.code}: {e.message}"
        raise
    finally:
        # 성공이든 실패든 과정을 남긴다. 실패했을 때야말로 무엇을 하다 멈췄는지 봐야 한다.
        with conn:
            conn.execute("UPDATE agent_runs SET request_type = ?, steps = ?, used_tools = ?, final_answer = ? WHERE id = ?",
                         (state.request_type, json.dumps(state.steps, ensure_ascii=False),
                          json.dumps(state.used_tools, ensure_ascii=False), final, state.run_id))
