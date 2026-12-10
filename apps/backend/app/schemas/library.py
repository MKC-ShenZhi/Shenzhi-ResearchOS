"""Unified personal library query and response contracts."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.collections import FolderColorKey, FolderIconKey, ReadingStatus, SourceType


class LibraryQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    source_type: SourceType | None = None
    folder_id: int | None = Field(default=None, ge=1)
    reading_status: ReadingStatus | None = None
    query: str = Field(default='', max_length=200)
    sort_by: Literal['added_at', 'year', 'title'] = 'added_at'
    order: Literal['asc', 'desc'] = 'desc'


class LibraryFolder(BaseModel):
    id: int
    name: str
    system_key: ReadingStatus | None
    icon_key: FolderIconKey | None = None
    color_key: FolderColorKey | None = None


class LibraryItem(BaseModel):
    source_type: SourceType
    source_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    added_at: datetime
    reading_status: ReadingStatus
    folders: list[LibraryFolder]
    thumbnail_url: str | None = None
    is_available: bool = True


class LibraryListResponse(BaseModel):
    items: list[LibraryItem]
    total: int
    page: int
    page_size: int
