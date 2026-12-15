-- seed/seed.py 가 실행할 때마다 이 파일을 먼저 적용, 여러 번 실행해도 안전하게 IF NOT EXISTS 적용.

-- pgvector 확장: Day 2에 chunks 테이블의 embedding 칸(vector 타입)에서 쓴다
CREATE EXTENSION IF NOT EXISTS vector;

-- 게시글
CREATE TABLE IF NOT EXISTS posts (
    id          SERIAL PRIMARY KEY,
    title       TEXT        NOT NULL,
    body        TEXT        NOT NULL,
    author      TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- 데이터 출처: 'velog'(내 블로그 실제 글) / 'ai-seed'(AI가 만든 보충 글) / 'user'(화면에서 새로 쓴 글)
    source      TEXT        NOT NULL DEFAULT 'user'
);

-- 댓글: 글 하나에 여러 개 (1:N). 글이 지워지면 댓글도 같이 지운다
CREATE TABLE IF NOT EXISTS comments (
    id          SERIAL PRIMARY KEY,
    post_id     INTEGER     NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    author      TEXT        NOT NULL,
    body        TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    source      TEXT        NOT NULL DEFAULT 'user'
);
CREATE INDEX IF NOT EXISTS idx_comments_post_id ON comments(post_id);

-- 태그: 이름은 하나만 존재
CREATE TABLE IF NOT EXISTS tags (
    id    SERIAL PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE
);

-- 글과 태그의 다대다(N:M) 연결표
CREATE TABLE IF NOT EXISTS post_tags (
    post_id  INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    tag_id   INTEGER NOT NULL REFERENCES tags(id)  ON DELETE CASCADE,
    PRIMARY KEY (post_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_post_tags_tag_id ON post_tags(tag_id);

DROP TABLE IF EXISTS chunks;
CREATE TABLE chunks (
    id          SERIAL PRIMARY KEY,
    post_id     INTEGER         NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ     NOT NULL DEFAULT now(),
    kind        TEXT            NOT NULL,
    ord         INTEGER         NOT NULL,
    content     TEXT            NOT NULL,
    embedding   vector(384)     NOT NULL
);
CREATE INDEX idx_chunks_post_id ON chunks(post_id);
