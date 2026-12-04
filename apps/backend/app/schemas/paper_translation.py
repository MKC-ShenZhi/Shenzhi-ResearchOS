"""Paper translation request and response schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PaperTranslationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    source_text: str = Field(min_length=1, max_length=30000)
    source_language: Literal['auto'] = 'auto'
    target_language: str = Field(min_length=1, max_length=80)
    source: Literal['selection', 'abstract']

    @field_validator('source_text', 'target_language')
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('value cannot be blank')
        return value


class PaperTranslationResponse(BaseModel):
    translated_text: str
    source_language: str
    target_language: str
    provider: Literal['baidu', 'youdao', 'microsoft']
