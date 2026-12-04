"""Provider-neutral translation contract and errors."""

from dataclasses import dataclass
from typing import Protocol


class TranslationProviderError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ProviderTranslation:
    translated_text: str
    source_language: str


class TranslationProvider(Protocol):
    def validate_target_language(self, language: str) -> None: ...

    def billable_characters(self, text: str) -> int: ...

    async def translate(
        self, text: str, source_language: str, target_language: str,
    ) -> ProviderTranslation: ...
