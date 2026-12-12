import json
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
        """)


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def list_posts(limit, offset):
    rows = get_db().execute(
        """
        SELECT id, title, author, tags, created_at FROM posts
        ORDER BY created_at DESC, title ASC, id DESC
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    )
    return [{**dict(row), "tags": json.loads(row["tags"])} for row in rows]


def create_post(title, body, author, tags):
    connection = get_db()
    with connection:
        return insert_post(connection, title, body, author, tags)


def insert_post(connection, title, body, author, tags, seed_key=None):
    cursor = connection.execute(
        """
        INSERT INTO posts (title, body, author, tags, created_at, seed_key)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (seed_key) DO NOTHING
        """,
        (title, body, author, json.dumps(tags, ensure_ascii=False), utc_now(), seed_key),
    )
    return cursor.lastrowid if cursor.rowcount else None


def create_comment(post_id, body, author):
    connection = get_db()
    with connection:
        return insert_comment(connection, post_id, body, author)


def insert_comment(connection, post_id, body, author):
    cursor = connection.execute(
        """
        INSERT INTO comments (post_id, body, author, created_at)
        SELECT id, ?, ?, ? FROM posts WHERE id = ?
        """,
        (body, author, utc_now(), post_id),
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


def get_post(post_id):
    connection = get_db()
    post = connection.execute(
        "SELECT id, title, body, author, tags, created_at FROM posts WHERE id = ?",
        (post_id,),
    ).fetchone()
    if post is None:
        return None

    comments = connection.execute(
        """
        SELECT id, author, body, created_at FROM comments
        WHERE post_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (post_id,),
    )
    return {
        **dict(post),
        "tags": json.loads(post["tags"]),
        "comments": [dict(comment) for comment in comments],
    }
