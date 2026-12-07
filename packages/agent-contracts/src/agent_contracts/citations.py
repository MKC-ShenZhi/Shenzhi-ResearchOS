"""Citation tokens shared by streaming assembly and complete-message validation.

Markers in fenced/inline code, escaped text and math are literal Markdown.
The scanner buffers only an unfinished delimiter or citation across deltas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CITATION = re.compile(r'\[\[cite:([^\[\]\r\n]*)\]\]')


@dataclass(frozen=True)
class CitationPart:
    text: str
    reference_id: str | None = None
    incomplete: bool = False
    marker_type: str = 'cite'


class CitationScanner:
    def __init__(self, *, markers: tuple[str, ...] = ('cite',)) -> None:
        # Optional selection tokens share the same code/math/escape state. The
        # default remains citation-only for all existing message validators.
        self._markers = {name: (f'[[{name}:', re.compile(r'\[\[' + re.escape(name) + r':([^\[\]\r\n]*)\]\]'))
                         for name in markers}
        self._pending = ''
        self._line = ''
        self._fence = ''
        self._opening_fence = False
        self._inline = 0
        self._math = ''
        self._in_list = False

    def feed(self, text: str, *, final: bool = False) -> list[CitationPart]:
        data = self._pending + text
        self._pending = ''
        parts: list[CitationPart] = []
        literal: list[str] = []

        def write(value: str) -> None:
            literal.append(value)
            for character in value:
                if character == '\n':
                    if re.match(r' {0,3}(?:[-+*]|\d+[.)])\s', self._line):
                        self._in_list = True
                    elif self._line and not self._line[0].isspace():
                        self._in_list = False
                    if self._fence:
                        if self._opening_fence:
                            self._opening_fence = False
                        elif re.fullmatch(r' {0,3}' + re.escape(self._fence[0])
                                          + '{' + str(len(self._fence)) + r',}[ \t\r]*', self._line):
                            self._fence = ''
                    if self._math == '$':
                        self._math = ''
                    self._line = ''
                else:
                    self._line += character

        def flush() -> None:
            if literal:
                parts.append(CitationPart(''.join(literal)))
                literal.clear()

        index = 0
        while index < len(data):
            character = data[index]
            if self._fence:
                write(character)
                index += 1
                continue
            if not self._in_list and (self._line.startswith('    ') or self._line.startswith('\t')):
                write(character)
                index += 1
                continue
            if self._math:
                if not final and self._math.startswith(data[index:]) and len(data) - index < len(self._math):
                    break
                if data.startswith(self._math, index):
                    closing = self._math
                    self._math = ''
                    write(closing)
                    index += len(closing)
                else:
                    write(character)
                    index += 1
                continue
            at_line_start = self._line in ('', ' ', '  ', '   ')
            if character == '`' or (character == '~' and at_line_start and not self._inline):
                end = index + 1
                while end < len(data) and data[end] == character:
                    end += 1
                if end == len(data) and not final:
                    break
                length = end - index
                if self._inline:
                    if character == '`' and length == self._inline:
                        self._inline = 0
                elif at_line_start and length >= 3:
                    self._fence = character * length
                    self._opening_fence = True
                elif character == '`':
                    self._inline = length
                write(data[index:end])
                index = end
                continue
            if self._inline:
                write(character)
                index += 1
                continue
            if character == '\\':
                if index + 1 == len(data) and not final:
                    break
                pair = data[index:index + 2]
                if pair == '\\[' and index + 2 == len(data) and not final:
                    break
                if pair == '\\(' or (pair == '\\[' and data[index + 2:index + 3] != '['):
                    self._math = '\\)' if pair == '\\(' else '\\]'
                write(pair)
                index += len(pair)
                continue
            if character == '$':
                if index + 1 == len(data) and not final:
                    break
                opening = '$$' if data.startswith('$$', index) else '$'
                self._math = opening
                write(opening)
                index += len(opening)
                continue
            if character == '[':
                remaining = data[index:]
                if not final and any(opening.startswith(remaining) for opening, _pattern in self._markers.values()):
                    break
                marker_type = next((name for name, (opening, _pattern) in self._markers.items()
                                    if remaining.startswith(opening)), None)
                if marker_type is not None:
                    opening, pattern = self._markers[marker_type]
                    end = data.find(']]', index + len(opening))
                    if end < 0:
                        if not final:
                            break
                        flush()
                        parts.append(CitationPart(remaining, incomplete=True, marker_type=marker_type))
                        index = len(data)
                        continue
                    marker = data[index:end + 2]
                    match = pattern.fullmatch(marker)
                    if match:
                        flush()
                        parts.append(CitationPart(marker, reference_id=match[1], marker_type=marker_type))
                        self._line += marker
                        index = end + 2
                        continue
            write(character)
            index += 1
        self._pending = data[index:]
        flush()
        return parts


def citation_ids(content: str) -> list[str]:
    return [part.reference_id for part in CitationScanner().feed(content, final=True)
            if part.reference_id is not None]
