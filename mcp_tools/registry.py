"""MCP tool 레지스트리: tool 등록, 입력 검증, 오류 응답, 호출 로그, 시간 제한.

왜 한곳에 모았나:
과제는 모든 tool에 검증·오류 응답·로그를 요구한다. tool마다 따로 짜면 하나쯤 빠뜨리기 쉽다.
그래서 tool은 "할 일"만 적고, 나머지는 모두 Registry.call()이 지나가는 길에 처리한다.
Agent도 tool 함수를 직접 부르지 않고 call()만 쓴다 → 로그에 안 남는 호출이 생기지 않는다.

    call("get_post", {"post_id": 3})
      1) 등록된 tool인가        아니면 unknown_tool
      2) 입력이 스키마에 맞나    아니면 invalid_input (tool은 실행하지 않는다)
      3) 시간 제한 안에 실행     넘으면 timeout, 예외가 나면 internal_error
      4) tool_logs에 기록       성공이든 실패든 항상
      5) 같은 모양으로 응답      {"ok": true, "data": ...} 또는 {"ok": false, "error": {"code", "message"}}

실패해도 예외를 던지지 않고 응답으로 돌려준다. 그래야 Agent가 이유를 읽고 입력을 고쳐 다시 부르거나,
최종 답변에 "왜 못 했는지"를 쓸 수 있다.
"""
import json
import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import date

import board
import db
import llm

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 5.0  # 초. DB만 읽는 tool에는 넉넉하다. LLM을 부르는 tool은 등록할 때 더 길게 준다.


class ToolError(Exception):
    """tool이 "예상한 실패"를 알릴 때 던진다(예: 없는 글). message는 화면에 그대로 보여 줄 수 있게 쓴다."""

    def __init__(self, code: str, message: str, fields: dict[str, str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.fields = fields


@dataclass(frozen=True)
class Tool:
    name: str
    description: str      # LLM이 이 설명을 읽고 tool을 고른다 → 언제 쓰는지를 적는다
    input_schema: dict    # JSON Schema. MCP의 inputSchema와 같은 형식
    run: Callable[[sqlite3.Connection, dict], dict]
    timeout: float


# ---------------------------------------------------------------- 입력 검증

# JSON Schema 중 우리가 쓰는 만큼만 직접 구현했다.
SUPPORTED_KEYS = {
    "type", "description", "default", "properties", "required", "enum", "format", "items",
    "minLength", "maxLength", "minimum", "maximum", "maxItems",
}
TYPES = {"string": (str, "문자열"), "integer": (int, "정수"), "boolean": (bool, "true/false"), "array": (list, "배열")}


def _check_schema(schema: dict, where: str) -> None:
    """등록할 때 스키마를 검사한다. 지원하지 않는 규칙을 조용히 무시하면 검증이 되는 줄 착각하게 된다."""
    unknown = set(schema) - SUPPORTED_KEYS
    if unknown:
        raise ValueError(f"{where}: 지원하지 않는 스키마 규칙 {sorted(unknown)}")
    if schema.get("format") not in (None, "date", "uri"):
        raise ValueError(f"{where}: 지원하지 않는 format {schema['format']!r}")
    for name, child in schema.get("properties", {}).items():
        _check_schema(child, f"{where}.{name}")
    if "items" in schema:
        _check_schema(schema["items"], f"{where}[]")


def _is_iso_date(value: str) -> bool:
    try:
        # fromisoformat은 "20261214"도 받아 준다. DB 날짜와 문자열로 비교하므로 YYYY-MM-DD만 통과시킨다.
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _check_value(value, schema: dict, path: str, errors: dict[str, str]):
    """값 하나를 검사한다. 문제가 있으면 errors[path]에 이유를 적고, 정리된 값을 돌려준다."""
    py_type, label = TYPES[schema["type"]]
    # 파이썬에서 True는 int이기도 하다(isinstance(True, int) == True). post_id=true가 1번 글이 되지 않게 막는다.
    if not isinstance(value, py_type) or (py_type is int and isinstance(value, bool)):
        errors[path] = f"{label} 형식이어야 해요"
        return value

    if py_type is str:
        value = value.strip()
        if len(value) < schema.get("minLength", 0):
            errors[path] = "비어 있어요" if not value else f"{schema['minLength']}자 이상이어야 해요"
        elif len(value) > schema.get("maxLength", float("inf")):
            errors[path] = f"{schema['maxLength']}자까지 쓸 수 있어요"
        elif schema.get("format") == "date" and not _is_iso_date(value):
            errors[path] = "2026-12-14 같은 날짜 형식이어야 해요"
        elif schema.get("format") == "uri" and not board.is_http_url(value):
            errors[path] = "http:// 또는 https://로 시작하는 주소여야 해요"
    elif py_type is int:
        if value < schema.get("minimum", float("-inf")):
            errors[path] = f"{schema['minimum']} 이상이어야 해요"
        elif value > schema.get("maximum", float("inf")):
            errors[path] = f"{schema['maximum']} 이하여야 해요"
    elif py_type is list:
        if len(value) > schema.get("maxItems", float("inf")):
            errors[path] = f"{schema['maxItems']}개까지 넣을 수 있어요"
        else:
            value = [_check_value(v, schema["items"], f"{path}[{i}]", errors) for i, v in enumerate(value)]

    if path not in errors and "enum" in schema and value not in schema["enum"]:
        errors[path] = f"{', '.join(map(str, schema['enum']))} 중 하나여야 해요"
    return value


def validate(args, schema: dict) -> dict:
    """입력 전체를 검사해 정리된 dict를 돌려준다(기본값도 채움). 틀린 곳은 한 번에 모두 알려 준다.

    왜 엄격한가: 입력을 LLM이 만든다. LLM은 없는 인자를 지어내거나 숫자를 "3"처럼 보낼 수 있다.
    알아서 고쳐 주면 잘못된 호출이 로그에 정상으로 남는다. 이유를 돌려주고 LLM이 고치게 한다.
    """
    if not isinstance(args, dict):
        raise ToolError("invalid_input", "입력은 JSON 객체여야 해요")
    props = schema.get("properties", {})
    errors = {name: "알 수 없는 입력이에요" for name in args if name not in props}
    clean = {}
    for name, rule in props.items():
        if name in args:
            clean[name] = _check_value(args[name], rule, name, errors)
        elif name in schema.get("required", []):
            errors[name] = "꼭 필요한 값이에요"
        elif "default" in rule:
            clean[name] = rule["default"]
    if errors:
        detail = ", ".join(f"{name}: {reason}" for name, reason in errors.items())
        raise ToolError("invalid_input", f"입력값이 잘못됐어요 ({detail})", errors)
    return clean


# ---------------------------------------------------------------- 레지스트리

class Registry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, name: str, description: str, input_schema: dict, timeout: float = DEFAULT_TIMEOUT):
        """tool 함수 위에 붙이는 데코레이터. 함수는 (conn, args)를 받아 dict를 돌려준다."""
        if name in self._tools:
            raise ValueError(f"이미 등록된 tool: {name}")
        _check_schema(input_schema, name)

        def wrap(func):
            self._tools[name] = Tool(name, description, input_schema, func, timeout)
            return func
        return wrap

    def list_tools(self) -> list[dict]:
        """MCP의 tools/list와 같은 모양. Agent가 LLM에게 "쓸 수 있는 tool"을 알려 줄 때 쓴다."""
        return [{"name": t.name, "description": t.description, "inputSchema": t.input_schema}
                for t in self._tools.values()]

    def call(self, name: str, args: dict | None = None, *, run_id: str | None = None, connect=db.connect) -> dict:
        """tool을 실행한다. 어떤 경우에도 예외 대신 {"ok": ...} 응답을 돌려준다.

        run_id: Agent 실행 id. tool_logs가 agent_runs를 외래 키로 가리키므로, agent_runs 행을 먼저 만들어야 한다.
        connect: DB 연결을 여는 함수. 테스트에서 임시 DB로 바꿔 끼우려고 인자로 받는다.
        """
        args = {} if args is None else args
        detail = None  # 로그에만 남기는 자세한 원인
        start = time.perf_counter()
        try:
            tool = self._tools.get(name)
            if tool is None:
                raise ToolError("unknown_tool", f"'{name}' tool은 없어요")
            clean = validate(args, tool.input_schema)
            response = {"ok": True, "data": _run_with_timeout(tool, clean, connect)}
        except ToolError as e:
            response = {"ok": False, "error": {"code": e.code, "message": e.message}}
            if e.fields:
                response["error"]["fields"] = e.fields
        except llm.AIError as e:
            # AI를 쓰는 tool(요약·유사도 등)이 키 없음, 시간 초과 같은 이유로 실패한 경우. 이유가 이미 쉬운 말로 되어 있다.
            response = {"ok": False, "error": {"code": e.code, "message": e.message}}
        except Exception as e:
            # 예상 못 한 버그. SQL이나 파일 경로가 사용자에게 보이지 않게, 자세한 내용은 로그에만 남긴다.
            detail = f"{type(e).__name__}: {e}"
            log.exception("tool %s 실행 중 오류", name)
            response = {"ok": False, "error": {"code": "internal_error", "message": "tool을 실행하다 문제가 생겼어요"}}
        duration_ms = round((time.perf_counter() - start) * 1000)
        _write_log(connect, run_id, name, args, response, detail, duration_ms)
        return response


def _run_with_timeout(tool: Tool, args: dict, connect) -> dict:
    """tool을 다른 스레드에서 실행하고 timeout초까지만 기다린다.

    왜 스레드인가: 같은 스레드에서 실행하면 tool이 멈췄을 때 기다리는 쪽도 함께 멈춰 시간을 잴 수 없다.
    SQLite 연결은 만든 스레드에서만 쓸 수 있어서, 그 스레드 안에서 새로 연다.

    한계: 파이썬은 스레드를 강제로 끝낼 수 없다. 시간이 지나면 기다리기를 그만둘 뿐, 작업은 뒤에서 마저 돈다.
    지금 tool은 읽기만 해서 늦게 끝나도 데이터가 바뀌지 않는다. 쓰기 tool을 넣는다면 다시 생각해야 한다.
    """
    box: queue.Queue = queue.Queue(maxsize=1)

    def work():
        try:
            with closing(connect()) as conn:
                result = tool.run(conn, args)
            box.put((result, None))
        except Exception as e:
            box.put((None, e))

    # daemon=True: 멈춘 tool이 남아 있어도 서버를 끌 수 있다.
    threading.Thread(target=work, name=f"tool-{tool.name}", daemon=True).start()
    try:
        result, error = box.get(timeout=tool.timeout)
    except queue.Empty:
        raise ToolError("timeout", f"{tool.timeout:g}초 안에 끝나지 않았어요") from None
    if error:
        raise error
    return result


def _write_log(connect, run_id, name, args, response, detail, duration_ms) -> None:
    error = None
    if not response["ok"]:
        error = f"{response['error']['code']}: {detail or response['error']['message']}"
    try:
        with closing(connect()) as conn, conn:
            conn.execute(
                "INSERT INTO tool_logs (run_id, tool, input, output, status, error, duration_ms) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_id, str(name), json.dumps(args, ensure_ascii=False, default=str),
                 json.dumps(response, ensure_ascii=False, default=str),
                 "ok" if response["ok"] else "failed", error, duration_ms),
            )
    except sqlite3.Error:
        # 로그 저장에 실패했다고 이미 나온 답까지 버리지 않는다. 대신 서버 로그에 크게 남긴다.
        log.exception("tool_logs 저장 실패: %s", name)


tools = Registry()  # 앱 전체가 함께 쓰는 하나. 테스트는 Registry()를 새로 만들어 쓴다.
