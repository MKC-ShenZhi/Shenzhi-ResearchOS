"""Message schema v1: typed content blocks and independently registered references.

Presentation messages are separate from the provider's tool-call transcript.
Add future block models to ContentBlock; transport envelopes stay unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Annotated, Any, Literal
from urllib.parse import parse_qsl, urlsplit

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, TypeAdapter, ValidationInfo, field_validator, model_serializer, model_validator

from agent_contracts.citations import CITATION, citation_ids
MessageStatus = Literal['running', 'done', 'failed', 'stopped', 'timeout', 'awaiting_input']
ReferenceType = Literal['paper', 'author', 'institution', 'webpage', 'dataset', 'funding']
_http_url = TypeAdapter(AnyHttpUrl)


class MessageModel(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True, revalidate_instances='always')


class MarkdownBlock(MessageModel):
    id: str = Field(min_length=1)
    type: Literal['markdown'] = 'markdown'
    content: str = ''


class ImageBlock(MessageModel):
    id: str = Field(min_length=1, pattern=r'\S')
    type: Literal['image'] = 'image'
    url: str = Field(min_length=1)
    alt: str | None = None
    caption: str | None = None
    reference_ids: list[Annotated[str, Field(min_length=1, pattern=r'^[A-Za-z0-9_.:-]+$')]] | None = None

    @field_validator('url')
    @classmethod
    def valid_resource_url(cls, value: str) -> str:
        # Root-relative assets are used by Agent workspace downloads. Never fetch
        # the URL during validation; type/availability is checked by the browser.
        if '\\' in value or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError('invalid image resource URL')
        try:
            parts = urlsplit(value)
            if value.startswith('/') and not value.startswith('//') and not parts.netloc:
                return value
            if (parts.scheme in {'http', 'https'} and parts.hostname and not parts.username
                    and not parts.password and (parts.port is None or parts.port > 0)):
                _http_url.validate_python(value)
                return value
        except ValueError:
            pass
        raise ValueError('image URL must be HTTP(S) or a root-relative resource path')


class PaperCard(MessageModel):
    """Paper-only optional presentation data; IDs and links stay on the block/Web."""
    authors: list[Annotated[str, Field(min_length=1, pattern=r'\S')]] | None = None
    year: int | None = Field(default=None, ge=1000)
    venue: str | None = Field(default=None, min_length=1, pattern=r'\S')
    abstract: str | None = None

    @field_validator('year')
    @classmethod
    def publication_year(cls, value: int | None) -> int | None:
        if value is not None and value > datetime.now(timezone.utc).year + 1:
            raise ValueError('publication year cannot exceed next year')
        return value


class AuthorAffiliation(MessageModel):
    institution: str | None = None
    position: str | None = None


class AuthorMetrics(MessageModel):
    source_work_count: int | None = Field(default=None, ge=0)
    citation_count: int | None = Field(default=None, ge=0)
    h_index: int | None = Field(default=None, ge=0)
    i10_index: int | None = Field(default=None, ge=0)


class AuthorData(MessageModel):
    name_zh: str | None = None
    name_en: str | None = None
    avatar_path: str | None = None
    affiliations: list[AuthorAffiliation] | None = None
    topics: list[str] | None = Field(default=None, max_length=3)
    bio_zh: str | None = None
    bio_en: str | None = None
    metrics: AuthorMetrics | None = None

    @field_validator('avatar_path')
    @classmethod
    def accessible_avatar(cls, value: str | None) -> str | None:
        return ImageBlock.valid_resource_url(value) if value is not None else None


class FundingData(MessageModel):
    funding_type: str | None = None
    program_category: str | None = None
    navigation_categories: list[str] | None = None
    paper_count: int | None = Field(default=None, ge=0)


class KnowledgeEntityBlock(MessageModel):
    id: str = Field(min_length=1, pattern=r'\S')
    type: Literal['knowledge_entity'] = 'knowledge_entity'
    entity_type: Literal['paper', 'author', 'funding', 'topic']
    entity_id: str = Field(min_length=1, pattern=r'\S')
    title: str = Field(min_length=1, pattern=r'\S')
    data: PaperCard | AuthorData | FundingData | None = None
    reference_ids: list[Annotated[str, Field(min_length=1, pattern=r'^[A-Za-z0-9_.:-]+$')]] | None = None

    @model_validator(mode='wrap')
    @classmethod
    def entities_without_references(cls, value: Any, handler):
        # Revalidation of an existing model otherwise exposes its shared default
        # reference_ids=None as if the caller had supplied the forbidden field.
        if isinstance(value, cls) and value.entity_type in {'author', 'funding'}:
            if value.reference_ids is not None:
                raise ValueError(f'{value.entity_type} entities do not define reference_ids')
            value = value.model_dump()
        if isinstance(value, dict) and value.get('entity_type') in {'author', 'funding'} and 'reference_ids' in value:
            raise ValueError(f"{value['entity_type']} entities do not define reference_ids")
        return handler(value)

    @model_serializer(mode='wrap')
    def serialize_entity(self, handler):
        value = handler(self)
        if self.entity_type in {'author', 'funding'}:
            value.pop('reference_ids', None)
        return value

    @field_validator('data', mode='before')
    @classmethod
    def supported_data(cls, value: Any, info: ValidationInfo) -> PaperCard | AuthorData | FundingData | None:
        if value is None:
            return None
        # Select by entity_type before parsing: even empty objects must use the
        # correct strict model, never whichever union branch happens to accept.
        model = {'paper': PaperCard, 'author': AuthorData, 'funding': FundingData}.get(info.data.get('entity_type'))
        if model is None:
            raise ValueError('structured data is defined only for paper, author and funding entities')
        return model.model_validate(value)


MIME_TYPE_PATTERN = r'^[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}$'


class FileBlock(MessageModel):
    id: str = Field(min_length=1, pattern=r'\S')
    type: Literal['file'] = 'file'
    filename: str = Field(min_length=1, pattern=r'\S')
    url: str = Field(min_length=1)
    mime_type: str = Field(pattern=MIME_TYPE_PATTERN)

    @field_validator('filename')
    @classmethod
    def filename_only(cls, value: str) -> str:
        if value in {'.', '..'} or any(c in '/\\' or ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('filename must be a name, not a local path')
        return value

    @field_validator('url')
    @classmethod
    def authenticated_file_url(cls, value: str) -> str:
        # This is the existing owner-checked Backend download route. Do not
        # accept arbitrary external URLs and imply they have passed permission checks.
        if value.count('?') != 1 or '\\' in value or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('invalid file access URL')
        parts = urlsplit(value)
        if (parts.scheme or parts.netloc or parts.fragment
                or not re.fullmatch(r'/api/v2/agent/session/[A-Za-z0-9_-]+/file', parts.path)):
            raise ValueError('file URL must use the authenticated session file endpoint')
        pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
        query = dict(pairs)
        if (len(query) != len(pairs) or not {'path'} <= query.keys() <= {'path', 'download'}
                or query.get('download', 'false') not in {'true', 'false'}):
            raise ValueError('invalid file access query')
        path = query['path']
        if (not path or '\\' in path or ':' in path
                or any(ord(c) < 32 or ord(c) == 127 for c in path)
                or any(segment in {'', '.', '..'} for segment in path.split('/'))):
            raise ValueError('file path must stay relative to the session workspace')
        return value


ContentBlock = Annotated[MarkdownBlock | ImageBlock | KnowledgeEntityBlock | FileBlock, Field(discriminator='type')]


class Reference(MessageModel):
    id: str = Field(min_length=1, pattern=r'^[A-Za-z0-9_.:-]+$')
    type: ReferenceType
    title: str = Field(min_length=1)
    url: str | None = None
    entity_id: str | None = None
    authors: list[str] | None = None
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None

    @model_validator(mode='after')
    def abstract_source_type(self) -> Reference:
        if self.abstract is not None and self.type not in {'paper', 'webpage'}:
            raise ValueError('abstract is supported only for paper and webpage references')
        return self


class MessageMetadata(MessageModel):
    id: str = Field(min_length=1)
    role: Literal['assistant'] = 'assistant'
    status: MessageStatus = 'running'
    created_at: float = Field(ge=0, allow_inf_nan=False)
    schema_version: Literal[1] = 1
    metadata: dict[str, Any] | None = None


class AIMessage(MessageMetadata):
    blocks: list[ContentBlock] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)

    @model_validator(mode='after')
    def valid_links(self) -> AIMessage:
        for name, items in (('block', self.blocks), ('reference', self.references)):
            ids = [item.id for item in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f'duplicate {name} id')
        references = {ref.id for ref in self.references}
        for block in self.blocks:
            if isinstance(block, MarkdownBlock):
                missing = set(citation_ids(block.content)) - references
                if missing:
                    raise ValueError(f'unresolved citations: {sorted(missing)}')
            elif isinstance(block, (ImageBlock, KnowledgeEntityBlock)):
                missing = set(block.reference_ids or []) - references
                if missing:
                    raise ValueError(f'unresolved {block.type} references: {sorted(missing)}')
        return self


class MessageStart(MessageModel):
    message: AIMessage

    @model_validator(mode='after')
    def running_message(self):
        if self.message.status != 'running':
            raise ValueError('message_start requires a running message')
        return self


class BlockStart(MessageModel):
    message_id: str = Field(min_length=1)
    block: ContentBlock


class BlockDelta(MessageModel):
    message_id: str = Field(min_length=1)
    block_id: str = Field(min_length=1)
    delta: str


class BlockEnd(MessageModel):
    message_id: str = Field(min_length=1)
    block_id: str = Field(min_length=1)


class ReferenceUpsert(MessageModel):
    message_id: str = Field(min_length=1)
    reference: Reference


class MessageEnd(MessageModel):
    message: AIMessage

    @model_validator(mode='after')
    def terminal_message(self):
        if self.message.status == 'running':
            raise ValueError('message_end requires a terminal message')
        return self


MESSAGE_EVENT_MODELS = {
    'message_start': MessageStart,
    'block_start': BlockStart,
    'block_delta': BlockDelta,
    'block_end': BlockEnd,
    'reference_upsert': ReferenceUpsert,
    'message_end': MessageEnd,
}
