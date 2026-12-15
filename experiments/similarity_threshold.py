"""유사도 기준값 실험. 정답을 아는 예시의 점수를 재서, 기준값을 감이 아니라 결과로 정한다.

    python -m experiments.similarity_threshold

실험 1) 글 ↔ 글: seed/pairs.json의 거의 같은 쌍 / 비슷한 쌍 / 무관한 쌍  → 중복 확인의 높음·중간 기준
실험 2) 질문 ↔ 글: experiments/questions.json의 답 있는 질문 / 답 없는 질문 → 챗봇의 근거 부족 기준

출력한 표는 README에 넣고, 추천값을 rag/similarity.py에 적는다.
"""
import json
import statistics
from contextlib import closing
from pathlib import Path

import db
import llm
from rag.retriever import retrieve
from rag.similarity import post_similarity

ROOT = Path(__file__).resolve().parent.parent


def best_cut(lower: list[float], upper: list[float]) -> tuple[float, int]:
    """아래 묶음과 위 묶음을 가장 잘 가르는 값과, 그때 틀리는 개수.

    점수 사이의 중간값을 모두 후보로 놓고 가장 적게 틀리는 것을 고른다. 똑같이 적게 틀리면 두 점수 사이가
    가장 넓은 곳을 고른다 → 새 글이 들어와 점수가 조금 흔들려도 결과가 쉽게 뒤집히지 않는다."""
    scores = sorted({*lower, *upper})
    if len(scores) < 2:
        raise ValueError("서로 다른 점수가 2개 이상 필요해요")
    def cost(gap):
        cut = sum(gap) / 2
        wrong = sum(s >= cut for s in lower) + sum(s < cut for s in upper)
        return wrong, gap[0] - gap[1]
    gap = min(zip(scores, scores[1:]), key=cost)
    return round(sum(gap) / 2, 3), cost(gap)[0]


def row(label: str, scores: list[float]) -> str:
    return f"| {label} | {len(scores)} | {min(scores):.3f} | {statistics.median(scores):.3f} | {max(scores):.3f} |"


HEADER = "| 묶음 | 개수 | 최저 | 가운데 | 최고 |\n| --- | ---: | ---: | ---: | ---: |"


def main() -> None:
    posts = json.loads((ROOT / "seed/posts.json").read_text(encoding="utf-8"))
    pairs = json.loads((ROOT / "seed/pairs.json").read_text(encoding="utf-8"))
    questions = json.loads((ROOT / "experiments/questions.json").read_text(encoding="utf-8"))

    with closing(db.connect()) as conn:
        ids = {p["key"]: conn.execute("SELECT id FROM posts WHERE title = ? AND author = ?", (p["title"], p["author"])).fetchone()["id"]
               for p in posts}
        if conn.execute("SELECT COUNT(*) FROM chunks WHERE embedding IS NULL").fetchone()[0]:
            raise SystemExit("벡터가 없는 조각이 있어요. 먼저 python -m rag.embedder 를 실행하세요.")
        vectors = {key: [json.loads(r["embedding"]) for r in conn.execute(
            "SELECT embedding FROM chunks WHERE post_id = ? AND kind = 'post'", (pid,))] for key, pid in ids.items()}

        print("## 실험 1. 글 ↔ 글\n")
        groups = {g: [post_similarity(vectors[a], vectors[b]) for a, b in pairs[g]] for g in ("near_duplicate", "similar", "unrelated")}
        print(HEADER)
        for label, g in (("거의 같은 글", "near_duplicate"), ("비슷한 주제", "similar"), ("무관한 글", "unrelated")):
            print(row(label, groups[g]))
        high, high_wrong = best_cut(groups["similar"], groups["near_duplicate"])
        mid, mid_wrong = best_cut(groups["unrelated"], groups["similar"])
        print(f"\n추천: POST = Thresholds(mid={mid}, high={high})  (틀린 쌍: 중간 {mid_wrong}개, 높음 {high_wrong}개)\n")

        print("## 실험 2. 질문 ↔ 글\n")
        asked = [q for q, _ in questions["answerable"]] + questions["unanswerable"]
        found = [retrieve(conn, v, min_score=0) for v in llm.embed(asked)]
    n = len(questions["answerable"])
    yes, no = [f.best_score for f in found[:n]], [f.best_score for f in found[n:]]
    print(HEADER)
    print(row("답 있는 질문", yes))
    print(row("답 없는 질문", no))
    mid, wrong = best_cut(no, yes)
    # '높음'은 "답이 있는 질문 중에서도 잘 맞는 편"이라는 뜻으로, 답 있는 질문의 가운데 점수를 쓴다.
    print(f"\n추천: QUESTION = Thresholds(mid={mid}, high={round(statistics.median(yes), 3)})  (틀린 질문: {wrong}개 / {len(asked)}개)\n")

    hit = 0
    for (q, keys), f in zip(questions["answerable"], found):
        ok = f.posts[0].post_id in {ids[k] for k in keys}
        hit += ok
        if not ok or f.best_score < mid:
            print(f"- 확인 필요: '{q}' → {f.best_score:.3f} {f.posts[0].title}{'' if ok else ' (정답 글이 아님)'}")
    for q, f in zip(questions["unanswerable"], found[n:]):
        if f.best_score >= mid:
            print(f"- 걸러지지 않음: '{q}' → {f.best_score:.3f} {f.posts[0].title}")
    print(f"\n1등이 정답 글인 질문: {hit}개 / {n}개")


if __name__ == "__main__":
    try:
        main()
    except llm.AIError as e:
        raise SystemExit(f"실패 ({e.code}): {e.message}")
