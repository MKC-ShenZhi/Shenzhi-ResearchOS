from typing import Literal, Any
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ExpectedQuote(BaseModel):
    model_config = ConfigDict(extra='forbid')
    quoted_at: datetime
    quote_token: str


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    plan_id: Literal['research']


class CreateOrder(BaseModel):
    model_config = ConfigDict(extra='forbid')
    plan_id: Literal['basic', 'pro', 'research']
    channel: Literal['alipay', 'wechat']
    sku_id: str | None = Field(default=None, min_length=1, max_length=64)
    expected_quote: ExpectedQuote | None = None


class AdminBillingProfile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    plan_id: Literal['basic', 'pro', 'research']
    display_name_zh: str = Field(min_length=1, max_length=64)
    display_name_en: str = Field(min_length=1, max_length=64)
    description_zh: str = Field(min_length=1, max_length=255)
    description_en: str = Field(min_length=1, max_length=255)
    benefits_json: dict[str, list[str]] = Field(default_factory=dict)
    features_json: dict[str, Any] = Field(default_factory=dict)


class AdminBillingSku(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str = Field(min_length=1, max_length=64, pattern=r'^[a-z0-9_-]+$')
    plan_id: Literal['pro', 'research']
    billing_cycle: Literal['monthly', 'quarterly', 'yearly', 'custom']
    duration_months: int = Field(ge=1, le=12)
    amount_fen: int = Field(gt=0, le=100_000_000)
    original_amount_fen: int | None = Field(default=None, gt=0, le=100_000_000)
    currency: Literal['CNY'] = 'CNY'
    badge_text: str | None = Field(default=None, max_length=64)
    enabled: bool = True
    is_standard_monthly: bool = False
    sort_order: int = Field(default=0, ge=0, le=1000)


class AdminBillingCatalogUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation_id: str = Field(min_length=8, max_length=180)
    reason: str = Field(min_length=1, max_length=255)
    profiles: list[AdminBillingProfile] = Field(min_length=3, max_length=3)
    skus: list[AdminBillingSku] = Field(min_length=2, max_length=30)
