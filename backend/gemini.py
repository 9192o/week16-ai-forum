import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import click


MODEL = "gemini-3.1-flash-lite"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


@click.command("gemini-check")
def gemini_check():
    """Check whether Gemini can answer a short test question."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise click.ClickException("GEMINI_API_KEY 환경 변수를 설정해 주세요.")

    request = Request(
        ENDPOINT,
        data=json.dumps({
            "contents": [{"parts": [{"text": "스레드 풀을 한국어 한 문장으로 설명해 줘."}]}],
            "generationConfig": {"maxOutputTokens": 256},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    request.add_unredirected_header("X-Goog-Api-Key", api_key)

    try:
        with urlopen(request, timeout=20) as response:
            result = json.load(response)
    except HTTPError as error:
        hints = {
            400: "API 키와 요청 설정을 확인해 주세요.",
            403: "API 키의 프로젝트 권한을 확인해 주세요.",
            404: "프로젝트에서 사용할 수 있는 모델인지 확인해 주세요.",
            429: "프로젝트의 무료 사용 한도와 요청 빈도를 확인해 주세요.",
        }
        raise click.ClickException(
            f"Gemini API가 HTTP {error.code}를 반환했어요. {hints.get(error.code, '잠시 후 다시 확인해 주세요.')}"
        ) from None
    except (URLError, TimeoutError):
        raise click.ClickException("Gemini API에 연결하지 못했어요. 네트워크 상태를 확인해 주세요.") from None
    except ValueError:
        raise click.ClickException("Gemini API 응답을 JSON으로 읽지 못했어요.") from None

    try:
        parts = result["candidates"][0]["content"]["parts"]
        answer = "\n".join(part["text"] for part in parts if "text" in part and not part.get("thought")).strip()
    except (KeyError, IndexError, TypeError):
        answer = ""
    if not answer:
        raise click.ClickException("Gemini API가 표시할 답변을 반환하지 않았어요.")

    click.echo(answer)
