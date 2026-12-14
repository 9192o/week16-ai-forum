"""Flask 진입점. `flask run`으로 실행한다 (Flask가 app.py의 `app`을 자동으로 찾는다).

구조: 화면 주소(/, /posts/<id>, /write, /search)는 HTML 틀만 돌려주고,
실제 데이터는 브라우저 JS가 /api/... 를 fetch해서 채운다 (과제 권장: HTML + JS + fetch).
그래서 같은 API를 챗봇·Agent·테스트에서도 그대로 쓸 수 있다.
"""
from flask import Flask, abort, jsonify, render_template, request

import board
import config
import db

app = Flask(__name__)
app.json.ensure_ascii = False  # 응답 JSON의 한글을 \uXXXX가 아니라 글자 그대로 보낸다
db.init_app(app)


# ---------------------------------------------------------------- 공통 응답

def api_error(code: str, message: str, status: int, fields: dict | None = None):
    """오류 응답 모양을 하나로 통일한다: {"ok": false, "error": {"code", "message", "fields"?}}.
    5단계 MCP tool의 오류 응답도 같은 모양이라, 화면 JS가 오류를 한 가지 방식으로 처리할 수 있다."""
    error = {"code": code, "message": message}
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
    # 8단계: 여기서 summarize_post로 AI 요약을 만들고, 4단계: chunk 임베딩을 만든다
    return jsonify(ok=True, id=post_id), 201


@app.post("/api/posts/<int:post_id>/comments")
def api_add_comment(post_id: int):
    data = json_body()
    if data is None:
        return api_error("invalid_json", "JSON 형식으로 보내 주세요", 400)
    comment = board.add_comment(db.get_db(), post_id, data)
    if comment is None:
        abort(404)
    return jsonify(ok=True, comment=comment), 201


@app.route("/api/posts/<int:post_id>/like", methods=["POST", "DELETE"])
def api_like(post_id: int):
    """POST = 좋아요, DELETE = 좋아요 취소. 같은 주소에 메서드만 달리 해서 '무엇을 하는지'가 드러나게 했다."""
    likes = board.change_likes(db.get_db(), post_id, +1 if request.method == "POST" else -1)
    if likes is None:
        abort(404)
    return jsonify(ok=True, likes=likes)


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
