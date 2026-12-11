from fastapi import FastAPI

from .db import connect_db


app = FastAPI(title="AI Forum API")


@app.get("/api/health")
def health() -> dict[str, str]:
    with connect_db() as connection:
        connection.execute("SELECT sqlite_version()").fetchone()
    return {"status": "ok"}
