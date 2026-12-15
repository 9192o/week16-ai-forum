create table if not exists posts (
    id INTEGER primary key,
    title TEXT not null,
    content TEXT not null,
    author TEXT not null,
    password_hash TEXT not null,
    created_at TEXT not null default CURRENT_TIMESTAMP
);

create table if not exists comments (
    id INTEGER primary key,
    post_id INTEGER not null,
    author TEXT not null,
    content TEXT not null,
    password_hash TEXT not null,
    created_at TEXT not null default CURRENT_TIMESTAMP,
    foreign KEY (post_id) references posts (id) on delete cascade
);

create table if not exists post_tags (
    post_id INTEGER not null,
    tag TEXT not null,
    primary key (post_id, tag),
    foreign KEY (post_id) references posts (id) on delete cascade
);

create table if not exists rag_index_state (
    id INTEGER primary key check (id = 1),
    config_key TEXT not null,
    is_ready INTEGER not null default 0 check (is_ready in (0, 1))
);

create table if not exists rag_chunks (
    id INTEGER primary key,
    post_id INTEGER not null,
    comment_id INTEGER,
    start_offset INTEGER not null check (start_offset >= 0),
    end_offset INTEGER not null check (end_offset > start_offset),
    input_hash TEXT not null,
    embedding BLOB not null
);

create unique index if not exists uq_rag_chunks_source_span on rag_chunks (
    post_id,
    coalesce(comment_id, 0),
    start_offset,
    end_offset
);