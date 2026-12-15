"""유사도 점수 → 높음·중간·낮음. 기준값도 여기에 모아 둔다.

기준값은 감으로 정하지 않고 experiments/similarity_threshold.py의 결과로 정한다.
모델마다 점수가 몰리는 구간이 달라서, 임베딩 모델을 바꾸면 실험부터 다시 해야 한다.
"""
from dataclasses import dataclass

import llm
from rag.retriever import cosine_similarity


@dataclass(frozen=True)
class Thresholds:
    mid: float    # 이상이면 '중간'. 질문 검색에서는 이보다 낮으면 근거 부족
    high: float   # 이상이면 '높음'

    def level(self, score: float) -> str:
        return "high" if score >= self.high else "mid" if score >= self.mid else "low"


# 왜 두 벌인가: 짧은 질문과 글을 비교할 때와, 글과 글을 비교할 때는 점수가 나오는 구간이 다르다.
QUESTION: Thresholds | None = Thresholds(mid=0.379, high=0.482)   # 질문 ↔ 글 (챗봇)
POST: Thresholds | None = Thresholds(mid=0.428, high=0.731)        # 글 ↔ 글 (중복 확인)


def question_thresholds() -> Thresholds:
    if QUESTION is None:
        raise llm.AIError("not_calibrated", "AI 도우미가 아직 준비 중이에요. 유사도 기준값을 정해야 해요.")
    return QUESTION


def post_thresholds() -> Thresholds:
    if POST is None:
        raise llm.AIError("not_calibrated", "유사도 판단을 아직 쓸 수 없어요. 유사도 기준값을 정해야 해요.")
    return POST


def post_similarity(a: list[list[float]], b: list[list[float]]) -> float:
    """글 두 개의 유사도 = 본문 조각끼리 비교한 점수 중 최고점. 검색(group_by_post)과 같은 규칙이다."""
    return max(cosine_similarity(x, y) for x in a for y in b)
