import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from .model_clients import count_embedding_tokens

MAX_CHUNK_TOKENS = 512

_CODE_MARKER = re.compile(
    r"^[ \t]{0,3}(`{3,}|~{3,})[^\n]*|^Python 코드[ \t]*\r?$", re.MULTILINE
)
_CODE_DEFINITION = re.compile(
    r"^[ \t]*(?:async[ \t]+def|def|class)[ \t]+", re.MULTILINE
)
_BLANK_LINE = re.compile(r"\n(?:[ \t\r]*\n)+")
_SENTENCE_END = re.compile(r"(?<=[.!?。！？])\s+")
_LINE_END = re.compile(r"\n")


@dataclass(frozen=True, slots=True)
class Chunk:
    post_id: int
    comment_id: int | None
    start: int
    end: int
    embedding_text: str


def chunk_post(
    post_id: int,
    title: str,
    tags: Sequence[str],
    body: str,
    *,
    count_tokens: Callable[[str], int] = count_embedding_tokens,
) -> list[Chunk]:
    context = title
    if tags:
        context += "\n" + ", ".join(tags)
    return _chunk_document(post_id, None, context, body, count_tokens)


def chunk_comment(
    post_id: int,
    comment_id: int,
    post_title: str,
    body: str,
    *,
    count_tokens: Callable[[str], int] = count_embedding_tokens,
) -> list[Chunk]:
    return _chunk_document(post_id, comment_id, post_title, body, count_tokens)


def _code_spans(body: str) -> Iterator[tuple[int, int]]:
    opening = None
    for marker in _CODE_MARKER.finditer(body):
        fence = marker.group(1)
        if opening is not None:
            opening_fence = opening.group(1)
            if (
                fence
                and fence[0] == opening_fence[0]
                and len(fence) >= len(opening_fence)
                and not marker.group().strip().strip(fence[0])
            ):
                yield opening.start(), marker.end()
                opening = None
        elif fence:
            opening = marker
        else:
            yield marker.start(), len(body)
            return
    if opening is not None:
        yield opening.start(), len(body)


def _fitting_prefix_end(start: int, end: int, fits: Callable[[int], bool]) -> int:
    best = start
    low, high = start + 1, end
    while low <= high:
        middle = (low + high) // 2
        if fits(middle):
            best = middle
            low = middle + 1
        else:
            high = middle - 1
    return best


def _chunk_document(
    post_id: int,
    comment_id: int | None,
    context: str,
    body: str,
    count_tokens: Callable[[str], int],
) -> list[Chunk]:
    if not body.strip():
        return []

    def chunk(start: int, end: int) -> Chunk:
        return Chunk(post_id, comment_id, start, end, f"{context}\n\n{body[start:end]}")

    whole = chunk(0, len(body))
    if count_tokens(whole.embedding_text) <= MAX_CHUNK_TOKENS:
        return [whole]

    # Reserve room for the body when an unusually long title or tag list dominates the budget.
    if count_tokens(context + "\n\n") > MAX_CHUNK_TOKENS // 2:
        end = _fitting_prefix_end(
            0,
            len(context),
            lambda stop: count_tokens(context[:stop] + "\n\n") <= MAX_CHUNK_TOKENS // 2,
        )
        context = context[:end].rstrip()

    def split(start: int, end: int, *, code: bool) -> None:
        candidate = chunk(start, end)
        if count_tokens(candidate.embedding_text) <= MAX_CHUNK_TOKENS:
            chunks.append(candidate)
            return

        patterns = (
            (_CODE_DEFINITION, _BLANK_LINE, _LINE_END)
            if code
            else (_BLANK_LINE, _SENTENCE_END, _LINE_END)
        )
        middle = (start + end) // 2
        for pattern in patterns:
            boundaries = (
                match.start() if pattern is _CODE_DEFINITION else match.end()
                for match in pattern.finditer(body, start, end)
            )
            boundary = min(
                (offset for offset in boundaries if start < offset < end),
                key=lambda offset: abs(offset - middle),
                default=None,
            )
            if boundary is not None:
                split(start, boundary, code=code)
                split(boundary, end, code=code)
                return

        while start < end:
            stop = _fitting_prefix_end(
                start,
                end,
                lambda offset: (
                    count_tokens(chunk(start, offset).embedding_text)
                    <= MAX_CHUNK_TOKENS
                ),
            )
            if stop == start:
                raise ValueError(
                    "A source character does not fit in the chunk token budget."
                )
            chunks.append(chunk(start, stop))
            start = stop

    chunks: list[Chunk] = []
    start = 0
    for code_start, code_end in _code_spans(body):
        if start < code_start:
            split(start, code_start, code=False)
        split(code_start, code_end, code=True)
        start = code_end
    if start < len(body):
        split(start, len(body), code=False)
    return chunks
