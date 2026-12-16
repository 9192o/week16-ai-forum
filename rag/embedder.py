from sentence_transformers import SentenceTransformer
from rag.config import EMBED_MODEL

_model = None

def get_model():
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL)
    return _model

def embed_passages(texts):
    return get_model().encode(texts, normalize_embeddings=True, batch_size=32)

def embed_query(question):
    return get_model().encode("query: " + question, normalize_embeddings=True)

def to_pgvector(vec):
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"

def warm_up():
    """서버 시작 때 임베딩 모델을 미리 올려 첫 질문·첫 글 저장이 기다리지 않게 한다."""
    import time
    t = time.time()
    embed_query("예열")
    print(f"[예열] 임베딩 모델 준비 {time.time() - t:.1f}초")