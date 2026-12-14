from pathlib import Path
import sqlite3

import click
from flask import current_app
from flask.cli import with_appcontext

from . import db
from .rag_answer import answer_ranked
from .rag_search import embed_query, load_search_index, rank_chunks


QUESTIONS = (
    ("같은 파드 안에서 localhost로 통신할 수 있어?", "쿠버네티스 파드"),
    ("브라우저가 실제 HTTP 요청 전에 OPTIONS를 보내는 이유가 뭐야?", "교차 출처 리소스 공유(CORS)"),
    ("TCP 연결을 시작할 때 SYN, SYN-ACK, ACK는 어떤 순서로 오가?", "TCP 3단계 연결 설정"),
    ("MCP에서 호스트, 클라이언트, 서버는 각각 무슨 일을 해?", "모델 컨텍스트 프로토콜의 핵심 개념"),
    ("조선 후기 한양의 시장에서 쌀 한 섬의 가격은 얼마였어?", None),
)


def first_rank(chunks, title):
    if title is None:
        return "해당 없음"
    return str(next((rank for rank, chunk in enumerate(chunks, 1) if chunk["title"] == title), "5위 밖"))


def describe_chunk(chunk):
    if chunk is None:
        return "—"
    section = f" › {chunk['section']}" if chunk["section"] else ""
    label = (chunk["title"] + section).replace("|", r"\|").replace("\n", " ")
    return f"{label} ({chunk['chunk_id']}, {chunk['score']:.4f})"


@click.command("rag-compare-tags")
@with_appcontext
def rag_compare_tags():
    """Compare the top five chunks for fixed questions, with and without tags."""
    output = Path(current_app.config["DATABASE"]).with_name("rag_tag_comparison.md")
    try:
        tagged, untagged = load_search_index(), load_search_index(without_tags=True)
        tagged_sources = [{key: value for key, value in chunk.items() if key != "vector"} for chunk in tagged["chunks"]]
        untagged_sources = [{key: value for key, value in chunk.items() if key != "vector"} for chunk in untagged["chunks"]]
        if (tagged.get("include_tags") is not True or untagged.get("include_tags") is not False
                or tagged["documents_sha256"] != untagged["documents_sha256"]
                or tagged_sources != untagged_sources):
            raise ValueError("두 인덱스의 문서가 달라요. 같은 export-rag 결과로 두 인덱스를 다시 만들어 주세요.")

        active = db.active_post_ids()
        lines = [
            "# Day 3 · 태그 유무 검색 실험",
            "",
            f"모델은 `{tagged['model']}`, 벡터는 {tagged['dimensions']}차원이다. "
            f"같은 검색 조각 {len(tagged_sources)}개에서 태그 입력만 바꿨다. "
            "질문마다 동일한 질문 벡터로 두 인덱스의 상위 5개 조각을 비교했다.",
        ]
        summary = [
            "", "## 순위 요약", "",
            "| 질문 | 기대 게시글 | 태그 포함 첫 순위 | 태그 제외 첫 순위 | 같은 조각 수 |",
            "| --- | --- | --- | --- | ---: |",
        ]
        details = []
        for number, (question, expected) in enumerate(QUESTIONS, 1):
            vector = embed_query(question)
            with_tags = rank_chunks(vector, tagged["chunks"], active)
            without_tags = rank_chunks(vector, untagged["chunks"], active)
            shared = len({chunk["chunk_id"] for chunk in with_tags} & {chunk["chunk_id"] for chunk in without_tags})
            with_rank, without_rank = first_rank(with_tags, expected), first_rank(without_tags, expected)
            summary.append(f"| {number} | {expected or '없음'} | {with_rank} | {without_rank} | {shared} |")
            details += [
                "", f"## {number}. {question}", "",
                "", "| 순위 | 태그 포함 | 태그 제외 |", "| --- | --- | --- |",
            ]
            for rank in range(max(len(with_tags), len(without_tags))):
                left = with_tags[rank] if rank < len(with_tags) else None
                right = without_tags[rank] if rank < len(without_tags) else None
                details.append(f"| {rank + 1} | {describe_chunk(left)} | {describe_chunk(right)} |")
            try:
                response = answer_ranked(question, with_tags)
                sources = ", ".join(source["title"] for source in response["sources"]) or "없음"
                details += ["", "태그 포함 인덱스의 답변", "", response["answer"], "", f"참고 게시글은 {sources}."]
            except click.ClickException as error:
                details += ["", f"태그 포함 인덱스의 답변은 확인하지 못했다. {error.format_message()}"]
            click.echo(f"질문 {number}/{len(QUESTIONS)} 비교 완료")

        with click.open_file(str(output), "w", encoding="utf-8", atomic=True) as file:
            file.write("\n".join(lines + summary + details) + "\n")
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:
        raise click.ClickException(str(error)) from error
    click.echo(f"비교 결과 저장: {output}")
