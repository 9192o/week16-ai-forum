import click

from .gemini import EMBEDDING_MODEL, document_prompt, embed_text
from .rag_search import cosine_similarity, embed_query


QUESTION = "같은 파드 안에서 localhost로 통신할 수 있어?"
EXAMPLES = (
    ("파드 네트워킹", "같은 쿠버네티스 파드의 컨테이너는 네트워크 네임스페이스를 공유하므로 localhost로 통신할 수 있다."),
    ("퀵 정렬", "퀵 정렬은 피벗을 골라 배열을 나누고 각 부분을 재귀적으로 정렬한다."),
)


@click.command("rag-embedding-check")
def rag_embedding_check():
    """Compare one question against two example passages using Gemini."""
    question_vector = embed_query(QUESTION)
    click.echo(f"모델: {EMBEDDING_MODEL} · 벡터 차원: {len(question_vector)}")
    click.echo(f"질문: {QUESTION}")
    for title, text in EXAMPLES:
        vector = embed_text(document_prompt(title, text))
        try:
            score = cosine_similarity(question_vector, vector)
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        click.echo(f"{title}: {score:.4f}")
