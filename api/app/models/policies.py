"""Policy register (migration 0004)."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import FetchedValue, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TenantRecord
from app.models.enums import PolicyCoverageBasis, PolicyPremiumFrequency, PolicyStatus, StockCategory


class Policy(TenantRecord):
    __tablename__ = "policies"

    policy_no: Mapped[str]
    policy_type_id: Mapped[UUID] = mapped_column(ForeignKey("policy_types.id"))
    insurer_id: Mapped[UUID] = mapped_column(ForeignKey("insurers.id"))
    broker: Mapped[str | None]
    period_from: Mapped[date]
    period_to: Mapped[date]
    renewal_date: Mapped[date | None]
    sum_insured: Mapped[Decimal]
    deductible: Mapped[Decimal] = mapped_column(server_default=FetchedValue())
    premium_total: Mapped[Decimal] = mapped_column(server_default=FetchedValue())
    premium_frequency: Mapped[PolicyPremiumFrequency] = mapped_column(Text, server_default=FetchedValue())
    intimation_days: Mapped[int | None]
    document_days: Mapped[int | None]
    survey_days: Mapped[int | None]
    coordinator_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    insurer_claims_email: Mapped[str | None]
    renewed_from_policy_id: Mapped[UUID | None] = mapped_column(ForeignKey("policies.id"))
    status: Mapped[PolicyStatus] = mapped_column(Text, server_default=FetchedValue())


class PolicyCoverage(TenantRecord):
    __tablename__ = "policy_coverage"

    plant_id: Mapped[UUID] = mapped_column(ForeignKey("plants.id"))
    policy_id: Mapped[UUID] = mapped_column(ForeignKey("policies.id"))
    storage_location_id: Mapped[UUID | None] = mapped_column(ForeignKey("storage_locations.id"))
    asset_class: Mapped[str | None]
    stock_category: Mapped[StockCategory | None] = mapped_column(Text)
    basis: Mapped[PolicyCoverageBasis] = mapped_column(Text)
    sum_insured: Mapped[Decimal | None]


class PremiumInstalment(TenantRecord):
    __tablename__ = "premium_instalments"

    policy_id: Mapped[UUID] = mapped_column(ForeignKey("policies.id"))
    instalment_no: Mapped[int]
    due_date: Mapped[date]
    amount: Mapped[Decimal]
    paid_on: Mapped[date | None]
    payment_ref: Mapped[str | None]
    receipt_document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id"))
