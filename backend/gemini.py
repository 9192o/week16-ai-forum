import json
import os
import re
from math import isfinite
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import click


MODEL = "gemini-3.1-flash-lite"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIMENSIONS = 768
EMBEDDING_ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBEDDING_MODEL}:embedContent"
BATCH_EMBEDDING_ENDPOINT = EMBEDDING_ENDPOINT.replace(":embedContent", ":batchEmbedContents")


class GeminiRateLimit(click.ClickException):
    def __init__(self, error):
        super().__init__("Gemini API가 HTTP 429를 반환했어요. 프로젝트의 사용 한도를 확인해 주세요.")
        retry_after = error.headers.get("Retry-After", "") if error.headers else ""
        header_seconds = int(retry_after) if re.fullmatch(r"[0-9]{1,8}", retry_after) else None
        self.retry_after = header_seconds if header_seconds is not None else 60
        try:
            details = json.load(error)["error"].get("details", [])
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            details = []
        for detail in details if isinstance(details, list) else []:
            if not isinstance(detail, dict):
                continue
            delay = re.fullmatch(r"([0-9]{1,8})(?:\.[0-9]+)?s", str(detail.get("retryDelay", "")))
            if delay:
                self.retry_after = max(header_seconds or 0, int(delay[1]) + 1)
            for violation in detail.get("violations") or []:
                if not isinstance(violation, dict):
                    continue
                quota = str(violation.get("quotaId", "")).lower()
                limit = violation.get("quotaValue")
                if "perday" in quota or str(limit) == "0":
                    self.retry_after = None
                    return


def request_gemini(endpoint, payload):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise click.ClickException("GEMINI_API_KEY 환경 변수를 설정해 주세요.")

    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    request.add_unredirected_header("X-Goog-Api-Key", api_key)

    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 429:
            raise GeminiRateLimit(error) from None
        hints = {
            400: "API 키와 요청 설정을 확인해 주세요.",
            403: "API 키의 프로젝트 권한을 확인해 주세요.",
            404: "프로젝트에서 사용할 수 있는 모델인지 확인해 주세요.",
        }
        raise click.ClickException(
            f"Gemini API가 HTTP {error.code}를 반환했어요. {hints.get(error.code, '잠시 후 다시 확인해 주세요.')}"
        ) from None
    except (URLError, TimeoutError):
        raise click.ClickException("Gemini API에 연결하지 못했어요. 네트워크 상태를 확인해 주세요.") from None
    except ValueError:
        raise click.ClickException("Gemini API 응답을 JSON으로 읽지 못했어요.") from None


def embedding_payload(text):
    return {
        "content": {"parts": [{"text": text}]},
        "output_dimensionality": EMBEDDING_DIMENSIONS,
    }


def read_vector(embedding):
    vector = embedding.get("values") if isinstance(embedding, dict) else None
    if (isinstance(vector, list) and len(vector) == EMBEDDING_DIMENSIONS
            and all(type(value) in (int, float) and isfinite(value) for value in vector)
            and any(vector)):
        return vector
    raise click.ClickException("Gemini API가 임베딩 벡터를 반환하지 않았어요.")


def document_prompt(title, text):
    return f"title: {title} | text: {text}"


def embed_text(text):
    result = request_gemini(EMBEDDING_ENDPOINT, embedding_payload(text))
    return read_vector(result.get("embedding") if isinstance(result, dict) else None)


def embed_documents(prompts):
    result = request_gemini(BATCH_EMBEDDING_ENDPOINT, {
        "requests": [
            {"model": f"models/{EMBEDDING_MODEL}", **embedding_payload(prompt)}
            for prompt in prompts
        ],
    })
    vectors = result.get("embeddings") if isinstance(result, dict) else None
    if not isinstance(vectors, list) or len(vectors) != len(prompts):
        raise click.ClickException("요청한 문서 수와 Gemini가 반환한 벡터 수가 달라요.")
    return [read_vector(vector) for vector in vectors]


@click.command("gemini-check")
def gemini_check():
    """Check whether Gemini can answer a short test question."""
    result = request_gemini(ENDPOINT, {
        "contents": [{"parts": [{"text": "스레드 풀을 한국어 한 문장으로 설명해 줘."}]}],
        "generationConfig": {"maxOutputTokens": 256},
    })
    try:
        parts = result["candidates"][0]["content"]["parts"]
        answer = "\n".join(part["text"] for part in parts if "text" in part and not part.get("thought")).strip()
    except (KeyError, IndexError, TypeError):
        answer = ""
    if not answer:
        raise click.ClickException("Gemini API가 표시할 답변을 반환하지 않았어요.")

    click.echo(answer)
