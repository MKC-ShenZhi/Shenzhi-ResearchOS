"""Request limits for temporary paper-guide speech synthesis."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PaperAudioSpeechRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=12_000)
    voice: str | None = Field(default=None, min_length=1, max_length=80)
    format: Literal['mp3'] = 'mp3'

    @field_validator('text')
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('text cannot be blank')
        return value
