"""Request-scoped protection for math, code, and scholarly citations."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass

from app.integrations.translation.provider import TranslationProviderError


_PROTECTED_SPANS = re.compile(
    r'\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|cases)\}[\s\S]*?\\end\{\1\}'
    r'|\$\$[\s\S]+?\$\$'
    r'|\\\[[\s\S]+?\\\]'
    r'|\\\([\s\S]+?\\\)'
    r'|\$(?!\s)(?:\\.|[^$\n])+?\$'
    r'|\\(?:cite|citep|citet|autocite|ref|eqref|label)\*?\{[^{}\n]*\}'
    r'|`{1,3}[^`\n]+`{1,3}'
    r'|\[(?:\d+(?:\s*[,\u2013-]\s*\d+)*)\]'
    r'|\[[^\]\n]{1,120}\b(?:19|20)\d{2}[a-z]?(?:\s*[,;][^\]\n]+)?\]'
)


@dataclass(frozen=True)
class ProtectedTranslationText:
    text: str
    replacements: tuple[tuple[str, str], ...]

    def restore(self, translated_text: str) -> str:
        for token, original in self.replacements:
            if translated_text.count(token) != 1:
                raise TranslationProviderError('PROTECTED_CONTENT_LOST')
            translated_text = translated_text.replace(token, original, 1)
        return translated_text


def protect_translation_text(text: str) -> ProtectedTranslationText:
    nonce = secrets.token_hex(3).upper()
    while f'ZXQ{nonce}' in text:
        nonce = secrets.token_hex(3).upper()
    replacements: list[tuple[str, str]] = []

    def replace(match: re.Match[str]) -> str:
        token = f'ZXQ{nonce}{len(replacements):04X}QXZ'
        replacements.append((token, match.group(0)))
        return token

    protected = _PROTECTED_SPANS.sub(replace, text)
    return ProtectedTranslationText(protected, tuple(replacements))
