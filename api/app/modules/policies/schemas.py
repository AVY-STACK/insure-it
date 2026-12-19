from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.modules.common import Strict

Frequency = Literal["annual", "half_yearly", "quarterly", "monthly"]
PolicyStatus = Literal["draft", "active", "cancelled"]
Money = Decimal
CoverageStatus = Literal["under_insured", "near_limit", "adequate", "over_insured", "no_data"]


class CoverageIn(Strict):
    plant_id: UUID
    basis: Literal["asset", "stock"]
    storage_location_id: UUID | None = None
    asset_class: str | None = Field(None, min_length=1, max_length=200)
    stock_category: Literal["RM", "WIP", "FG"] | None = None
    sum_insured: Decimal | None = Field(
        None, gt=0, max_digits=18, decimal_places=2
    )  # blank: shares the policy's


class PolicyIn(Strict):
    policy_no: str = Field(min_length=1, max_length=100)
    policy_type_id: UUID
    insurer_id: UUID
    broker: str | None = Field(None, max_length=200)
    period_from: date
    period_to: date
    renewal_date: date | None = None
    sum_insured: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    deductible: Decimal = Field(Decimal(0), ge=0, max_digits=18, decimal_places=2)
    premium_total: Decimal = Field(Decimal(0), ge=0, max_digits=18, decimal_places=2)
    premium_frequency: Frequency = "annual"
    intimation_days: int | None = Field(None, gt=0, le=365)
    document_days: int | None = Field(None, gt=0, le=365)
    survey_days: int | None = Field(None, gt=0, le=365)
    coordinator_user_id: UUID | None = None
    insurer_claims_email: EmailStr | None = None
    renewed_from_policy_id: UUID | None = None
    status: PolicyStatus = "active"
    coverage: list[CoverageIn] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _period(self) -> "PolicyIn":
        if self.period_to <= self.period_from:
            raise ValueError("period_to must be after period_from")
        return self


class PolicyUpdate(Strict):
    policy_no: str | None = Field(None, min_length=1, max_length=100)
    insurer_id: UUID | None = None
    broker: str | None = Field(None, max_length=200)
    period_from: date | None = None
    period_to: date | None = None
    renewal_date: date | None = None
    sum_insured: Decimal | None = Field(None, gt=0, max_digits=18, decimal_places=2)
    deductible: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    premium_total: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    premium_frequency: Frequency | None = None
    intimation_days: int | None = Field(None, gt=0, le=365)
    document_days: int | None = Field(None, gt=0, le=365)
    survey_days: int | None = Field(None, gt=0, le=365)
    coordinator_user_id: UUID | None = None
    insurer_claims_email: EmailStr | None = None
    status: PolicyStatus | None = None


class CoverageReplace(Strict):
    lines: list[CoverageIn] = Field(max_length=200)


class InstalmentUpdate(Strict):
    due_date: date | None = None
    amount: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)


class PaymentIn(Strict):
    paid_on: date
    payment_ref: str = Field(min_length=1, max_length=100)
    receipt_document_id: UUID | None = None


class InstalmentOut(BaseModel):
    id: UUID
    instalment_no: int
    due_date: date
    amount: Decimal
    paid_on: date | None
    payment_ref: str | None
    receipt_document_id: UUID | None


class CoverageResultOut(BaseModel):
    status: CoverageStatus
    sum_insured: Decimal
    value: Decimal | None
    gap: Decimal
    as_on_date: date | None
    freshness: Literal["synced", "stale"] | None
    label: str
    days_old: int | None
    shared: bool


class CoverageLineOut(BaseModel):
    id: UUID
    plant_id: UUID
    plant_code: str
    basis: Literal["asset", "stock"]
    storage_location_id: UUID | None
    asset_class: str | None
    stock_category: str | None
    sum_insured: Decimal | None
    result: CoverageResultOut | None  # None for register-only policy types


class PolicySummary(BaseModel):
    id: UUID
    policy_no: str
    policy_type_id: UUID
    type_name: str
    insurer_id: UUID
    insurer_name: str
    period_from: date
    period_to: date
    sum_insured: Decimal
    premium_total: Decimal
    status: PolicyStatus
    plant_ids: list[UUID]
    created_at: datetime


class PolicyPage(BaseModel):
    items: list[PolicySummary]
    next_cursor: str | None = None


class PolicyOut(PolicySummary):
    type_code: str
    register_only: bool
    erp_feeds: list[str]
    broker: str | None
    renewal_date: date | None
    deductible: Decimal
    premium_frequency: Frequency
    intimation_days: int | None
    document_days: int | None
    survey_days: int | None
    coordinator_user_id: UUID | None
    insurer_claims_email: str | None
    renewed_from_policy_id: UUID | None
    coverage: list[CoverageLineOut]
    instalments: list[InstalmentOut]
