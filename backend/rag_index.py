import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import sleep

import click
from flask import current_app
from flask.cli import with_appcontext

from .gemini import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, GeminiRateLimit, document_prompt, embed_documents
from .rag_chunks import chunk_documents, embedding_text


BATCH_SIZE = 16
MAX_RETRIES = 2
MAX_RETRY_WAIT = 120


def embed_batch(prompts, request_interval):
    for attempt in range(MAX_RETRIES + 1):
        try:
            return embed_documents(prompts)
        except GeminiRateLimit as error:
            if error.retry_after is None or error.retry_after > MAX_RETRY_WAIT or attempt == MAX_RETRIES:
                raise click.ClickException(
                    "Gemini 호출 제한으로 중단했어요. 사용 한도를 확인하고 같은 명령을 다시 실행하면 이어서 처리해요."
                ) from None
            wait = max(request_interval, error.retry_after)
            click.echo(f"Gemini 호출 한도에 도달했어요. {wait:g}초 후 같은 요청을 다시 보냅니다.")
            sleep(wait)


def cached_vectors(cache, prompts, request_interval):
    vectors = {}
    items = list(prompts.items())
    sent_batch = False
    for start in range(0, len(items), BATCH_SIZE):
        batch = items[start:start + BATCH_SIZE]
        with cache:
            cache.execute("BEGIN IMMEDIATE")
            misses = {}
            for digest, prompt in batch:
                cached = cache.execute("SELECT vector FROM vectors WHERE digest=?", (digest,)).fetchone()
                if cached is None:
                    misses[digest] = prompt
                else:
                    vectors[digest] = json.loads(cached[0])
            if not misses:
                continue
            if sent_batch:
                sleep(request_interval)
            elif vectors:
                click.echo(f"로컬에 저장된 벡터 {len(vectors)}개부터 이어서 처리합니다.")
            fresh = dict(zip(misses, embed_batch(list(misses.values()), request_interval)))
            sent_batch = True
            cache.executemany("INSERT INTO vectors VALUES (?, ?)",
                              [(digest, json.dumps(vector)) for digest, vector in fresh.items()])
            vectors.update(fresh)
        click.echo(f"임베딩 준비: {len(vectors)}/{len(items)}개 고유 입력")
    return vectors


@click.command("build-rag-index")
@click.option("--without-tags", is_flag=True, help="Build a second index without tags in its embedding inputs.")
@click.option("--request-interval", type=click.IntRange(min=1, max=120), default=16, show_default=True,
              help="Seconds between Gemini requests.")
@with_appcontext
def build_rag_index(without_tags, request_interval):
    """Chunk the Day 2 export and store Gemini embeddings locally."""
    directory = Path(current_app.config["DATABASE"]).parent
    source = directory / "rag_documents.json"
    output = directory / ("rag_index_without_tags.json" if without_tags else "rag_index.json")
    try:
        source_data = source.read_bytes()
        chunks = list(chunk_documents(json.loads(source_data)))
        if not chunks:
            raise click.ClickException("검색 조각이 없어요. 먼저 export-rag를 실행해 주세요.")

        prompts = {}
        keys = []
        for chunk in chunks:
            # The Gemini prompt already carries the title in its own field.
            body = embedding_text({**chunk, "title": ""}, include_tags=not without_tags)
            prompt = document_prompt(chunk["title"], body)
            digest = sha256(json.dumps([EMBEDDING_MODEL, EMBEDDING_DIMENSIONS, prompt]).encode()).hexdigest()
            keys.append(digest)
            prompts[digest] = prompt

        with closing(sqlite3.connect(directory / "rag_embedding_cache.sqlite3", timeout=30)) as cache:
            cache.execute("CREATE TABLE IF NOT EXISTS vectors (digest TEXT PRIMARY KEY, vector TEXT NOT NULL)")
            vectors = cached_vectors(cache, prompts, request_interval)

        if source.read_bytes() != source_data:
            raise click.ClickException("실행 중 검색 문서가 바뀌었어요. 명령을 다시 실행해 주세요.")
        index = {
            "model": EMBEDDING_MODEL,
            "dimensions": EMBEDDING_DIMENSIONS,
            "include_tags": not without_tags,
            "documents_sha256": sha256(source_data).hexdigest(),
            "chunks": [dict(chunk, vector=vectors[key]) for chunk, key in zip(chunks, keys)],
        }
        content = json.dumps(index, ensure_ascii=False, allow_nan=False) + "\n"
        with click.open_file(str(output), "w", encoding="utf-8", atomic=True) as file:
            file.write(content)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
        raise click.ClickException(f"검색 인덱스를 저장하지 못했어요. {error}") from error
    click.echo(f"검색 벡터 {len(chunks)}개를 저장했어요. {output}")
