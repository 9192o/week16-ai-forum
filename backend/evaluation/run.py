"""Run labeled CS1QA queries against the indexed database and the active model servers."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openai import APIError

from app.db import connect_db
from app.model_clients import generate_answer
from app.rag_answer import (
    SYSTEM_PROMPT,
    DraftAnswer,
    _pack_evidence,
    _retrieve,
    _user_prompt,
    _verify_answer,
    answer_question,
)
from app.rag_search import read_source_text, search_chunks, search_with_fallback


def post(url, endpoint, **payload):
    request = Request(
        f"{url}/api/rag/{endpoint}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=90) as response:
            return json.load(response)
    except HTTPError as error:
        return {"status": "error", "http_status": error.code, **json.load(error)}


def measure_search(case):
    chunks = sorted(search_chunks(case["question"]), key=lambda chunk: -chunk.score)
    scores = {}
    for chunk in chunks:
        scores.setdefault(chunk.post_id, chunk.score)
    target_id = int(case["post_id"]) if case["post_id"] else None
    ranks = {"post_rank": None, "evidence_rank": None}
    if target_id:
        with connect_db() as conn:
            target_body = conn.execute(
                "SELECT content FROM comments WHERE post_id = ?", (target_id,)
            ).fetchone()[0]
            assert case["evidence"] in " ".join(target_body.split()), case["id"]
            equivalent = {
                post_id for (post_id,) in conn.execute(
                    "SELECT post_id FROM comments WHERE content = ?", (target_body,)
                )
            }
            rank = {
                post_id: index for index, post_id in enumerate(scores, start=1)
            }
            ranks["post_rank"] = rank.get(target_id)
            for chunk in chunks:
                if chunk.post_id not in equivalent or chunk.comment_id is None:
                    continue
                _, _, body = read_source_text(conn, chunk.post_id, chunk.comment_id)
                if case["evidence"] in " ".join(body[chunk.start_offset:chunk.end_offset].split()):
                    ranks["evidence_rank"] = rank[chunk.post_id]
                    ranks["evidence_score"] = chunk.score
                    break
    return {
        "top_score": next(iter(scores.values()), None),
        "target_score": scores.get(target_id),
        **ranks,
    }


def alternate_answers(question):
    candidates, parents = _retrieve(question)
    if not candidates:
        return {}
    results = {}
    for name, limit in (("no_expansion", 0), ("first_only", 1), ("always_code", None)):
        evidence = _pack_evidence(question, candidates, parents, expand_limit=limit)
        prompt = SYSTEM_PROMPT
        if name == "always_code":
            prompt = prompt.replace(
                "별도의 코드 예시는 사용자가 요청한 경우에만 작성하세요.",
                "확인된 해결 방법은 코드 예시를 항상 작성하세요.",
            )
        try:
            raw = generate_answer(
                prompt, _user_prompt(question, evidence), schema=DraftAnswer.model_json_schema()
            )
            results[name] = _verify_answer(DraftAnswer.model_validate_json(raw), evidence).model_dump()
        except (ValueError, APIError) as error:
            results[name] = {"status": "error", "error": str(error)}
    return results


def verify_excerpts(search, answer):
    entries = search["results"] + answer.get("items", [])
    with connect_db() as conn:
        for entry in entries:
            for source in entry["excerpts"]:
                title, body, comment = read_source_text(
                    conn, source["post_id"], source["comment_id"]
                )
                assert title == source["post_title"], source["post_id"]
                assert source["excerpt"] in (comment if source["comment_id"] else body), source["post_id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("split", choices=["T", "H"])
    parser.add_argument("--url", help="Use the HTTP API at this origin for the default runs.")
    parser.add_argument("--alternates", nargs="*", default=[], metavar="CASE_ID")
    parser.add_argument("--search-only", action="store_true")
    args = parser.parse_args()
    with args.cases.open(encoding="utf-8", newline="") as file:
        cases = list(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE))
    selected = [case for case in cases if case["id"].startswith(args.split)]
    assert len(selected) == (20 if args.split == "T" else 30)
    for case in selected:
        question = case["question"]
        row = {**case, **measure_search(case)}
        if args.search_only:
            print(json.dumps(row, ensure_ascii=False), flush=True)
            continue
        started = perf_counter()
        search = (
            post(args.url, "search", query=question) if args.url
            else search_with_fallback(question).model_dump()
        )
        row["search_ms"] = round((perf_counter() - started) * 1000)
        started = perf_counter()
        try:
            answer = (
                post(args.url, "ask", question=question) if args.url
                else answer_question(question).model_dump()
            )
        except (ValueError, APIError) as error:
            answer = {"status": "error", "error": str(error)}
        row["ask_ms"] = round((perf_counter() - started) * 1000)
        assert search["mode"] == "semantic", case["id"]
        verify_excerpts(search, answer)
        row.update(search=search, answer=answer)
        if case["id"] in args.alternates:
            row["alternates"] = alternate_answers(question)
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
