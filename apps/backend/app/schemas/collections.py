"""Public schemas for paper collection folders and items."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.knowledge import PaperDetail

SourceType = Literal['platform', 'private_upload']
ReadingStatus = Literal['want_to_read', 'reading', 'read']


class FolderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class FolderUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class CollectionFolder(BaseModel):
    id: int
    name: str
    is_default: bool
    system_key: ReadingStatus | None = None
    paper_count: int


class FolderListResponse(BaseModel):
    folders: list[CollectionFolder]


class CollectionPaperItem(PaperDetail):
    paper_id: str
    added_at: datetime
    is_available: bool = True


class CollectionPaperListResponse(BaseModel):
    items: list[CollectionPaperItem]
    total: int
    page: int
    page_size: int


class PaperCollectionResponse(BaseModel):
    folder_ids: list[int]


class PaperCollectionUpdateRequest(BaseModel):
    folder_ids: list[int]


class MoveCollectionItemRequest(BaseModel):
    target_folder_id: int


class CollectionSourceRequest(BaseModel):
    source_type: SourceType
    source_id: str = Field(min_length=1, max_length=2048, pattern=r'\S')


class DocumentCollectionUpdateRequest(CollectionSourceRequest):
    folder_ids: list[int] = Field(max_length=100)


class DocumentReadingStatusRequest(CollectionSourceRequest):
    reading_status: ReadingStatus


class CollectionDocumentItem(BaseModel):
    source_type: SourceType
    source_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    added_at: datetime
    reading_status: ReadingStatus
    folder_ids: list[int]
    is_available: bool = True
    filename: str | None = None
    size_bytes: int | None = None


class CollectionDocumentListResponse(BaseModel):
    items: list[CollectionDocumentItem]
    total: int
    page: int
    page_size: int
