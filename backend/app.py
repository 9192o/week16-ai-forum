import sqlite3
from secrets import token_urlsafe
from pathlib import Path

import click
from flask import Flask, abort, render_template, request, session

from . import db
from .agent import agent_api
from .gemini import gemini_check
from .rag_answer import rag_ask, rag_ask_api
from .rag_compare import rag_compare_tags
from .rag_export import export_rag
from .rag_index import build_rag_index
from .rag_probe import rag_embedding_check
from .rag_search import rag_search


POSTS_PER_PAGE = 20
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def create_app(config=None):
    app = Flask(
        __name__,
        template_folder=str(FRONTEND / "templates"),
        static_folder=str(FRONTEND / "static"),
    )
    app.config.from_mapping(
        DATABASE=Path(app.instance_path) / "forum.sqlite3", SESSION_COOKIE_SAMESITE="Lax",
    )
    if config is not None:
        app.config.update(config)

    secret = db.init_db(app.config["DATABASE"])
    if not app.secret_key:
        app.secret_key = secret
    app.teardown_appcontext(db.close_db)
    app.add_url_rule("/", view_func=posts_page)
    app.add_url_rule("/posts/new", view_func=post_create_page)
    app.add_url_rule("/posts/<int:post_id>", view_func=post_detail_page)
    app.add_url_rule("/posts/<int:post_id>/edit", view_func=post_edit_page)
    app.add_url_rule("/api/posts", view_func=list_posts)
    app.add_url_rule("/api/posts", view_func=create_post, methods=["POST"])
    app.add_url_rule("/api/rag/ask", view_func=rag_ask_api, methods=["POST"])
    app.add_url_rule("/api/agent", view_func=agent_api, methods=["POST"])
    app.add_url_rule("/api/posts/<int:post_id>", view_func=get_post)
    app.add_url_rule("/api/posts/<int:post_id>", endpoint="update_post", view_func=create_post, methods=["PUT"])
    app.add_url_rule("/api/posts/<int:post_id>", view_func=delete_post, methods=["DELETE"])
    app.add_url_rule(
        "/api/posts/<int:post_id>/comments", view_func=create_comment, methods=["POST"]
    )
    app.add_url_rule(
        "/api/posts/<int:post_id>/comments/<int:comment_id>",
        view_func=manage_comment, methods=["PUT", "DELETE"],
    )
    app.register_error_handler(403, permission_denied)
    app.register_error_handler(404, post_not_found)
    app.register_error_handler(500, internal_error)
    app.cli.command("seed")(seed)
    app.cli.command("export-rag")(export_rag)
    app.cli.add_command(gemini_check)
    app.cli.add_command(rag_embedding_check)
    app.cli.add_command(build_rag_index)
    app.cli.add_command(rag_search)
    app.cli.add_command(rag_ask)
    app.cli.add_command(rag_compare_tags)
    return app


def posts_page():
    return render_template("posts.html")


def post_create_page():
    return render_template("post_create.html")


def post_detail_page(post_id):
    return render_template("post_detail.html", post_id=post_id)


def post_edit_page(post_id):
    post = owned_detail(post_id)
    if not post["can_edit"]:
        abort(403)
    return render_template("post_create.html", post=post), 200, {"Cache-Control": "no-store"}


def seed():
    try:
        added, skipped = db.seed_posts()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        raise click.ClickException(f"예시 데이터를 넣지 못했어요. {error}") from error
    click.echo(f"예시 게시글 {added}개 추가, {skipped}개 건너뜀.")


def list_posts():
    page = request.args.get("page", "1")
    if not page.isascii() or not page.isdecimal() or not (page := page.lstrip("0")):
        return {"message": "페이지 번호는 1 이상의 정수여야 해요."}, 400

    offset = (int(page) - 1) * POSTS_PER_PAGE if len(page) <= 19 else 2**63
    posts, total = db.list_posts(limit=POSTS_PER_PAGE, offset=offset)
    return {
        "posts": posts,
        "has_next": offset + POSTS_PER_PAGE < total,
        "total_pages": (total + POSTS_PER_PAGE - 1) // POSTS_PER_PAGE,
    }


def create_post(post_id=None):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {"message": "요청 내용을 JSON 객체로 보내 주세요."}, 400

    body, author, field_errors = validate_body_and_author(payload, body_limit=10_000)
    title = payload.get("title", "")
    tags = payload.get("tags", [])

    if not isinstance(title, str):
        field_errors["title"] = "제목은 문자열이어야 해요."
    elif not (title := title.strip()):
        field_errors["title"] = "제목을 입력해 주세요."
    elif len(title) > 100:
        field_errors["title"] = "제목은 100자까지 입력할 수 있어요."

    if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
        field_errors["tags"] = "태그는 문자열 목록이어야 해요."
    else:
        stripped_tags = [tag.strip() for tag in tags]
        tags = list(dict.fromkeys(tag for tag in stripped_tags if tag))
        if len(tags) > 5 or any(len(tag) > 30 for tag in tags):
            field_errors["tags"] = "태그는 최대 5개이며 각각 30자까지 입력할 수 있어요."

    unknown_fields = payload.keys() - {"title", "body", "author", "tags"}
    if field_errors or unknown_fields:
        return invalid_fields(field_errors, unknown_fields)

    if post_id is None:
        return {"id": db.create_post(title, body, author or "익명", tags, writer_id())}, 201
    if not db.update_post(checked_id(post_id), session.get("writer_id"), title, body, author or "익명", tags):
        abort(403)
    return {"id": post_id}


def create_comment(post_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {"message": "요청 내용을 JSON 객체로 보내 주세요."}, 400

    body, author, field_errors = validate_body_and_author(payload, body_limit=2_000)
    unknown_fields = payload.keys() - {"body", "author"}
    if field_errors or unknown_fields:
        return invalid_fields(field_errors, unknown_fields)

    comment_id = db.create_comment(checked_id(post_id), body, author or "익명", writer_id())
    if comment_id is None:
        if db.post_is_deleted(post_id):
            return {"message": "삭제된 게시글에는 댓글을 등록할 수 없어요."}, 409
        abort(404)
    return {"id": comment_id}, 201


def get_post(post_id):
    return owned_detail(post_id), 200, {"Cache-Control": "no-store"}


def owned_detail(post_id):
    post = db.get_post(checked_id(post_id), session.get("writer_id"))
    if post is None:
        abort(404)
    return post


def delete_post(post_id):
    if not db.delete_post(checked_id(post_id), session.get("writer_id")):
        abort(403)
    return "", 204


def manage_comment(post_id, comment_id):
    post_id = checked_id(post_id)
    comment_id = checked_id(comment_id)
    owner = session.get("writer_id")
    if request.method == "DELETE":
        if not db.delete_comment(post_id, comment_id, owner):
            abort(403)
        return "", 204

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {"message": "요청 내용을 JSON 객체로 보내 주세요."}, 400
    body, _, field_errors = validate_body_and_author({"body": payload.get("body", "")}, body_limit=2_000)
    unknown_fields = payload.keys() - {"body"}
    if field_errors or unknown_fields:
        return invalid_fields(field_errors, unknown_fields)
    if not db.update_comment(post_id, comment_id, owner, body):
        abort(403)
    return {"id": comment_id}


def writer_id():
    value = session.get("writer_id")
    if value is None:
        value = session["writer_id"] = token_urlsafe(32)
        session.permanent = True
    return value


def checked_id(value):
    if value > 2**63 - 1:
        abort(404)
    return value


def validate_body_and_author(payload, body_limit):
    field_errors = {}
    body = payload.get("body", "")
    author = payload.get("author", "")

    if not isinstance(body, str):
        field_errors["body"] = "본문은 문자열이어야 해요."
    elif not body.strip():
        field_errors["body"] = "본문을 입력해 주세요."
    elif len(body) > body_limit:
        field_errors["body"] = f"본문은 {body_limit:,}자까지 입력할 수 있어요."

    if not isinstance(author, str):
        field_errors["author"] = "닉네임은 문자열이어야 해요."
    elif len(author := author.strip()) > 30:
        field_errors["author"] = "닉네임은 30자까지 입력할 수 있어요."

    return body, author, field_errors


def invalid_fields(field_errors, unknown_fields):
    message = "입력 내용을 확인해 주세요."
    if unknown_fields:
        message += f" 받을 수 없는 항목이 있어요 ({', '.join(sorted(unknown_fields))})."
    response = {"message": message}
    if field_errors:
        response["field_errors"] = field_errors
    return response, 400


def post_not_found(_error):
    return {"message": "게시글을 찾을 수 없어요."}, 404


def permission_denied(_error):
    return {"message": "작성한 브라우저에서만 수정하거나 삭제할 수 있어요."}, 403


def internal_error(_error):
    return {"message": "서버에서 요청을 처리하지 못했어요."}, 500
