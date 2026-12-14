-- 정글 포트폴리오 게시판 스키마 (SQLite)
-- 모두 IF NOT EXISTS: 서버를 켤 때마다 실행해도 기존 데이터가 지워지지 않는다.
-- 날짜는 ISO 문자열('2026-12-14T16:40:00')로 저장한다. 문자열 비교만으로 정렬·기간 검색이 된다.

-- 게시글 1개 = 포트폴리오 1개
CREATE TABLE IF NOT EXISTS posts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT    NOT NULL,
    body          TEXT    NOT NULL,
    author        TEXT    NOT NULL,              -- 회원가입이 없어서 임의 문자열
    link_url      TEXT,                          -- GitHub 또는 배포 URL ("포폴 바로가기")
    thumbnail_url TEXT,
    ai_summary    TEXT,                          -- 저장할 때 한 번 만들어 두고 목록·배너·상세가 같이 쓴다
    likes         INTEGER NOT NULL DEFAULT 0 CHECK (likes >= 0),
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    author     TEXT    NOT NULL,
    body       TEXT    NOT NULL,
    created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 태그는 입력한 표기 그대로 저장한다(#React를 REACT로 바꾸지 않음).
-- 대신 COLLATE NOCASE로 "React"와 "react"를 같은 태그로 본다 → 태그 필터·검색이 대소문자를 무시한다.
-- 그래서 처음 입력된 표기가 그 태그의 대표 표기가 된다.
CREATE TABLE IF NOT EXISTS tags (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS post_tags (
    post_id  INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tags(id)  ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,         -- 사용자가 입력한 태그 순서를 지키려고
    PRIMARY KEY (post_id, tag_id)
);

-- RAG 검색 단위. 게시글(제목+태그+본문)과 댓글을 따로 chunk로 만들고 post_id로 묶는다.
-- 별도 벡터 DB 없이 임베딩을 JSON 숫자 배열로 여기에 넣고, 코사인 유사도는 파이썬에서 직접 계산한다
-- (과제의 "단순 벡터 검색". 글이 수십 개라 전부 비교해도 충분히 빠르다).
CREATE TABLE IF NOT EXISTS chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id     INTEGER NOT NULL REFERENCES posts(id)    ON DELETE CASCADE,
    kind        TEXT    NOT NULL CHECK (kind IN ('post', 'comment')),
    comment_id  INTEGER          REFERENCES comments(id) ON DELETE CASCADE,  -- kind='comment'일 때만
    chunk_index INTEGER NOT NULL DEFAULT 0,      -- 긴 본문을 나눴을 때 몇 번째 조각인지
    text        TEXT    NOT NULL,
    embedding   TEXT                             -- JSON 배열. 임베딩 전에는 NULL
);

-- Agent 실행 1번 = 1행. 과제 9장 "Agent 실행 과정 로그 저장".
-- id는 uuid 문자열: tool_logs.run_id와 이어서 "이 답변을 만들 때 어떤 tool이 불렸나"를 추적한다.
CREATE TABLE IF NOT EXISTS agent_runs (
    id           TEXT PRIMARY KEY,
    request      TEXT NOT NULL,
    page_context TEXT,                           -- JSON: {"type": "detail", "post_id": 12}
    request_type TEXT,                           -- board_qa / duplicate_check / writing_help / comment_summary ...
    steps        TEXT,                           -- JSON 배열: 단계마다 무엇을 판단하고 어떤 tool을 불렀는지
    used_tools   TEXT,                           -- JSON 배열: [{name, status, reason}]
    final_answer TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- MCP tool 호출 1번 = 1행. 과제 8장 "호출 로그"는 필수.
-- 성공·실패 모두 남긴다: 실패 이유(error)와 걸린 시간(duration_ms)이 있어야 디버깅과 발표 설명이 된다.
CREATE TABLE IF NOT EXISTS tool_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT REFERENCES agent_runs(id) ON DELETE SET NULL,  -- Agent 밖에서 부르면 NULL
    tool        TEXT    NOT NULL,
    input       TEXT,                            -- JSON
    output      TEXT,                            -- JSON
    status      TEXT    NOT NULL CHECK (status IN ('ok', 'failed')),
    error       TEXT,
    duration_ms INTEGER,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- 자주 찾는 열에 인덱스: 상세의 댓글, 태그 필터, 인기 순, 최신 순, 글별 chunk, run별 로그
CREATE INDEX IF NOT EXISTS idx_comments_post   ON comments(post_id);
CREATE INDEX IF NOT EXISTS idx_post_tags_tag   ON post_tags(tag_id);
CREATE INDEX IF NOT EXISTS idx_posts_likes     ON posts(likes DESC);
CREATE INDEX IF NOT EXISTS idx_posts_created   ON posts(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_chunks_post     ON chunks(post_id);
CREATE INDEX IF NOT EXISTS idx_tool_logs_run   ON tool_logs(run_id);
