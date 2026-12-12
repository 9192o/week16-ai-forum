import sqlite3
from pathlib import Path

import click
from flask import Flask, abort, render_template, request

from . import db


POSTS_PER_PAGE = 20
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def create_app(config=None):
    app = Flask(
        __name__,
        template_folder=str(FRONTEND / "templates"),
        static_folder=str(FRONTEND / "static"),
    )
    app.config.from_mapping(DATABASE=Path(app.instance_path) / "forum.sqlite3")
    if config is not None:
        app.config.update(config)

    db.init_db(app.config["DATABASE"])
    app.teardown_appcontext(db.close_db)
    app.add_url_rule("/", view_func=posts_page)
    app.add_url_rule("/posts/new", view_func=post_create_page)
    app.add_url_rule("/posts/<int:post_id>", view_func=post_detail_page)
    app.add_url_rule("/api/posts", view_func=list_posts)
    app.add_url_rule("/api/posts", view_func=create_post, methods=["POST"])
    app.add_url_rule("/api/posts/<int:post_id>", view_func=get_post)
    app.add_url_rule(
        "/api/posts/<int:post_id>/comments", view_func=create_comment, methods=["POST"]
    )
    app.register_error_handler(404, post_not_found)
    app.register_error_handler(500, internal_error)
    app.cli.command("seed")(seed)
    return app


def posts_page():
    return render_template("posts.html")


def post_create_page():
    return render_template("post_create.html")


def post_detail_page(post_id):
    return render_template("post_detail.html", post_id=post_id)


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

    # An offset beyond SQLite's integer range cannot select any row.
    if len(page) > 19 or (offset := (int(page) - 1) * POSTS_PER_PAGE) > 2**63 - 1:
        return {"posts": [], "has_next": False}

    posts = db.list_posts(limit=POSTS_PER_PAGE + 1, offset=offset)
    return {"posts": posts[:POSTS_PER_PAGE], "has_next": len(posts) > POSTS_PER_PAGE}


def create_post():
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

    post_id = db.create_post(title, body, author or "익명", tags)
    return {"id": post_id}, 201


def create_comment(post_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {"message": "요청 내용을 JSON 객체로 보내 주세요."}, 400

    body, author, field_errors = validate_body_and_author(payload, body_limit=2_000)
    unknown_fields = payload.keys() - {"body", "author"}
    if field_errors or unknown_fields:
        return invalid_fields(field_errors, unknown_fields)

    if post_id > 2**63 - 1:
        abort(404)
    comment_id = db.create_comment(post_id, body, author or "익명")
    if comment_id is None:
        abort(404)
    return {"id": comment_id}, 201


def get_post(post_id):
    if post_id > 2**63 - 1:
        abort(404)
    post = db.get_post(post_id)
    if post is None:
        abort(404)
    return post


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


def internal_error(_error):
    return {"message": "서버에서 요청을 처리하지 못했어요."}, 500
