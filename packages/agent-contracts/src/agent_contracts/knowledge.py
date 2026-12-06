"""Shared wire schemas for Agent access to Backend-owned Knowledge services."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from .wire import WireModel


class KnowledgeProvenanceWire(WireModel):
    provider: str = 'knowledge-base'
    external_id: str | None = Field(default=None, alias='externalId')
    retrieved_at: datetime | None = Field(default=None, alias='retrievedAt')
    source_version: str | None = Field(default=None, alias='sourceVersion')


class KnowledgeSearchRequestWire(WireModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=10, alias='topK', ge=1, le=100)
    offset: int | None = Field(default=None, ge=0)
    year_from: int | None = Field(default=None, alias='yearFrom')
    year_to: int | None = Field(default=None, alias='yearTo')
    venue: list[str] = Field(default_factory=list)
    author: list[str] = Field(default_factory=list)
    keyword: list[str] = Field(default_factory=list)
    subject: list[str] = Field(default_factory=list)


class KnowledgePaperResultWire(WireModel):
    id: str
    image_id: str | None = Field(default=None, alias='imageId')
    title: str
    abstract: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    keywords: list[str] = Field(default_factory=list)
    subjects: list[str] = Field(default_factory=list)
    score: float | None = None
    rank: int | None = None
    provenance: KnowledgeProvenanceWire


class KnowledgeSearchResponseWire(WireModel):
    results: list[KnowledgePaperResultWire] = Field(default_factory=list)
    has_more: bool = Field(default=False, alias='hasMore')
    total: int | None = None


class KnowledgeGraphQueryWire(WireModel):
    depth: int = Field(default=1, ge=1, le=3)


class KnowledgePaperDetailWire(KnowledgePaperResultWire):
    doi: str | None = None
    pdf_url: str | None = Field(default=None, alias='pdfUrl')
    citation_count: int | None = Field(default=None, alias='citationCount')
    reference_count: int | None = Field(default=None, alias='referenceCount')


class KnowledgeGraphNodeWire(WireModel):
    id: str
    kind: str
    label: str
    properties: dict[str, Any] = Field(default_factory=dict)
    provenance: KnowledgeProvenanceWire


class KnowledgeGraphEdgeWire(WireModel):
    source_id: str = Field(alias='sourceId')
    target_id: str = Field(alias='targetId')
    relation: str
    description: str | None = None
    weight: float | None = None
    provenance: KnowledgeProvenanceWire


class KnowledgePaperGraphWire(WireModel):
    root_id: str = Field(alias='rootId')
    nodes: list[KnowledgeGraphNodeWire] = Field(default_factory=list)
    edges: list[KnowledgeGraphEdgeWire] = Field(default_factory=list)
    provenance: KnowledgeProvenanceWire


class KnowledgeScholarAffiliationWire(WireModel):
    institution: str | None = None
    position: str | None = None


class KnowledgeScholarMetricsWire(WireModel):
    source_work_count: int | None = Field(default=None, ge=0)
    citation_count: int | None = Field(default=None, ge=0)
    h_index: int | None = Field(default=None, ge=0)
    i10_index: int | None = Field(default=None, ge=0)


class KnowledgeScholarProfileWire(WireModel):
    scholar_id: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    avatar_path: str | None = None
    affiliations: list[KnowledgeScholarAffiliationWire] | None = None
    topics: list[str] = Field(default_factory=list)
    bio_zh: str | None = None
    bio_en: str | None = None
    metrics: KnowledgeScholarMetricsWire | None = None


class KnowledgeScholarSearchResponseWire(WireModel):
    items: list[KnowledgeScholarProfileWire] = Field(default_factory=list)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    total: int | None = Field(default=None, ge=0)
    has_more: bool = False


class KnowledgeScholarPapersResponseWire(WireModel):
    items: list[KnowledgePaperDetailWire] = Field(default_factory=list)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    total: int | None = Field(default=None, ge=0)
    has_more: bool = False


class KnowledgeTopicWire(WireModel):
    id: str = Field(min_length=1)
    name_zh: str | None = None
    name_en: str | None = None
    taxonomy: Literal['openalex', 'curated']
    level: Literal['domain', 'field', 'subfield', 'topic'] | None = None
    description_zh: str | None = None
    description_en: str | None = None
    image_path: str | None = None
    matching_enabled: bool | None = None
    paper_count: int = Field(ge=0)


class KnowledgeTopicSearchResponseWire(WireModel):
    items: list[KnowledgeTopicWire] = Field(default_factory=list)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    total: int | None = Field(default=None, ge=0)
    has_more: bool = False


class KnowledgeTopicPapersResponseWire(WireModel):
    items: list[KnowledgePaperResultWire] = Field(default_factory=list)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    total: int | None = Field(default=None, ge=0)
    has_more: bool = False


class KnowledgeFundingWire(WireModel):
    funding_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    funding_type: str | None = None
    program_category: str | None = None
    navigation_categories: list[str] | None = None
    paper_count: int | None = Field(default=None, ge=0)


class KnowledgeFundingSearchResponseWire(WireModel):
    items: list[KnowledgeFundingWire] = Field(default_factory=list)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    total: int | None = Field(default=None, ge=0)
    has_more: bool = False
