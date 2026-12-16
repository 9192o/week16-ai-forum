import argparse
import asyncio
import json
import logging
from pathlib import Path
from time import perf_counter

from jsonschema import Draft202012Validator
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool

from . import mcp_tools
from .app import create_app


LOGGER = logging.getLogger(__name__)
TEXT = {"type": "string"}
TOOLS = (
    Tool(name="get_post", description="Read a board post and its visible comments by ID.",
         inputSchema={"type": "object", "properties": {"post_id": {"type": "integer", "minimum": 1}},
                      "required": ["post_id"], "additionalProperties": False}),
    Tool(name="search_posts", description="Find board posts by keyword, tag, or Korean calendar date range.",
         inputSchema={"type": "object", "properties": {
             "keyword": TEXT, "tag": TEXT, "start_date": TEXT, "end_date": TEXT,
         }, "additionalProperties": False}),
    Tool(name="suggest_tags", description="Suggest up to five tags for a draft title or body.",
         inputSchema={"type": "object", "properties": {"title": TEXT, "body": TEXT},
                      "additionalProperties": False}),
)


def create_server(app):
    server = Server("ai-forum")
    validators = {tool.name: Draft202012Validator(tool.inputSchema) for tool in TOOLS}
    handlers = {
        "get_post": mcp_tools.get_post,
        "search_posts": mcp_tools.search_posts,
        "suggest_tags": mcp_tools.suggest_tags,
    }

    @server.list_tools()
    async def list_tools():
        return list(TOOLS)

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        start = perf_counter()
        error_code = None
        log_name = name if name in handlers else "unknown"
        try:
            if name not in handlers:
                raise mcp_tools.ToolFailure("not_found", "요청한 도구를 찾을 수 없어요.")
            if not validators[name].is_valid(arguments):
                raise mcp_tools.ToolFailure("invalid_input", "도구의 입력 항목과 자료형을 확인해 주세요.")
            with app.app_context():
                output = handlers[name](**arguments)
        except mcp_tools.ToolFailure as error:
            error_code = error.code
            output = {"error": {"code": error.code, "message": str(error)}}
        except Exception:
            error_code = "internal_error"
            output = {"error": {"code": error_code, "message": "도구 요청을 처리하지 못했어요."}}
        finally:
            LOGGER.info("tool=%s ok=%s elapsed_ms=%.1f error=%s", log_name, error_code is None,
                        (perf_counter() - start) * 1000, error_code or "-")
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(output, ensure_ascii=False))],
            structuredContent=output,
            isError=error_code is not None,
        )

    return server


async def run_stdio(database):
    config = {"DATABASE": database} if database is not None else None
    server = create_server(create_app(config))
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve the board's MCP tools over stdio.")
    parser.add_argument("--database", type=Path, help="SQLite database path. Defaults to the board database.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    LOGGER.setLevel(logging.INFO)
    asyncio.run(run_stdio(args.database))
