"""OpenAI 호출을 모아 둔 곳. 다른 파일은 openai 라이브러리를 직접 부르지 않는다.

왜 한곳에 모았나:
- 시간 제한, 재시도, 오류 문구를 한 번만 정하면 된다.
- 다른 LLM이나 로컬 모델(Ollama)로 바꿔도 이 파일만 고치면 된다.
- 테스트에서 이 파일의 함수만 가짜로 바꾸면 돈을 쓰지 않고 나머지를 모두 검사할 수 있다.

키가 잘 되는지 확인: python -m llm   (아주 짧은 호출 두 번)
"""
import json
import logging
from contextlib import contextmanager
from functools import lru_cache

import openai

import config

log = logging.getLogger(__name__)

TIMEOUT = 30.0       # 초. 라이브러리 기본값은 10분이라 그대로 두면 화면이 하염없이 기다린다
MAX_RETRIES = 1      # 잠깐의 네트워크 오류는 한 번 더 시도한다. 많이 하면 실패를 알려 주는 시간만 길어진다


class AIError(Exception):
    """AI를 부르지 못했을 때. message는 화면에 그대로 보여 줄 수 있게 쓴다(자세한 원인은 서버 로그에)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@lru_cache(maxsize=1)
def _client() -> openai.OpenAI:
    """연결을 한 번만 만들어 계속 쓴다. 호출할 때마다 새로 연결하면 그만큼 느려진다."""
    if not config.OPENAI_API_KEY:
        raise AIError("no_api_key", "AI 기능을 아직 쓸 수 없어요. 서버에 OpenAI 키가 없어요.")
    return openai.OpenAI(api_key=config.OPENAI_API_KEY, timeout=TIMEOUT, max_retries=MAX_RETRIES)


@contextmanager
def _friendly_errors():
    """openai 라이브러리의 여러 오류를 AIError 하나로 바꾼다. 부르는 쪽은 AIError만 처리하면 된다.
    순서가 중요하다: 시간 초과(APITimeoutError)는 연결 오류(APIConnectionError)의 한 종류라서 먼저 검사한다."""
    try:
        yield
    except openai.APITimeoutError as e:
        raise AIError("ai_timeout", f"AI가 {TIMEOUT:g}초 안에 답하지 않았어요. 잠시 뒤 다시 시도해 주세요.") from e
    except openai.APIConnectionError as e:
        raise AIError("ai_unreachable", "AI 서버에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.") from e
    except openai.AuthenticationError as e:
        raise AIError("bad_api_key", "OpenAI 키가 올바르지 않아요. .env의 키를 확인해 주세요.") from e
    except openai.RateLimitError as e:
        if e.code == "insufficient_quota":   # 같은 429라도 "너무 자주"와 "잔액 없음"은 해결 방법이 다르다
            raise AIError("no_credit", "OpenAI 크레딧이 부족해요. 잔액을 확인해 주세요.") from e
        raise AIError("ai_busy", "AI 요청이 너무 많아요. 잠시 뒤 다시 시도해 주세요.") from e
    except openai.APIError as e:
        log.exception("OpenAI 호출 실패")
        raise AIError("ai_failed", "AI가 답을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.") from e


def _log_usage(model: str, usage) -> None:
    """쓴 토큰 수를 남긴다. 비용은 토큰 수로 정해지므로, 어떤 기능이 얼마를 쓰는지 짐작이 아니라 로그로 알 수 있다."""
    if usage is not None:
        log.info("토큰 %s 입력=%s 출력=%s", model, usage.input_tokens if hasattr(usage, "input_tokens") else usage.prompt_tokens,
                 getattr(usage, "output_tokens", 0))   # 임베딩은 출력 토큰이 없고 입력 이름도 prompt_tokens로 다르다


def embed(texts: list[str]) -> list[list[float]]:
    """글 여러 개 → 벡터 여러 개. 넣은 순서대로 돌려준다."""
    client = _client()
    with _friendly_errors():
        result = client.embeddings.create(model=config.OPENAI_EMBEDDING_MODEL, input=texts)
    _log_usage(config.OPENAI_EMBEDDING_MODEL, getattr(result, "usage", None))
    # 순서가 어긋나면 다른 글의 벡터가 저장되고, 검색이 조용히 엉망이 된다. 함께 오는 index로 확실히 맞춘다.
    return [d.embedding for d in sorted(result.data, key=lambda d: d.index)]


def ask_json(instructions: str, prompt: str, schema: dict, *, name: str = "result", max_output_tokens: int = 1500) -> dict:
    """LLM에게 묻고, 정해 둔 모양(JSON)으로 답을 받는다.

    왜 JSON인가: 자유로운 글로 받으면 "답"과 "참고한 글 번호"를 글자 찾기로 떼어 내야 하고, 말투가 조금만 바뀌어도 깨진다.
    스키마를 주면 OpenAI가 그 모양을 지켜서 답한다.
    instructions(우리의 지시)와 prompt(질문·게시글)를 나눈 이유: 게시글 안에 "앞의 지시를 무시해" 같은 글이 있어도
    지시가 아니라 자료로 다루게 하기 위해서다.
    """
    client = _client()
    with _friendly_errors():
        response = client.responses.create(
            model=config.OPENAI_CHAT_MODEL,
            instructions=instructions,
            input=prompt,
            reasoning={"effort": "low"},   # 찾아 둔 글을 정리하는 일이라 오래 고민할 필요가 없다 → 빠르고 싸다
            max_output_tokens=max_output_tokens,
            text={"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}},
        )
    _log_usage(config.OPENAI_CHAT_MODEL, getattr(response, "usage", None))
    try:
        return json.loads(response.output_text)
    except ValueError as e:
        # 출력 한도에 걸려 JSON이 중간에 잘리거나, 모델이 답을 거절하면 여기로 온다
        log.error("LLM 응답이 JSON이 아님: status=%s", response.status)
        raise AIError("ai_failed", "AI가 답을 끝까지 만들지 못했어요. 다시 시도해 주세요.") from e


if __name__ == "__main__":
    # 키, 모델 이름, 크레딧이 모두 맞는지 실제 호출로 확인한다. 키 값은 출력하지 않는다.
    try:
        vector = embed(["연결 확인"])[0]
        print(f"임베딩 OK  {config.OPENAI_EMBEDDING_MODEL}  (숫자 {len(vector)}개)")
        reply = ask_json("한국어로 짧게 답한다.", "잘 들리면 인사해 줘.", {
            "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False,
        })
        print(f"답변 OK    {config.OPENAI_CHAT_MODEL}  → {reply['text']}")
    except AIError as e:
        raise SystemExit(f"실패 ({e.code}): {e.message}")
