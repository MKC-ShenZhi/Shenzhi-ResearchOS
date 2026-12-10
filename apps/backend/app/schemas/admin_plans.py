from typing import Literal, Any
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict, model_validator
from app.services.agent_entitlements.policy import EntitlementPolicy, ModelBudgetProfile


class AdminWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation_id: str = Field(min_length=8, max_length=180)
    reason: str = Field(min_length=1, max_length=255)
    approval_ref: str | None = Field(default=None, max_length=255)


class PublishPlans(AdminWrite):
    policies: list[EntitlementPolicy] = Field(min_length=3, max_length=3)
    capabilities: dict[str, Any]
    risk_approval_ref: str | None = Field(default=None, max_length=255)


class SkillLimitConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    period: Literal['day', 'month'] = 'day'
    limit: int = Field(ge=1, le=100000)


class VisualPlanConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    daily_tokens: int = Field(ge=1, le=1_000_000_000)
    models: list[str] = Field(min_length=1)
    skills: list[str] = Field(default_factory=list)
    skill_limits: dict[str, SkillLimitConfig] = Field(default_factory=dict)


class VisualPublishPreview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    release: str | None = Field(default=None, max_length=120)
    plans: dict[Literal['basic', 'pro', 'research'], VisualPlanConfig]
    model_budgets: dict[str, ModelBudgetProfile] = Field(default_factory=dict)
    risk_profile: str | None = Field(default=None, max_length=120)


class VisualPublishPlans(AdminWrite):
    release: str | None = Field(default=None, max_length=120)
    plans: dict[Literal['basic', 'pro', 'research'], VisualPlanConfig]
    model_budgets: dict[str, ModelBudgetProfile] = Field(default_factory=dict)
    risk_profile: str | None = Field(default=None, max_length=120)
    risk_approval_ref: str | None = Field(default=None, max_length=255)
    auto_rollout: bool = True
    release_note: str | None = Field(default=None, max_length=255)


class AssignPlans(AdminWrite):
    user_ids: list[str] = Field(min_length=1, max_length=100)
    action: Literal['assign', 'disable', 'restore'] = 'assign'
    plan_id: Literal['basic','pro','research'] | None = None
    policy_revision: str | None = Field(default=None, max_length=255)
    duration_months: int | None = Field(default=None, strict=True, ge=1, le=12)
    initialize_only: bool = False
    preview: bool = True

    @model_validator(mode='after')
    def validate_duration(self):
        if self.action == 'assign' and self.plan_id in ('pro', 'research'):
            if self.duration_months is None:
                raise ValueError('Pro/Research requires duration_months (1–12)')
        elif self.duration_months is not None:
            raise ValueError('duration_months only applies to Pro/Research assignments')
        return self


class MigrationPreview(BaseModel):
    before: datetime
    limit: int = Field(default=100, ge=1, le=100)


class ReconcileGrant(AdminWrite):
    evidence_ref: str = Field(min_length=1, max_length=255)
    preview: bool = True
