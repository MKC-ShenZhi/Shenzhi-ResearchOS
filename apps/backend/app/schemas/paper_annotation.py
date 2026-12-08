"""Validated API contracts for PDF annotations and paper notes."""
from datetime import datetime
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


AnnotationKind = Literal['highlight', 'note']
AnnotationColor = Literal['yellow', 'green', 'blue', 'pink', 'purple']


class AnnotationRect(BaseModel):
    model_config = ConfigDict(extra='forbid')
    x: float = Field(ge=0, lt=1)
    y: float = Field(ge=0, lt=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode='after')
    def within_page(self):
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError('rectangle must fit inside the page')
        return self


class AnnotationAnchor(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: Literal[1]
    prefix: str = Field(max_length=200)
    suffix: str = Field(max_length=200)
    pageWidth: float = Field(gt=0, le=10_000)
    pageHeight: float = Field(gt=0, le=10_000)
    rotation: Literal[0, 90, 180, 270]
    rects: list[AnnotationRect] = Field(min_length=1, max_length=100)

    @field_validator('pageWidth', 'pageHeight')
    @classmethod
    def finite_size(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError('page dimensions must be finite')
        return value


class AnnotationCreateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    page_number: int = Field(ge=1)
    kind: AnnotationKind
    selected_text: str = Field(min_length=1, max_length=20_000)
    note_content: str | None = Field(default=None, max_length=20_000)
    color: AnnotationColor = 'yellow'
    document_fingerprint: str | None = Field(default=None, max_length=128)
    anchor: AnnotationAnchor

    @field_validator('selected_text')
    @classmethod
    def trim_selected_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('selected_text cannot be blank')
        return value


class AnnotationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(ge=1)
    note_content: str | None = Field(default=None, max_length=20_000)
    color: AnnotationColor | None = None

    @model_validator(mode='after')
    def has_update(self):
        if 'note_content' not in self.model_fields_set and 'color' not in self.model_fields_set:
            raise ValueError('at least one mutable field is required')
        return self

    @field_validator('color', mode='before')
    @classmethod
    def reject_null_color(cls, value):
        if value is None:
            raise ValueError('color cannot be null')
        return value


class AnnotationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    paper_id: str
    page_number: int
    kind: AnnotationKind
    selected_text: str
    note_content: str | None
    color: AnnotationColor
    anchor: AnnotationAnchor
    document_fingerprint: str | None
    version: int
    created_at: datetime
    updated_at: datetime


class AnnotationListResponse(BaseModel):
    items: list[AnnotationItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class AnnotationOverlayResponse(BaseModel):
    items: list[AnnotationItem]
    page_number: int = Field(ge=1)
