"""Display-only model information for the Admin catalog."""
from typing import Literal
from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, model_validator


class PriceTier(BaseModel):
    label: str
    currency: str = Field(min_length=3, max_length=3)
    input_min_tokens: int = Field(default=0, ge=0)
    input_max_tokens: int | None = Field(default=None, gt=0)
    schedule: str | None = None
    input: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cache_read: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cache_write: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    output: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode='after')
    def valid_range(self):
        if self.input_max_tokens is not None and self.input_max_tokens <= self.input_min_tokens:
            raise ValueError('Invalid input token range')
        return self


class ModelMetadata(BaseModel):
    description: str | None = None
    context_length_display: str | None = None
    notes: list[str] = Field(default_factory=list)
    documentation_url: HttpUrl | None = None
    source_url: HttpUrl | None = None
    verified_at: AwareDatetime | None = None
    effective_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    pricing: list[PriceTier] = Field(default_factory=list)
    source_state: Literal['live', 'stale', 'snapshot'] = 'snapshot'
    refreshable: bool = False

    @model_validator(mode='after')
    def price_source(self):
        if self.pricing and (self.source_url is None or self.verified_at is None):
            raise ValueError('Prices require a source and verification time')
        return self


class ModelMetadataCatalogResponse(BaseModel):
    items: dict[str, ModelMetadata]
    refreshable_providers: list[str]


class ModelMetadataRefreshRequest(BaseModel):
    provider_id: str | None = Field(default=None, max_length=100)


class ProviderRefreshStatus(BaseModel):
    provider_id: str
    status: Literal['updated', 'cached', 'failed']
    source_state: Literal['live', 'stale', 'snapshot']
    updated_models: int = 0
    skipped_models: int = 0
    verified_at: AwareDatetime | None = None
    error: str | None = None


class ModelMetadataRefreshResponse(BaseModel):
    refreshed_at: AwareDatetime
    providers: list[ProviderRefreshStatus]
