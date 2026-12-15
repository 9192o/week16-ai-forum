"""질문 벡터와 가장 비슷한 chunk 찾기. RAG "질문할 때"의 검색 단계.

흐름: 질문 벡터 → 모든 chunk와 코사인 유사도 → 점수 높은 k개(top-k) → 게시글 단위로 묶기 → 근거가 충분한지 판단

왜 벡터 DB 없이 전부 비교하나: 조각이 수십~수백 개라 하나씩 다 비교해도 충분히 빠르고,
계산 과정이 코드에 그대로 보여서 "왜 이 글이 나왔는지" 설명할 수 있다.

이 파일은 벡터(숫자 배열)만 다룬다. 글자를 벡터로 바꾸는 일은 rag/embedder.py가 맡는다.
→ API 키 없이 가짜 벡터로 검색 규칙을 테스트할 수 있다.
"""
import heapq
import json
import math
import sqlite3
from dataclasses import dataclass

# LLM에게 넘길 조각 수. 적으면 근거를 놓치고, 많으면 관련 없는 글이 섞이고 토큰이 늘어난다.
TOP_K = 5


@dataclass
class Hit:
    """검색된 조각 하나."""
    chunk_id: int
    post_id: int
    title: str
    kind: str                # 'post'(본문) 또는 'comment'(댓글)
    comment_id: int | None
    text: str
    score: float             # 코사인 유사도 (-1 ~ 1)


@dataclass
class PostRef:
    """답변 아래에 보여 줄 참고 게시글 하나."""
    post_id: int
    title: str
    score: float             # 이 글의 조각 중 가장 높은 점수


@dataclass
class Retrieval:
    hits: list[Hit]          # LLM에게 context로 줄 조각 (점수 높은 순)
    posts: list[PostRef]     # 출처로 보여 줄 글 (점수 높은 순)
    best_score: float | None  # 비교할 조각이 하나도 없으면 None
    insufficient: bool       # True면 LLM에게 답을 시키지 않고 "근거가 부족하다"고 안내한다


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """두 벡터가 같은 방향을 보는 정도. 1 = 같은 방향, 0 = 관련 없음(직각), -1 = 반대 방향.

        cos = (a · b) / (|a| × |b|)

    왜 거리 대신 각도인가: 임베딩에서는 벡터의 "방향"이 뜻을 나타낸다. 길이로 나눠 주면
    길이 차이는 사라지고 방향만 비교하게 된다."""
    if len(a) != len(b):
        # 임베딩 모델을 바꾸면 벡터 길이가 달라진다. 조용히 짧은 쪽에 맞추면 엉터리 점수가 나오므로 바로 알린다.
        raise ValueError(f"벡터 길이가 다릅니다: {len(a)} != {len(b)}. 임베딩 모델을 바꿨다면 chunk를 다시 임베딩하세요.")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:   # 0으로 나누기 방지. 방향이 없는 벡터는 무엇과도 비슷하지 않다고 본다
        return 0.0
    return dot / (norm_a * norm_b)


def top_k(hits: list[Hit], k: int = TOP_K) -> list[Hit]:
    """점수 높은 순으로 k개. 점수가 같으면 chunk_id가 작은 것 먼저(실행할 때마다 순서가 바뀌지 않게)."""
    return heapq.nlargest(k, hits, key=lambda h: (h.score, -h.chunk_id))


def group_by_post(hits: list[Hit]) -> list[PostRef]:
    """조각을 게시글 단위로 묶는다. 글의 점수 = 그 글 조각 중 최고점.
    왜 평균이 아니라 최고점인가: 긴 글은 한 문단만 질문과 맞아도 좋은 근거다.
    평균을 내면 관련 없는 나머지 조각 때문에 점수가 깎여 긴 글이 손해를 본다."""
    best: dict[int, PostRef] = {}
    for h in hits:
        if h.post_id not in best or h.score > best[h.post_id].score:
            best[h.post_id] = PostRef(h.post_id, h.title, h.score)
    return sorted(best.values(), key=lambda p: (-p.score, p.post_id))


def retrieve(conn: sqlite3.Connection, query_vector: list[float], *, min_score: float, k: int = TOP_K) -> Retrieval:
    """질문 벡터로 chunks 테이블을 검색한다.

    min_score: 최고 점수가 이보다 낮으면 근거 부족으로 본다.
    왜 기본값을 두지 않았나: 알맞은 값은 임베딩 모델마다 다르다. 감으로 정한 숫자가 기본값으로 굳지 않게,
    실험(experiments/similarity_threshold.py)으로 정한 값을 부르는 쪽이 꼭 넘기게 했다."""
    rows = conn.execute(
        """SELECT c.id, c.post_id, c.kind, c.comment_id, c.text, c.embedding, p.title
           FROM chunks c JOIN posts p ON p.id = c.post_id
           WHERE c.embedding IS NOT NULL"""   # 아직 임베딩하지 않은 조각은 비교할 수 없다
    )
    scored = [
        Hit(r["id"], r["post_id"], r["title"], r["kind"], r["comment_id"], r["text"],
            cosine_similarity(query_vector, json.loads(r["embedding"])))
        for r in rows
    ]
    hits = top_k(scored, k)
    best = hits[0].score if hits else None
    return Retrieval(
        hits=hits,
        posts=group_by_post(hits),
        best_score=best,
        # top-k는 관련 글이 없어도 "그나마 가까운" k개를 항상 돌려준다. 그대로 LLM에게 주면 억지로 답을 지어낼 수 있어서
        # 1등 점수로 한 번 거른다. 이때도 hits·posts는 남겨 둔다 → 화면(05-2)에서 "가장 가까운 글"로 보여 준다.
        insufficient=best is None or best < min_score,
    )
