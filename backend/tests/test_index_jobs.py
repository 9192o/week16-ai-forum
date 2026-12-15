from fastapi.testclient import TestClient

from app import db
from app.main import app


def test_forum_writes_enqueue_index_jobs_in_the_same_transaction(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "forum.sqlite3")
    db.init_db()
    client = TestClient(app, raise_server_exceptions=False)
    headers = {"Resource-Password": "test-password"}

    def read_job():
        with db.connect_db() as conn:
            (job,) = conn.execute(
                "SELECT post_id, version, retry_count, "
                "next_attempt_at <= CURRENT_TIMESTAMP FROM rag_index_jobs"
            ).fetchall()
            return job

    response = client.post(
        "/api/posts",
        json={"title": "Original", "content": "Body", "tags": [],
              "author": "Author", "password": "test-password"},
    )
    assert response.status_code == 201
    post_id = response.json()["id"]
    post_url = f"/api/posts/{post_id}"
    comments_url = f"{post_url}/comments"
    assert read_job()[0] == post_id
    versions = {read_job()[1]}

    with db.connect_db() as conn:
        conn.execute(
            "UPDATE rag_index_jobs SET retry_count = 3, next_attempt_at = '9999-01-01'"
        )
    assert client.patch(post_url, headers=headers, json={"tags": ["python"]}).status_code == 200
    assert read_job()[2:] == (0, 1)
    versions.add(read_job()[1])

    response = client.post(
        comments_url,
        json={"author": "Author", "content": "Reply", "password": "test-password"},
    )
    assert response.status_code == 201
    comment_url = f"{comments_url}/{response.json()['id']}"
    versions.add(read_job()[1])
    assert client.patch(comment_url, headers=headers, json={"content": "Edited"}).status_code == 200
    versions.add(read_job()[1])
    assert client.delete(comment_url, headers=headers).status_code == 204
    versions.add(read_job()[1])

    job = read_job()
    assert client.patch(post_url, json={"title": "Rejected"}).status_code == 403
    assert read_job() == job

    with db.connect_db() as conn:
        conn.execute(
            "CREATE TRIGGER reject_queue_update BEFORE UPDATE ON rag_index_jobs "
            "BEGIN SELECT RAISE(ABORT, 'queue write failed'); END"
        )
    assert client.patch(post_url, headers=headers, json={"title": "Rejected"}).status_code == 500
    assert client.get(post_url).json()["title"] == "Original"
    assert read_job() == job
    with db.connect_db() as conn:
        conn.execute("DROP TRIGGER reject_queue_update")

    assert client.delete(post_url, headers=headers).status_code == 204
    assert client.get(post_url).status_code == 404
    assert read_job()[0] == post_id
    versions.add(read_job()[1])
    assert len(versions) == 6
