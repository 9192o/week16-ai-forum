"""글이 저장된 뒤 AI가 할 일: 임베딩(챗봇이 찾을 수 있게)과 요약(카드·배너·상세에 보여 주려고).

왜 저장할 때 한 번만 만드나: 볼 때마다 만들면 느리고 돈이 든다. 한 번 만들어 DB에 두면 목록·배너·상세가 같이 쓴다.
왜 뒤에서 하나: AI는 몇 초가 걸리고 실패할 수도 있다. 사용자가 저장 버튼을 누르고 그동안 기다릴 이유가 없다.
"""
import logging
import sqlite3
import threading
from contextlib import closing

import board
import db
import llm
from mcp_tools import tools
from rag import embedder

log = logging.getLogger(__name__)

# 다음 글을 시도해도 똑같이 실패할 오류. 33개를 하나씩 다 실패해 볼 필요가 없다.
STOP_CODES = {"no_api_key", "bad_api_key", "no_credit"}


_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(post_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(post_id, threading.Lock())


def ensure_summary(conn: sqlite3.Connection, post_id: int, *, again: bool = False) -> dict:
    """요약이 있으면 그대로, 없으면 만들어 저장한다. 돌려주는 모양은 tool 응답과 같다.

    again=True면 요약이 있어도 새로 만든다("AI 다시 요약" 버튼). 새 요약이 나온 뒤에만 바꿔 저장하므로,
    만들다 실패해도 예전 요약은 그대로 남는다.

    왜 글마다 자물쇠를 거나: 새 글을 저장하면 뒤에서 요약을 만들기 시작하고, 곧바로 열린 상세 화면도 요약을 요청한다.
    자물쇠가 없으면 같은 글에 AI를 두 번 부른다. 나중에 온 쪽은 기다렸다가 먼저 만든 요약을 그대로 받는다."""
    with _lock_for(post_id):
        saved = board.get_summary(conn, post_id)
        if saved and not again:
            return {"ok": True, "data": {"post_id": post_id, "summary": saved}}
        response = tools.call("summarize_post", {"post_id": post_id}, connect=db.connect)
        if response["ok"]:
            # tool은 만들기만 하고 저장은 여기서 한다. 시간이 초과된 tool이 뒤늦게 끝나도 DB를 건드리지 않게 하려는 것이다.
            board.save_summary(conn, post_id, response["data"]["summary"])
        return response


def _work(post_id: int, summarize: bool) -> None:
    try:
        with closing(db.connect()) as conn:   # SQLite 연결은 만든 스레드에서만 쓸 수 있어 새로 연다
            embedder.refresh_post(conn, post_id)
            if summarize:
                ensure_summary(conn, post_id)
    except Exception:
        log.exception("글 %s의 AI 작업 실패", post_id)  # 뒤에서 도는 일이라 여기서 남기지 않으면 아무도 모른다


def start(post_id: int, *, summarize: bool) -> None:
    """뒤에서 시작하고 바로 돌아온다. 실패해도 글은 이미 저장돼 있고, 상세의 "AI 다시 요약" 버튼이나 fill_all로 다시 만들 수 있다."""
    threading.Thread(target=_work, args=(post_id, summarize), name=f"post-ai-{post_id}", daemon=True).start()


def fill_all(conn: sqlite3.Connection) -> None:
    """아직 없는 임베딩과 요약만 채운다 (seed를 넣은 뒤, 또는 AI가 실패한 글을 다시 시도할 때)."""
    try:
        print(f"[AI] 새로 임베딩한 조각 {embedder.fill_missing(conn)}개")
    except llm.AIError as e:
        print(f"[AI] 임베딩 건너뜀: {e.message}")
    ids = [r["id"] for r in conn.execute("SELECT id FROM posts WHERE ai_summary IS NULL ORDER BY id")]
    done = 0
    for post_id in ids:
        response = ensure_summary(conn, post_id)
        if response["ok"]:
            done += 1
            continue
        print(f"[AI] {post_id}번 글 요약 실패: {response['error']['message']}")
        if response["error"]["code"] in STOP_CODES:
            break
    print(f"[AI] 새로 요약한 글 {done}개 / 요약이 없던 글 {len(ids)}개")
