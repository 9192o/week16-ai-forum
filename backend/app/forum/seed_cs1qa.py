import argparse
import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from urllib.request import urlopen

from ..db import DB_DIR, SCHEMA_PATH

REVISION = "80e2bfc7426a75b4c672452216cfcd4d3028065d"
SOURCE = f"https://raw.githubusercontent.com/cyoon47/CS1QA/{REVISION}"
SPLITS = ("train", "dev", "test")
SEED_START = datetime(2026, 11, 1, tzinfo=UTC)
HANGUL = re.compile(r"[가-힣]")
# shortcut: pattern screening misses context-dependent identifiers; review before publication.
SENSITIVE = re.compile(
    r"https?://|www\.|[\w.+-]+@[\w.-]+\.[a-z]{2,}"
    r"|(?<!\d)(?:\+82[ .-]?(?:\(0\))?|0)(?:1[016789]|2|[3-6][1-5]|70)"
    r"[ .-]?\d{3,4}[ .-]?\d{4}(?!\d)"
    r"|(?<!\d)20\d{7}(?!\d)|\b[A-Z]:[\\/]|/(?:Users|home)/",
    re.IGNORECASE,
)


def collect_questions() -> list[tuple[int, int, str, str, str, str]]:
    questions = {}
    skipped_sensitive = 0
    duplicates = 0
    for split in SPLITS:
        url = f"{SOURCE}/data/final/cleaned/equal/{split}_cleaned_orig.jsonl"
        with urlopen(url, timeout=60) as response:
            raw = response.read()
        rows = raw.splitlines()
        print(f"{split}: {len(rows)} rows, SHA-256 {hashlib.sha256(raw).hexdigest()}")
        for line in rows:
            row = json.loads(line)
            if row["questioner"] != "student":
                continue
            question, answer, code = row["question"], row["answer"], row["code"]
            if not HANGUL.search(question) or not HANGUL.search(answer):
                continue
            if any(SENSITIVE.search(value) for value in (question, answer, code)):
                skipped_sensitive += 1
                continue
            key = (
                row["labNo"],
                row["taskNo"],
                question,
                answer,
                code,
                row["questionType"],
            )
            if key in questions:
                duplicates += 1
                continue
            questions[key] = None

    print(
        f"Screened out: {skipped_sensitive} source rows; merged: {duplicates} source rows"
    )
    if not 2_000 <= len(questions) <= 4_000:
        raise ValueError(f"Seed count outside the expected range: {len(questions)}")
    return list(questions)


def seed_database(path: Path) -> None:
    questions = collect_questions()
    random = Random(0)
    timestamps = {}
    lab_order = sorted(range(len(questions)), key=lambda index: questions[index][:2])
    for slot, index in enumerate(lab_order):
        post_time = SEED_START + timedelta(minutes=15 * slot, seconds=random.randrange(120))
        comment_time = post_time + timedelta(minutes=random.randint(1, 12))
        timestamps[index] = tuple(
            time.strftime("%Y-%m-%d %H:%M:%S") for time in (post_time, comment_time)
        )
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT EXISTS (SELECT 1 FROM posts)").fetchone()[0]:
            raise SystemExit(f"Seed requires an empty database: {path}")

        for index, (lab, task, question, answer, code, question_type) in enumerate(questions):
            post_time, comment_time = timestamps[index]
            title = " ".join(question.strip().splitlines()[0].split())
            if len(title) > 80:
                title = title[:79].rstrip() + "…"
            content = f"{question.strip()}\n\n실습 {lab} · 과제 {task}"
            if code.strip():
                content += f"\n\nPython 코드\n{code.rstrip()}"
            post_id = conn.execute(
                "INSERT INTO posts (title, content, author, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    title,
                    content,
                    "학생",
                    hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                    post_time,
                ),
            ).lastrowid
            conn.execute(
                "INSERT INTO comments (post_id, author, content, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    post_id,
                    "조교",
                    answer.strip(),
                    hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
                    comment_time,
                ),
            )
            conn.executemany(
                "INSERT INTO post_tags (post_id, tag) VALUES (?, ?)",
                [(post_id, "python"), (post_id, question_type)],
            )

    print(
        f"{len(questions)} posts, {len(questions)} comments, {2 * len(questions)} tags: {path}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare a local CS1QA seed database.")
    parser.add_argument(
        "path", nargs="?", type=Path, default=DB_DIR / "forum.seed.sqlite3"
    )
    seed_database(parser.parse_args().path)
