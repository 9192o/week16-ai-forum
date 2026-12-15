from os import getenv

from openai import OpenAI

EMBEDDING_MODEL_URL = getenv("EMBEDDING_MODEL_URL", "http://127.0.0.1:8081/v1")
RAG_MODEL_URL = getenv("RAG_MODEL_URL", "http://127.0.0.1:8082/v1")
EMBEDDING_MODEL_ID = getenv("EMBEDDING_MODEL_ID", r".\Qwen3-Embedding-4B-Q4_K_M.gguf")
RAG_MODEL_ID = getenv("RAG_MODEL_ID", r".\EXAONE-3.5-2.4B-Instruct-Q4_K_M.gguf")
ANSWER_MAX_TOKENS = 512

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

    data = getattr(response, "data", None)
    if (
        not isinstance(data, list)
        or not data
        or not isinstance(getattr(data[0], "embedding", None), list)
    ):
        raise ValueError("Embedding response contains no vectors.")
    return data[0].embedding


def count_embedding_tokens(text: str) -> int:
    server_url = EMBEDDING_MODEL_URL.rstrip("/").removesuffix("/v1")
    response = embedding_client.post(
        f"{server_url}/tokenize",
        cast_to=dict,
        body={"content": text, "add_special": True},
    )
    return len(response["tokens"])


def answer_context_size() -> int:
    server_url = RAG_MODEL_URL.rstrip("/").removesuffix("/v1")
    response = rag_client.get(f"{server_url}/props", cast_to=dict)
    settings = (
        response.get("default_generation_settings")
        if isinstance(response, dict)
        else None
    )
    size = settings.get("n_ctx") if isinstance(settings, dict) else None
    if type(size) is not int or size <= 0:
        raise ValueError("Answer server returned no context size.")
    return size


def count_answer_tokens(text: str) -> int:
    server_url = RAG_MODEL_URL.rstrip("/").removesuffix("/v1")
    response = rag_client.post(
        f"{server_url}/tokenize",
        cast_to=dict,
        body={"content": text, "add_special": True},
    )
    tokens = response.get("tokens") if isinstance(response, dict) else None
    if not isinstance(tokens, list):
        raise ValueError("Answer tokenizer returned no tokens.")
    return len(tokens)


def generate_answer(
    system_prompt: str, user_prompt: str, *, schema: dict | None = None
) -> str:
    response = rag_client.chat.completions.create(
        model=RAG_MODEL_ID,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=ANSWER_MAX_TOKENS,
        timeout=60.0,
        response_format=(
            {
                "type": "json_schema",
                "json_schema": {"name": "grounded_answer", "schema": schema},
            }
            if schema is not None
            else None
        ),
    )

    choices = getattr(response, "choices", None)
    if (
        not isinstance(choices, list)
        or not choices
        or getattr(choices[0], "finish_reason", None) != "stop"
    ):
        raise ValueError("EXAONE did not return a complete answer.")
    message = getattr(getattr(choices[0], "message", None), "content", None)
    if not isinstance(message, str) or not message.strip():
        raise ValueError("EXAONE returned an empty answer.")

    return message
