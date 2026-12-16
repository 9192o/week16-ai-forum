from urllib.parse import urljoin

from fastapi.testclient import TestClient

from app.main import app
from app.mcp_server import TOOLS


def test_swagger_loads_christmas_stylesheet_behind_a_prefix():
    client = TestClient(app, root_path="/forum")
    docs = client.get("/forum/docs")
    theme_url = "docs/christmas.css"

    assert docs.status_code == 200
    assert f'href="{theme_url}"' in docs.text
    assert "url: '/forum/openapi.json'" in docs.text

    theme = client.get(urljoin(str(docs.url), theme_url))
    assert theme.status_code == 200
    assert theme.headers["content-type"].startswith("text/css")
    assert "--spruce" in theme.text
    assert client.get("/forum/docs/oauth2-redirect").status_code == 200

    schema_paths = client.get("/forum/openapi.json").json()["paths"]
    assert "/api/rag/ask" in schema_paths
    assert all(not path.startswith("/docs") for path in schema_paths)


def test_swagger_documents_the_stdio_tool_catalog():
    schema = TestClient(app).get("/openapi.json").json()
    description = schema["info"]["description"]
    assert "`stdio`" in description and "python -m app.mcp_server" in description
    assert all(f"| `{name}` |" in description for name in TOOLS)
    assert all(not path.startswith("/api/mcp") for path in schema["paths"])
