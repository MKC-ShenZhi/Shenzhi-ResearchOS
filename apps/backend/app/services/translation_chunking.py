"""Boundary-aware splitting for provider request character limits."""

from __future__ import annotations

import re
from collections.abc import Callable


_PREFERRED_BOUNDARIES = (
    re.compile(r'\n[ \t]*\n+'),
    re.compile(r'(?<=[.!?。！？；;])[ \t]+'),
    re.compile(r'\s+'),
)
_PROTECTED_TOKEN = re.compile(r'ZXQ[0-9A-F]{6}[0-9A-F]{4}QXZ')


def split_translation_text(
    text: str,
    max_chars: int = 6000,
    *,
    character_count: Callable[[str], int] = len,
) -> list[tuple[str, str]]:
    """Split into bounded chunks and the exact source separator after each chunk.

    Separators are returned separately so the caller can keep paragraph and
    sentence spacing without sending boundary whitespace as translatable text.
    The final tuple always has an empty separator.
    """
    if max_chars < 1:
        raise ValueError('max_chars must be positive')
    remaining = text.strip()
    if not remaining:
        return []

    chunks: list[tuple[str, str]] = []
    while character_count(remaining) > max_chars:
        window_end = 0
        window_chars = 0
        for index, character in enumerate(remaining):
            next_chars = character_count(character)
            if window_chars + next_chars > max_chars:
                break
            window_chars += next_chars
            window_end = index + 1
        if window_end == 0:
            raise ValueError('a character exceeds the configured chunk size')
        window = remaining[:window_end]
        minimum_preferred = max_chars // 2
        split_at: int | None = None
        next_at: int | None = None
        for boundary_pattern in _PREFERRED_BOUNDARIES:
            matches = [
                match for match in boundary_pattern.finditer(window)
                if character_count(window[:match.start()]) >= minimum_preferred
            ]
            if matches:
                boundary = matches[-1]
                split_at, next_at = boundary.start(), boundary.end()
                while next_at < len(remaining) and remaining[next_at] in ' \t':
                    next_at += 1
                break
        if split_at is None or next_at is None:
            split_at = next_at = window_end

        # A hard split can land inside one of the request-scoped formula or
        # citation placeholders. Move the boundary before that token so the
        # provider always receives and returns each placeholder atomically.
        crossing_token = next(
            (
                match
                for match in _PROTECTED_TOKEN.finditer(remaining)
                if match.start() < next_at < match.end()
            ),
            None,
        )
        if crossing_token:
            if crossing_token.start() > 0:
                next_at = crossing_token.start()
                split_at = next_at
                while split_at > 0 and remaining[split_at - 1].isspace():
                    split_at -= 1
            elif character_count(crossing_token.group()) <= max_chars:
                split_at = next_at = crossing_token.end()
            else:
                raise ValueError('protected translation token exceeds configured chunk size')

        chunk = remaining[:split_at].strip()
        if not chunk:
            split_at = next_at = window_end
            chunk = remaining[:split_at].strip()
        separator = remaining[split_at:next_at]
        if not chunk:
            raise ValueError('unable to split translation text at configured boundary')
        chunks.append((chunk, separator))
        remaining = remaining[next_at:]

    if remaining:
        chunks.append((remaining, ''))
    return chunks
