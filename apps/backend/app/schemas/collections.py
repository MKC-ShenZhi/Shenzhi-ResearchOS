"""Public schemas for paper collection folders and items."""
from typing import Literal

from pydantic import BaseModel, Field


SourceType = Literal['platform', 'private_upload']
ReadingStatus = Literal['want_to_read', 'reading', 'read']
FolderIconKey = Literal['folder', 'book-open', 'brain', 'flask-conical', 'bot',
                        'image', 'code', 'microscope', 'lightbulb', 'graduation-cap']
FolderColorKey = Literal['blue', 'purple', 'green', 'orange', 'pink', 'red', 'teal', 'gray']


class FolderAppearance(BaseModel):
    icon_key: FolderIconKey | None = None
    color_key: FolderColorKey | None = None


class FolderCreateRequest(FolderAppearance):
    name: str = Field(min_length=1, max_length=255)


class FolderUpdateRequest(FolderAppearance):
    name: str = Field(min_length=1, max_length=255)


class CollectionFolder(BaseModel):
    id: int
    name: str
    is_default: bool
    system_key: ReadingStatus | None = None
    icon_key: FolderIconKey | None = None
    color_key: FolderColorKey | None = None
    paper_count: int


class FolderListResponse(BaseModel):
    folders: list[CollectionFolder]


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
