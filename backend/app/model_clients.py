from os import getenv

from openai import OpenAI

EMBEDDING_MODEL_URL = getenv("EMBEDDING_MODEL_URL", "http://127.0.0.1:8081/v1")
RAG_MODEL_URL = getenv("RAG_MODEL_URL", "http://127.0.0.1:8082/v1")
EMBEDDING_MODEL_ID = getenv("EMBEDDING_MODEL_ID", r".\Qwen3-Embedding-4B-Q4_K_M.gguf")
RAG_MODEL_ID = getenv("RAG_MODEL_ID", r".\EXAONE-3.5-2.4B-Instruct-Q4_K_M.gguf")

embedding_client = OpenAI(
    base_url=EMBEDDING_MODEL_URL,
    api_key="local",
    timeout=30.0,
    max_retries=0,
)

rag_client = OpenAI(
    base_url=RAG_MODEL_URL,
    api_key="local",
    timeout=30.0,
    max_retries=0,
)


def embed_text(text: str) -> list[float]:
    response = embedding_client.embeddings.create(
        model=EMBEDDING_MODEL_ID,
        input=text,
        encoding_format="float",
    )

    if not response.data:
        raise ValueError("Embedding response contains no vectors.")
    return response.data[0].embedding


def count_embedding_tokens(text: str) -> int:
    server_url = EMBEDDING_MODEL_URL.rstrip("/").removesuffix("/v1")
    response = embedding_client.post(
        f"{server_url}/tokenize",
        cast_to=dict,
        body={"content": text, "add_special": True},
    )
    return len(response["tokens"])


def generate_answer(system_prompt: str, user_prompt: str) -> str:
    response = rag_client.chat.completions.create(
        model=RAG_MODEL_ID,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=512,
    )

    message = response.choices[0].message.content
    if not message or not message.strip():
        raise RuntimeError("EXAONE returned an empty answer.")

    return message
