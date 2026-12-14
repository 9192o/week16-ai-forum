from sentence_transformers import SentenceTransformer

model = SentenceTransformer("intfloat/multilingual-e5-small")

question = "문맥 교환 비용이 왜 커?"

docs = [
    "프로세스와 스레드 차이, 그리고 문맥 교환이 왜 비싼가요?",                        # A: 닮은 질문 (18번 글 제목)
    "스레드를 바꿀 때 레지스터를 저장하고 TLB와 캐시가 비워져서 다시 채우는 데 시간이 든다.",  # B: 답이 있는 설명
    "파이썬 f-string은 중괄호 안에 식을 넣어 값을 문자열로 만든다.",                  # C: 무관한 글
]

def scores(q_prefix, d_prefix):
    q = model.encode(q_prefix + question, normalize_embeddings=True)
    d = model.encode([d_prefix + x for x in docs], normalize_embeddings=True)
    return d @ q

print("벡터 모양:", model.encode("테스트").shape)
print("접두어 없음   :", scores("", ""))
print("query/passage :", scores("query: ", "passage: "))