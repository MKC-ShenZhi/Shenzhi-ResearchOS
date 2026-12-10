"""Business orders; provider calls never own entitlement state."""
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base


class BillingOrderRow(Base):
    __tablename__ = 'billing_orders'
    __table_args__ = (
        CheckConstraint('amount > 0', name='ck_billing_amount_positive'),
        UniqueConstraint('channel', 'mode', 'transaction_id', name='uq_billing_transaction'),
    )
    order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(255), index=True)
    plan_id: Mapped[str] = mapped_column(String(32))
    sku_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    policy_revision: Mapped[str] = mapped_column(ForeignKey('agent_entitlement_policies.policy_revision'))
    snapshot: Mapped[dict] = mapped_column(JSON)
    amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    channel: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(16))
    merchant_id: Mapped[str] = mapped_column(String(255))
    app_id: Mapped[str] = mapped_column(String(255))
    payment_status: Mapped[str] = mapped_column(String(16), default='pending')
    fulfillment_status: Mapped[str] = mapped_column(String(16), default='pending')
    fulfillment_error: Mapped[str | None] = mapped_column(String(255))
    transaction_id: Mapped[str | None] = mapped_column(String(128))
    payment: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subscription_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BillingPlanProfileRow(Base):
    """Display copy, benefit highlights, and platform-level feature flags per plan."""
    __tablename__ = 'billing_plan_profiles'
    plan_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    display_name_zh: Mapped[str] = mapped_column(String(64))
    display_name_en: Mapped[str] = mapped_column(String(64))
    description_zh: Mapped[str] = mapped_column(String(255))
    description_en: Mapped[str] = mapped_column(String(255))
    benefits_json: Mapped[dict] = mapped_column(JSON, default=dict)
    features_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)


class BillingPlanSkuRow(Base):
    """Multi-cycle commercial SKU pricing for paid plans."""
    __tablename__ = 'billing_plan_skus'
    __table_args__ = (
        CheckConstraint('amount_fen > 0', name='ck_billing_sku_amount_positive'),
        CheckConstraint('duration_months >= 1 AND duration_months <= 12', name='ck_billing_sku_duration'),
    )
    sku_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(32), index=True)
    billing_cycle: Mapped[str] = mapped_column(String(32))
    duration_months: Mapped[int] = mapped_column(Integer)
    amount_fen: Mapped[int] = mapped_column(Integer)
    original_amount_fen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default='CNY')
    badge_text: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_standard_monthly: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
