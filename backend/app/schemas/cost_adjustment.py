from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator
from pydantic_core import PydanticCustomError

from app.core.decimal import fits_numeric_28_12
from app.schemas.common import DecimalString


def _ensure_non_negative(value: Decimal, field_name: str) -> Decimal:
    _ensure_numeric_storage_range(value, field_name)
    if value < 0:
        raise PydanticCustomError(
            "negative_numeric_field",
            "{field} must be non-negative.",
            {"field": field_name},
        )
    return value


def _ensure_positive(value: Decimal, field_name: str) -> Decimal:
    _ensure_numeric_storage_range(value, field_name)
    if value <= 0:
        raise PydanticCustomError(
            "non_positive_numeric_field",
            "{field} must be positive.",
            {"field": field_name},
        )
    return value


def _ensure_numeric_storage_range(value: Decimal, field_name: str) -> None:
    if fits_numeric_28_12(value):
        return
    raise PydanticCustomError(
        "cost_adjustment_numeric_out_of_range",
        "{field} must fit NUMERIC(28,12).",
        {"field": field_name},
    )

class HoldingDefaultsResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    fee_currency: str
    commission_rate: str
    minimum_commission: str
    per_share_fee: str
    fixed_fee: str


class CostBasisStateResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    quantity: str
    average_cost_price: str
    total_cost_trade_currency: str


class FeePreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    mode: Literal["estimated", "actual"]
    currency: str
    amount: str
    amount_cny: str | None


class CostAdjustmentPreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    holding_id: UUID
    holding_version: int
    operation: Literal["purchase", "sell", "manual_correction", "restore"]
    before: CostBasisStateResponse
    after: CostBasisStateResponse
    fee: FeePreviewResponse | None = None
    note: str | None = None
    adjustment_id: UUID | None = None


class CostAdjustmentHistoryItemResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    operation_type: str
    before: CostBasisStateResponse
    after: CostBasisStateResponse
    input_summary: dict[str, Any]
    note: str | None = None
    created_at: datetime


class CostAdjustmentCollectionResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    holding_id: UUID
    holding_version: int
    defaults: HoldingDefaultsResponse | None = None
    items: list[CostAdjustmentHistoryItemResponse]


class TradeMetadata(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    trade_date: date | None = None
    broker_average_cost_price: DecimalString | None = None

    @field_validator("trade_date")
    @classmethod
    def validate_trade_date(cls, value: date | None) -> date | None:
        if value is not None and value > datetime.now(ZoneInfo("Asia/Shanghai")).date():
            raise ValueError("Trade date cannot be in the future.")
        return value

    @field_validator("broker_average_cost_price")
    @classmethod
    def validate_broker_cost(cls, value: Decimal | None) -> Decimal | None:
        return None if value is None else _ensure_non_negative(value, "broker_average_cost_price")


class PurchasePreviewRequest(TradeMetadata):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    quantity: DecimalString
    price: DecimalString
    actual_trade_amount: DecimalString | None = None
    fee_currency: str | None = None
    commission_rate: DecimalString | None = None
    minimum_commission: DecimalString | None = None
    per_share_fee: DecimalString | None = None
    fixed_fee: DecimalString | None = None
    actual_fee: DecimalString | None = None
    save_fee_defaults: bool = False
    note: str | None = None

    @field_validator("fee_currency")
    @classmethod
    def normalize_fee_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.upper()

    @field_validator("actual_trade_amount")
    @classmethod
    def validate_trade_amount(cls, value: Decimal | None) -> Decimal | None:
        return None if value is None else _ensure_positive(value, "actual_trade_amount")

    @field_validator("quantity", "price")
    @classmethod
    def validate_positive_decimal(cls, value: Decimal, info) -> Decimal:
        return _ensure_positive(value, info.field_name)

    @field_validator(
        "commission_rate",
        "minimum_commission",
        "per_share_fee",
        "fixed_fee",
        "actual_fee",
    )
    @classmethod
    def validate_non_negative_decimal(
        cls, value: Decimal | None, info
    ) -> Decimal | None:
        if value is None:
            return None
        return _ensure_non_negative(value, info.field_name)


class SellPreviewRequest(TradeMetadata):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    quantity: DecimalString
    net_proceeds_trade_currency: DecimalString | None = None
    note: str | None = None

    @field_validator("net_proceeds_trade_currency")
    @classmethod
    def validate_net_proceeds(cls, value: Decimal | None) -> Decimal | None:
        return None if value is None else _ensure_non_negative(value, "net_proceeds_trade_currency")

    @field_validator("quantity")
    @classmethod
    def validate_positive_quantity(cls, value: Decimal) -> Decimal:
        return _ensure_positive(value, "quantity")


class ManualCorrectionPreviewRequest(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    quantity: DecimalString
    average_cost_price: DecimalString
    note: str | None = None

    @field_validator("quantity", "average_cost_price")
    @classmethod
    def validate_non_negative_decimal(cls, value: Decimal, info) -> Decimal:
        return _ensure_non_negative(value, info.field_name)


class RestorePreviewRequest(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    note: str | None = None


class RestoreConfirmPayload(RestorePreviewRequest):
    adjustment_id: UUID


class CostAdjustmentConfirmRequest(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    expected_version: int
    operation: Literal["purchase", "sell", "manual_correction", "restore"]
    payload: dict[str, Any]
