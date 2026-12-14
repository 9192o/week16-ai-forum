import re


TARGET_SIZE = 1_000
MAX_SIZE = 1_500
OVERLAP_SIZE = 150

HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
TABLE_CELL = re.compile(r":?-{3,}:?")


def markdown_blocks(body):
    lines = body.splitlines()
    index = 0
    paragraph = []
    while index < len(lines):
        line = lines[index]
        fence = FENCE.match(line)
        heading = HEADING.match(line)
        table = "|" in line and index + 1 < len(lines) and is_table_separator(lines[index + 1])
        if paragraph and (not line.strip() or fence or heading or table):
            yield "text", "\n".join(paragraph)
            paragraph = []
        if fence:
            start = index
            marker = fence[1]
            closing = re.compile(rf"^ {{0,3}}{marker[0]}{{{len(marker)},}}[ \t]*$")
            index += 1
            while index < len(lines) and not closing.fullmatch(lines[index]):
                index += 1
            if index < len(lines):
                index += 1
            yield "code", "\n".join(lines[start:index])
            continue
        if heading:
            yield "heading", line
        elif table:
            start = index
            index += 2
            while index < len(lines) and "|" in lines[index] and not HEADING.match(lines[index]):
                index += 1
            yield "table", "\n".join(lines[start:index])
            continue
        elif line.strip():
            paragraph.append(line)
        index += 1
    if paragraph:
        yield "text", "\n".join(paragraph)


def is_table_separator(line):
    return all(TABLE_CELL.fullmatch(cell.strip()) for cell in line.strip().strip("|").split("|"))


def split_text(text, limit):
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit) + 1
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit) + 1
        if not cut or cut < limit // 2:
            cut = limit
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def split_rows(lines, prefix, suffix=""):
    limit = MAX_SIZE - len(prefix) - len(suffix)
    rows = []
    size = 0
    for line in lines:
        for piece in split_text(line, limit) if line else ("",):
            if rows and size + 1 + len(piece) > limit:
                yield prefix + "\n".join(rows) + suffix
                rows, size = [], 0
            size += len(piece) + bool(rows)
            rows.append(piece)
    if rows:
        yield prefix + "\n".join(rows) + suffix


def split_block(kind, text):
    if len(text) <= MAX_SIZE:
        yield text
        return
    lines = text.split("\n")
    if kind == "code":
        marker = FENCE.match(lines[0])[1]
        closing = re.fullmatch(rf" {{0,3}}{marker[0]}{{{len(marker)},}}[ \t]*", lines[-1])
        prefix, suffix = lines[0] + "\n", "\n" + (lines[-1] if closing else marker)
        if len(prefix) + len(suffix) < MAX_SIZE:
            yield from split_rows(lines[1:-1] if closing else lines[1:], prefix, suffix)
            return
    if kind == "table":
        prefix = "\n".join(lines[:2]) + "\n"
        if len(prefix) < MAX_SIZE and lines[2:]:
            yield from split_rows(lines[2:], prefix)
            return
    yield from split_text(text, TARGET_SIZE)


def pack_section(blocks):
    parts = []
    size = 0
    for kind, block in blocks:
        for piece in split_block(kind, block):
            if parts and size + 2 + len(piece) > TARGET_SIZE:
                yield "\n\n".join(text for _, text in parts)
                previous_kind, previous_text = parts[-1]
                room = min(OVERLAP_SIZE, MAX_SIZE - len(piece) - 2)
                overlap = previous_text[-room:].lstrip() if previous_kind == "text" and room > 0 else ""
                parts = [("text", overlap)] if overlap else []
                size = len(overlap)
            size += len(piece) + 2 * bool(parts)
            parts.append((kind, piece))
    if parts:
        yield "\n\n".join(text for _, text in parts)


def body_sections(body):
    heading = None
    blocks = []
    for kind, text in markdown_blocks(body):
        if kind == "heading":
            if blocks:
                yield heading, blocks
            heading = HEADING.match(text)[1]
            blocks = []
        else:
            blocks.append((kind, text))
    if blocks:
        yield heading, blocks


def chunk_documents(documents):
    """Build deterministic, source-linked chunks from the Day 2 export."""
    for document in documents:
        post_id = document["post_id"]
        fields = {key: document[key] for key in ("post_id", "title", "tags", "detail_url", "source_url")}
        sections = [("body", heading, blocks) for heading, blocks in body_sections(document["body"])]
        if not sections and document["body"].strip():
            sections.append(("body", None, [("text", document["body"])]))
        sections.extend(("comment", None, [("text", comment)]) for comment in document["comments"] if comment.strip())
        for number, (kind, heading, content) in enumerate(
            ((kind, heading, text) for kind, heading, blocks in sections for text in pack_section(blocks)), 1,
        ):
            yield dict(fields, chunk_id=f"{post_id}:{number}", section=heading, kind=kind, text=content)


def embedding_text(chunk, include_tags=True):
    parts = [chunk["title"], chunk["section"], chunk["text"]]
    if include_tags and chunk["tags"]:
        parts.append("태그: " + ", ".join(chunk["tags"]))
    return "\n\n".join(part for part in parts if part)
