import json
import sqlite3
from math import hypot, isfinite
from pathlib import Path

import click
from flask import current_app
from flask.cli import with_appcontext

from . import db
from .gemini import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, embed_text


TOP_K = 5


def cosine_similarity(left, right):
    if len(left) != len(right):
        raise ValueError("비교할 벡터의 차원이 달라요.")
    left_length, right_length = hypot(*left), hypot(*right)
    if not all(isfinite(length) and length > 0 for length in (left_length, right_length)):
        raise ValueError("벡터의 크기가 0이거나 유효하지 않아요.")
    return sum((a / left_length) * (b / right_length) for a, b in zip(left, right))


def embed_query(question):
    return embed_text(f"task: search result | query: {question}")


def load_search_index(without_tags=False):
    directory = Path(current_app.config["DATABASE"]).parent
    path = directory / ("rag_index_without_tags.json" if without_tags else "rag_index.json")
    try:
        index = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"{path.name}이 없어요. 먼저 build-rag-index를 실행해 주세요.") from None
    if (index["model"], index["dimensions"]) != (EMBEDDING_MODEL, EMBEDDING_DIMENSIONS):
        raise ValueError("검색 인덱스의 모델 또는 벡터 차원이 달라요. build-rag-index를 다시 실행해 주세요.")
    return index


def search_chunks(question, *, without_tags=False):
    """Return up to five ranked chunks with their source information."""
    question = question.strip()
    if not question:
        raise ValueError("질문을 입력해 주세요.")

    index = load_search_index(without_tags)
    active = db.active_post_ids()
    candidates = [chunk for chunk in index["chunks"] if chunk["post_id"] in active]
    if not candidates:
        return []

    query_vector = embed_query(question)
    # A post may have been deleted while the Gemini request was in progress.
    return rank_chunks(query_vector, candidates, db.active_post_ids())


def rank_chunks(query_vector, candidates, active):
    scored = (
        (cosine_similarity(query_vector, chunk["vector"]), chunk["chunk_id"], chunk)
        for chunk in candidates if chunk["post_id"] in active
    )
    results = sorted(scored, key=lambda item: (-item[0], item[1]))[:TOP_K]
    return [
        {"score": score, **{key: value for key, value in chunk.items() if key != "vector"}}
        for score, _, chunk in results
    ]


@click.command("rag-search")
@click.argument("question")
@click.option("--without-tags", is_flag=True, help="Search the index built without tags.")
@with_appcontext
def rag_search(question, without_tags):
    """Inspect the top five passages for a question."""
    try:
        results = search_chunks(question, without_tags=without_tags)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
        raise click.ClickException(str(error)) from error

    if not results:
        click.echo("검색할 수 있는 게시글이 없어요.")
    for rank, chunk in enumerate(results, 1):
        section = f" › {chunk['section']}" if chunk["section"] else ""
        click.echo(f"{rank}. {chunk['score']:.4f} {chunk['title']}{section} · {chunk['chunk_id']}")
        click.echo(f"   게시판 {chunk['detail_url']}")
        if chunk["source_url"]:
            click.echo(f"   원문 {chunk['source_url']}")
