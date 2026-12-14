import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

import click
from flask import current_app

from . import db


SOURCE_FOOTER = re.compile(r"(?:\A|(?:\r?\n){1,2})원문: (https?://[^\s]+)\s*\Z")


def split_source(body):
    match = SOURCE_FOOTER.search(body)
    if match:
        url = match[1]
        try:
            parsed = urlsplit(url)
            if parsed.hostname and parsed.username is None and parsed.password is None:
                return body[:match.start()], url
        except ValueError:
            pass
    return body, None


def export_rag():
    """Export the visible posts and comments for RAG."""
    output = Path(current_app.config["DATABASE"]).with_name("rag_documents.json")
    try:
        documents = db.read_search_documents()
        for document in documents:
            body, source_url = split_source(document["body"])
            document.update(body=body, source_url=source_url, detail_url=f"/posts/{document['post_id']}")
        content = json.dumps(documents, ensure_ascii=False, indent=2) + "\n"
        with click.open_file(str(output), "w", encoding="utf-8", atomic=True) as file:
            file.write(content)
    except (OSError, ValueError, sqlite3.Error) as error:
        raise click.ClickException(f"검색 문서를 내보내지 못했어요. {error}") from error
    click.echo(f"검색 문서 {len(documents)}건을 저장했어요. {output}")
