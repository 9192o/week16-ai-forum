"""threshold 측정: 답 있는 질문 / 답 없는 질문의 점수 분포를 모델별로 비교한다.

실행: python -m experiments.threshold_test
DB는 읽기만 한다. chunk 벡터는 모델마다 메모리에서 새로 만든다.
"""
import numpy as np
from sentence_transformers import SentenceTransformer

from db import get_conn
from rag.chunker import make_chunks, embed_text
from routes.posts import fetch_post

MODELS = ["intfloat/multilingual-e5-small", "intfloat/multilingual-e5-base"]

# (질문, 정답 글 id)
ANSWERABLE = [
    ("스레드 전환이 프로세스 전환보다 싼 이유가 뭐야?", 18),
    ("문맥 교환할 때 오버헤드는 어디서 생겨?", 19),
    ("thread_yield를 부르면 스케줄러에서 무슨 일이 일어나?", 20),
    ("웹서버를 멀티스레드로 짤지 멀티프로세스로 짤지 고민이야", 21),
    ("SYN 큐가 가득 차면 새 연결은 어떻게 돼?", 22),
    ("keep-alive를 켜면 서버는 소켓을 언제 닫아?", 23),
    ("다익스트라에서 같은 노드가 큐에 여러 번 들어가도 괜찮아?", 24),
    ("해시 충돌 나면 체이닝이랑 오픈 어드레싱 중 뭘 써?", 25),
    ("chunk 크기는 어떻게 정해?", 26),
    ("한국어 검색에 로컬 임베딩 모델 써도 괜찮아?", 27),
    ("pgvector에서 코사인 거리 연산자는 뭐야?", 28),
    ("Agent가 같은 도구를 계속 부를 때 어떻게 막아?", 29),
    ("MCP랑 function calling은 뭐가 달라?", 30),
    ("LLM API 비용 줄이는 방법 있어?", 31),
    ("malloc lab 점수가 안 올라", 32),
    ("stack smashing detected 에러는 왜 나?", 8),
    ("초기화 안 한 포인터 때문에 segfault 났어", 10),
    ("GDB로 SIGABRT 원인 찾는 법", 14),
    ("코테에서 f-string을 왜 써?", 4),
    ("Vercel로 배포하는 방법", 1),
]

UNANSWERABLE = [
    "김치찌개 맛있게 끓이는 법", "오늘 서울 날씨 어때?", "축구 오프사이드 규칙",
    "영어 회화 공부법", "CSS flexbox 가운데 정렬",
    "리액트 useEffect 의존성 배열", "쿠버네티스 파드 재시작 원인", "자바 가비지 컬렉터 종류",
    "도커 이미지 크기 줄이기", "리눅스 chmod 755 뜻",
    # hard negative: 주제는 가까운데 답은 없음
    "파이썬 GIL이 뭐야?", "HTTPS TLS 핸드셰이크 과정", "B-트리 인덱스 구조",
    "퀵정렬 시간복잡도", "블록체인 합의 알고리즘",
]


def load_chunks():
    """DB의 모든 글을 chunk로 나눠 (post_id 배열, 임베딩할 글 목록)으로."""
    ids, texts = [], []
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM posts ORDER BY id")
        for pid in [r["id"] for r in cur.fetchall()]:
            post = fetch_post(cur, pid)
            for c in make_chunks(post):
                ids.append(pid)
                texts.append(embed_text(post, c))
    return np.array(ids), texts


def rank_posts(sims, ids):
    """chunk 점수 → 글 점수(그 글의 최고 chunk 점수), 높은 순 [(post_id, score)]."""
    best = {}
    for pid, s in zip(ids, sims):
        if s > best.get(pid, -1):
            best[pid] = s
    return sorted(best.items(), key=lambda x: -x[1])


def run(model_name, ids, texts):
    model = SentenceTransformer(model_name)
    P = model.encode(texts, normalize_embeddings=True, batch_size=32)

    def ask(q):
        qv = model.encode("query: " + q, normalize_embeddings=True)
        return rank_posts(P @ qv, ids)    # 정규화 벡터끼리 내적 = 코사인 유사도

    print(f"\n===== {model_name} =====")
    print("[답 있는 질문]  정답점수  등수  1등(점수)  1·2등 차")
    hit_scores, top1_ok = [], 0
    for q, want in ANSWERABLE:
        ranked = ask(q)
        order = [pid for pid, _ in ranked]
        rank = order.index(want) + 1
        score = dict(ranked)[want]
        hit_scores.append(score)
        top1_ok += rank == 1
        gap = ranked[0][1] - ranked[1][1]
        print(f"  {score:.3f}  {rank:>2}등  {ranked[0][0]:>3}({ranked[0][1]:.3f})  {gap:.3f}  {q}")

    print("[답 없는 질문]  1등점수  1등글  1·2등 차")
    miss_scores = []
    for q in UNANSWERABLE:
        ranked = ask(q)
        miss_scores.append(ranked[0][1])
        gap = ranked[0][1] - ranked[1][1]
        print(f"  {ranked[0][1]:.3f}  {ranked[0][0]:>3}  {gap:.3f}  {q}")

    hit, miss = np.array(hit_scores), np.array(miss_scores)
    print("[요약]")
    print(f"  정답 1등 적중  {top1_ok}/{len(ANSWERABLE)}")
    print(f"  답 있는 질문 정답점수  최저 {hit.min():.3f}  중앙 {np.median(hit):.3f}")
    print(f"  답 없는 질문 1등점수   최고 {miss.max():.3f}  중앙 {np.median(miss):.3f}")
    print(f"  틈(최저 - 최고)  {hit.min() - miss.max():+.3f}   (음수면 겹침)")
    for t in np.arange(0.80, 0.90, 0.01):
        lost = int((hit < t).sum())        # 답 있는데 근거 부족으로 버려지는 질문
        leak = int((miss >= t).sum())      # 답 없는데 통과해 버리는 질문
        print(f"  기준 {t:.2f}: 답 있는데 버림 {lost:>2}개 / 답 없는데 통과 {leak:>2}개")


if __name__ == "__main__":
    ids, texts = load_chunks()
    print(f"chunk {len(texts)}개")
    for m in MODELS:
        run(m, ids, texts)