"""Flask 진입점. `flask run`으로 실행한다 (Flask가 app.py의 `app`을 자동으로 찾는다).

구조: 화면 주소(/, /posts/<id>, /write, /search)는 HTML 틀만 돌려주고,
실제 데이터는 브라우저 JS가 /api/... 를 fetch해서 채운다 (과제 권장: HTML + JS + fetch).
그래서 같은 API를 챗봇·Agent·테스트에서도 그대로 쓸 수 있다.
"""
import logging

from flask import Flask, abort, jsonify, render_template, request

import board
import config
import db
import llm
import post_ai
from agent import agent
from mcp_tools import tools
from rag import answer

# 쓴 토큰 수(llm.py)를 서버 창에 보여 준다. 다른 라이브러리의 자잘한 기록까지 나오지 않게 llm만 INFO로 낮춘다.
logging.basicConfig(format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
logging.getLogger("llm").setLevel(logging.INFO)

app = Flask(__name__)
app.json.ensure_ascii = False  # 응답 JSON의 한글을 \uXXXX가 아니라 글자 그대로 보낸다
db.init_app(app)


# ---------------------------------------------------------------- 공통 응답

def api_error(code: str, message: str, status: int, fields: dict | None = None, **extra):
    """오류 응답 모양을 하나로 통일한다: {"ok": false, "error": {"code", "message", "fields"?}}.
    5단계 MCP tool의 오류 응답도 같은 모양이라, 화면 JS가 오류를 한 가지 방식으로 처리할 수 있다."""
    error = {"code": code, "message": message, **extra}
    if fields:
        error["fields"] = fields  # 칸별 문구 → 화면이 그 칸을 error 상태(빨간 테두리 + 도움말)로 바꾼다
    return jsonify(ok=False, error=error), status


def json_body() -> dict | None:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def int_arg(name: str, default: int) -> int:
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default


@app.errorhandler(board.ValidationError)
def on_validation_error(e: board.ValidationError):
    return api_error("invalid_input", str(e), 400, e.fields)


@app.errorhandler(llm.AIError)
def on_ai_error(e: llm.AIError):
    # 503 = "서버는 살아 있지만 지금 이 기능을 쓸 수 없다". 사용자의 입력 잘못(400)과 구분한다.
    return api_error(e.code, e.message, 503)


@app.errorhandler(agent.AgentError)
def on_agent_error(e: agent.AgentError):
    # 어떤 tool에서 멈췄는지(used_tools)도 보낸다 → 챗봇 실패 화면(05-3)이 빨간 칩으로 보여 준다
    return api_error(e.code, e.message, 503, used_tools=e.used_tools, run_id=e.run_id)


@app.errorhandler(404)
def on_not_found(e):
    if request.path.startswith("/api/"):
        return api_error("not_found", "찾는 게시글이 없어요", 404)
    return render_template("not_found.html", page="none"), 404


# ---------------------------------------------------------------- 화면

@app.get("/")
def page_list():
    return render_template("list.html", page="list")


@app.get("/posts/<int:post_id>")
def page_detail(post_id: int):
    if board.get_post(db.get_db(), post_id) is None:
        abort(404)
    return render_template("detail.html", page="none", post_id=post_id)


@app.get("/write")
def page_write():
    return render_template("write.html", page="write")


@app.get("/search")
def page_search():
    return render_template("search.html", page="search")


# ---------------------------------------------------------------- API: 게시글

@app.get("/api/posts")
def api_posts():
    """목록·검색. q=키워드, tags=React,Flask(쉼표로 여러 개), page=1"""
    result = board.search_posts(
        db.get_db(),
        q=request.args.get("q", ""),
        tags=board.clean_tags(request.args.get("tags", "")),
        page=int_arg("page", 1),
        per_page=int_arg("per_page", board.PER_PAGE),
    )
    return jsonify(ok=True, **result)


@app.get("/api/posts/popular")
def api_popular():
    return jsonify(ok=True, posts=board.popular_posts(db.get_db(), int_arg("limit", 4)))


@app.get("/api/tags")
def api_tags():
    return jsonify(ok=True, tags=board.popular_tags(db.get_db(), int_arg("limit", 8)))


@app.get("/api/posts/<int:post_id>")
def api_post_detail(post_id: int):
    post = board.get_post(db.get_db(), post_id)
    if post is None:
        abort(404)
    return jsonify(ok=True, post=post)


@app.post("/api/posts")
def api_create_post():
    data = json_body()
    if data is None:
        return api_error("invalid_json", "JSON 형식으로 보내 주세요", 400)
    post_id = board.create_post(db.get_db(), data)
    post_ai.start(post_id, summarize=True)   # 임베딩과 요약은 뒤에서. AI가 느리거나 실패해도 글 저장은 성공이다
    return jsonify(ok=True, id=post_id), 201


@app.post("/api/posts/<int:post_id>/comments")
def api_add_comment(post_id: int):
    data = json_body()
    if data is None:
        return api_error("invalid_json", "JSON 형식으로 보내 주세요", 400)
    comment = board.add_comment(db.get_db(), post_id, data)
    if comment is None:
        abort(404)
    post_ai.start(post_id, summarize=False)  # 댓글도 챗봇이 찾게 임베딩만. 요약은 본문만 다루므로 그대로 둔다
    return jsonify(ok=True, comment=comment), 201


@app.post("/api/draft")
def api_draft():
    """외부 링크 → 글 초안. 할 일이 하나뿐이라 Agent를 거치지 않고 tool을 바로 부른다(검증·로그·시간 제한은 똑같이 적용된다)."""
    data = json_body()
    if data is None:
        return api_error("invalid_json", "JSON 형식으로 보내 주세요", 400)
    response = tools.call("create_post_draft", {"link_url": data.get("link_url", "")}, connect=db.connect)
    if not response["ok"]:
        code, message = response["error"]["code"], response["error"]["message"]
        if code == "invalid_input":
            return api_error(code, message, 400, {"link_url": "http:// 또는 https://로 시작하는 주소를 입력해 주세요"})
        # 화면은 이유를 링크 칸 아래에 보여 준다(Figma 03-6). 이제 무엇을 하면 되는지도 함께 쓴다.
        return api_error(code, message, 503, {"link_url": f"{message.rstrip('.')}. 다른 링크를 넣거나 아래 칸을 직접 채워 주세요."})
    return jsonify(ok=True, draft=response["data"])


@app.post("/api/posts/<int:post_id>/summary")
def api_summary(post_id: int):
    """저장된 요약이 있으면 그대로, 없으면 만든다. {"again": true}를 보내면 있어도 새로 만든다("AI 다시 요약" 버튼)."""
    if board.get_post(db.get_db(), post_id) is None:
        abort(404)
    response = post_ai.ensure_summary(db.get_db(), post_id, again=(json_body() or {}).get("again") is True)
    used = {"name": "summarize_post", "status": "ok", "reason": None}
    if not response["ok"]:
        used |= {"status": "failed", "reason": response["error"]["message"]}
        return api_error(response["error"]["code"], f"요약을 만들지 못했어요. {agent.why(used)}", 503, used_tools=[used])
    return jsonify(ok=True, summary=response["data"]["summary"], used_tools=[used])


@app.route("/api/posts/<int:post_id>/like", methods=["POST", "DELETE"])
def api_like(post_id: int):
    """POST = 좋아요, DELETE = 좋아요 취소. 같은 주소에 메서드만 달리 해서 '무엇을 하는지'가 드러나게 했다."""
    likes = board.change_likes(db.get_db(), post_id, +1 if request.method == "POST" else -1)
    if likes is None:
        abort(404)
    return jsonify(ok=True, likes=likes)


# ---------------------------------------------------------------- API: RAG·Agent

MAX_REQUEST = 500  # 질문 길이 제한. 긴 글을 통째로 넣어 LLM 비용이 커지는 걸 막는다(화면의 maxlength와 같은 값)


def question_error(question):
    """질문이 잘못됐으면 오류 응답을, 괜찮으면 None을 돌려준다."""
    if not isinstance(question, str) or not question.strip():
        return api_error("invalid_input", "질문을 입력해 주세요", 400)
    if len(question.strip()) > MAX_REQUEST:
        return api_error("invalid_input", f"질문은 {MAX_REQUEST}자까지 쓸 수 있어요", 400)
    return None


@app.post("/api/rag/ask")
def api_rag_ask():
    """게시판 글을 근거로 질문에 답한다. tool 선택 없이 RAG만 한 번 돈다(Agent는 /api/agent/run)."""
    data = json_body()
    if data is None:
        return api_error("invalid_json", "JSON 형식으로 보내 주세요", 400)
    question = data.get("question")
    if error := question_error(question):
        return error
    return jsonify(ok=True, **answer.answer_question(db.get_db(), question.strip()))


def clean_draft(raw) -> dict:
    """작성 중인 글에서 아는 칸만, 맞는 타입일 때만 꺼낸다. 아직 쓰는 중이라 빈칸은 오류가 아니다."""
    raw = raw if isinstance(raw, dict) else {}
    draft = {k: raw[k].strip()[:board.LIMITS[k]] for k in ("title", "body", "author") if isinstance(raw.get(k), str)}
    draft["tags"] = [t for t in board.clean_tags(raw.get("tags")) if len(t) <= board.LIMITS["tag"]][:board.LIMITS["tags"]]
    return draft


@app.post("/api/agent/run")
def api_agent_run():
    """챗봇과 AI 검토가 함께 쓰는 입구. 요청 모양은 HANDOFF 5.2와 같다.

    page가 필요한 이유: "이 프로젝트", "댓글"이 어느 글인지는 질문만 봐서는 알 수 없다.
    """
    data = json_body()
    if data is None:
        return api_error("invalid_json", "JSON 형식으로 보내 주세요", 400)

    if error := question_error(data.get("request")):
        return error

    page = data.get("page")
    if not isinstance(page, dict) or page.get("type") not in ("list", "detail", "write"):
        return api_error("invalid_input", "어느 화면에서 보낸 질문인지 알 수 없어요", 400)
    if page["type"] == "detail" and (type(page.get("post_id")) is not int or page["post_id"] < 1):
        return api_error("invalid_input", "어느 글에 대한 질문인지 알 수 없어요", 400)
    mode, draft = data.get("mode", "chat"), clean_draft(data.get("draft"))
    if mode not in ("chat", "review"):
        return api_error("invalid_input", "지원하지 않는 요청이에요", 400)
    if mode == "review" and not (draft.get("title") and draft.get("body")):
        return api_error("invalid_input", "제목과 본문을 쓴 뒤에 검토할 수 있어요", 400)

    context = {"type": page["type"]}  # 화면이 보낸 값을 그대로 믿지 않고 필요한 것만 옮겨 담는다
    if page["type"] == "detail":
        post = board.get_post(db.get_db(), page["post_id"])
        if post is None:
            abort(404)
        context |= {"post_id": post["id"], "title": post["title"]}
    return jsonify(ok=True, **agent.run(db.get_db(), data["request"].strip(), context, draft, mode))


# ---------------------------------------------------------------- 상태 확인

@app.get("/api/health")
def health():
    """서버·DB 상태 확인용. 테이블 목록과 API 키 설정 여부(키 값은 절대 내보내지 않음)를 돌려준다."""
    conn = db.get_db()
    return jsonify(
        ok=True,
        database=config.DATABASE_PATH.name,
        tables=db.table_names(conn),
        openai_key_set=bool(config.OPENAI_API_KEY),
    )


if __name__ == "__main__":
    app.run(debug=True)
