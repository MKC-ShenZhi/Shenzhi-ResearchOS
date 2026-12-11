"""ShenZhi's public contract for NSFC projects."""

from pydantic import ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.schemas.knowledge import KnowledgeModel


class ProjectModel(KnowledgeModel):
    model_config = ConfigDict(alias_generator=to_camel)


class ProjectSummary(ProjectModel):
    award_number: str = Field(min_length=1)
    name: str = Field(min_length=1)
    award_year: int
    status: str
    program_id: str = ''
    program: str
    institutions: list[str]
    topics: list[str]
    summary: str = ''
    principal_investigators: list[str] = Field(default_factory=list)
    paper_count: int | None = Field(default=None, ge=0)


class ProjectList(ProjectModel):
    items: list[ProjectSummary]
    total: int = Field(ge=0)


class ProjectMember(ProjectModel):
    name: str
    role: str


class ProjectPaper(ProjectModel):
    id: str
    title: str
    source_url: str | None


class ProjectDetail(ProjectSummary):
    agencies: list[str] = Field(default_factory=list)
    program_categories: list[str] = Field(default_factory=list)
    start_date: str
    end_date: str
    source_url: str | None
    members: list[ProjectMember]
    papers: list[ProjectPaper]


class FundingEntity(ProjectModel):
    model_config = ConfigDict(extra='ignore')
    name: str
    funding_id: str
    funding_type: str
    program_category: str | None = None
    navigation_categories: list[str] = Field(default_factory=list)


class NavigationReference(ProjectModel):
    model_config = ConfigDict(extra='ignore')
    kind: str
    target_id: str = Field(min_length=1)


class NavigationItem(ProjectModel):
    model_config = ConfigDict(extra='ignore')
    id: int = Field(gt=0)
    label: str = Field(min_length=1)
    kind: str | None = None
    has_children: bool
    partial: bool
    references: list[NavigationReference]


class FundingNavigation(ProjectModel):
    model_config = ConfigDict(extra='ignore')
    items: list[NavigationItem]


class FundingProjectExample(ProjectModel):
    id: int
    label: str
    node_ids: list[int]
    category_labels: list[str]


class FundingProjectExamples(ProjectModel):
    items: list[FundingProjectExample]
