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