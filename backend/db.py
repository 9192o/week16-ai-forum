import json
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g


SEED_POSTS_PATH = Path(__file__).with_name("seed_posts.json")


def connect(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                author TEXT NOT NULL,
                tags TEXT NOT NULL,
                created_at TEXT NOT NULL,
                seed_key TEXT UNIQUE
            );
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY,
                post_id INTEGER NOT NULL REFERENCES posts(id),
                author TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS app_settings (
                name TEXT PRIMARY KEY, value TEXT NOT NULL
            );
        """)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            add_columns(connection, "posts", ("owner_id", "updated_at", "deleted_at", "sort_title"))
            add_columns(connection, "comments", ("owner_id", "updated_at", "deleted_at"))
            connection.execute(
                "INSERT OR IGNORE INTO app_settings (name, value) VALUES ('session_secret', ?)",
                (secrets.token_hex(32),),
            )
            return connection.execute(
                "SELECT value FROM app_settings WHERE name = 'session_secret'"
            ).fetchone()["value"]


def add_columns(connection, table, columns):
    existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
    for column in columns:
        if column not in existing:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def list_posts(limit, offset):
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        total = connection.execute("SELECT COUNT(*) FROM posts WHERE deleted_at IS NULL").fetchone()[0]
        if offset >= total:
            return [], total
        rows = connection.execute(
            """
            SELECT id, title, author, tags, created_at FROM posts
            WHERE deleted_at IS NULL
            ORDER BY created_at DESC, COALESCE(sort_title, title) ASC, id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
    return [{**dict(row), "tags": json.loads(row["tags"])} for row in rows], total


def create_post(title, body, author, tags, owner_id):
    connection = get_db()
    with connection:
        return insert_post(connection, title, body, author, tags, owner_id=owner_id)


def insert_post(connection, title, body, author, tags, seed_key=None, owner_id=None):
    cursor = connection.execute(
        """
        INSERT INTO posts (title, body, author, tags, created_at, seed_key, owner_id, sort_title)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (seed_key) DO NOTHING
        """,
        (title, body, author, json.dumps(tags, ensure_ascii=False), utc_now(), seed_key, owner_id, title),
    )
    return cursor.lastrowid if cursor.rowcount else None


def create_comment(post_id, body, author, owner_id):
    connection = get_db()
    with connection:
        return insert_comment(connection, post_id, body, author, owner_id)


def insert_comment(connection, post_id, body, author, owner_id=None):
    cursor = connection.execute(
        """
        INSERT INTO comments (post_id, body, author, created_at, owner_id)
        SELECT id, ?, ?, ?, ? FROM posts WHERE id = ? AND deleted_at IS NULL
        """,
        (body, author, utc_now(), owner_id, post_id),
    )
    return cursor.lastrowid if cursor.rowcount else None


def seed_posts():
    posts = json.loads(SEED_POSTS_PATH.read_text(encoding="utf-8"))
    if not isinstance(posts, list):
        raise ValueError("예시 데이터는 게시글 배열이어야 해요.")

    connection = get_db()
    added = 0
    with connection:
        for post in posts:
            seed_key = post["seed_key"]
            if not isinstance(seed_key, str) or not seed_key.strip():
                raise ValueError("예시 게시글마다 비어 있지 않은 식별자가 필요해요.")
            post_id = insert_post(
                connection, post["title"], post["body"], post["author"], post["tags"], seed_key
            )
            if post_id is None:
                continue
            for comment in post.get("comments", []):
                insert_comment(connection, post_id, comment["body"], comment["author"])
            added += 1
    return added, len(posts) - added


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def get_post(post_id, owner_id=None):
    connection = get_db()
    post = connection.execute(
        """SELECT id, title, body, author, tags, created_at, owner_id, updated_at, deleted_at
        FROM posts WHERE id = ?""",
        (post_id,),
    ).fetchone()
    if post is None:
        return None

    comments = connection.execute(
        """
        SELECT id, author, body, created_at, owner_id, updated_at FROM comments
        WHERE post_id = ? AND deleted_at IS NULL
        ORDER BY created_at DESC, id DESC
        """,
        (post_id,),
    )
    detail = {
        **visible_record(post, owner_id),
        "tags": json.loads(post["tags"]),
        "comments": [visible_record(comment, owner_id) for comment in comments],
    }
    if detail.pop("deleted_at"):
        detail.update(title="삭제된 게시글입니다", deleted=True)
    return detail


def visible_record(row, owner_id):
    record = dict(row)
    written_by = record.pop("owner_id")
    record["can_edit"] = owner_id is not None and written_by == owner_id
    return record


def update_post(post_id, owner_id, title, body, author, tags):
    return change_row(
        """UPDATE posts SET title=?, body=?, author=?, tags=?, updated_at=?
        WHERE id=? AND owner_id=? AND deleted_at IS NULL""",
        (title, body, author, json.dumps(tags, ensure_ascii=False), utc_now(), post_id, owner_id),
    )


def delete_post(post_id, owner_id):
    return change_row(
        """UPDATE posts SET title='', body='', author='', tags='[]', sort_title=NULL,
        owner_id=NULL, updated_at=NULL, deleted_at=?
        WHERE id=? AND owner_id=? AND deleted_at IS NULL""",
        (utc_now(), post_id, owner_id),
    )


def post_is_deleted(post_id):
    return get_db().execute(
        "SELECT 1 FROM posts WHERE id=? AND deleted_at IS NOT NULL", (post_id,)
    ).fetchone() is not None


def update_comment(post_id, comment_id, owner_id, body):
    return change_row(
        """UPDATE comments SET body=?, updated_at=?
        WHERE post_id=? AND id=? AND owner_id=? AND deleted_at IS NULL""",
        (body, utc_now(), post_id, comment_id, owner_id),
    )


def delete_comment(post_id, comment_id, owner_id):
    return change_row(
        """UPDATE comments SET body='', author='', owner_id=NULL, updated_at=NULL, deleted_at=?
        WHERE post_id=? AND id=? AND owner_id=? AND deleted_at IS NULL""",
        (utc_now(), post_id, comment_id, owner_id),
    )


def change_row(query, parameters):
    connection = get_db()
    with connection:
        return connection.execute(query, parameters).rowcount == 1
