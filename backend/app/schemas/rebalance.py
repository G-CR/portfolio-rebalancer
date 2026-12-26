from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.schemas.common import DecimalString


def _ensure_finite_nonnegative(value: Decimal, field_name: str) -> Decimal:
    if not value.is_finite():
        raise PydanticCustomError(
            "rebalance_numeric_not_finite",
            "{field} must be finite.",
            {"field": field_name},
        )
    if value < 0:
        raise PydanticCustomError(
            "negative_numeric_field",
            "{field} must be non-negative.",
            {"field": field_name},
        )
    return value


class RebalancePreviewRequest(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    session_token: str
    request_token: str
    # None uses normal ETF trading. Zero starts reserving from an empty balance.
    csi_reserve_cny: DecimalString | None = Field(default=None, ge=0, max_digits=28, decimal_places=12)
    available_cny: DecimalString
    available_usd: DecimalString
    allow_sell: bool | None = None
    allow_fx: bool | None = None
    tolerance: DecimalString | None = None
    minimum_contribution_cny: DecimalString = Decimal("0")
    acknowledge_stale_data: bool = False

    @field_validator(
        "available_cny",
        "available_usd",
        "minimum_contribution_cny",
        "tolerance",
    )
    @classmethod
    def validate_nonnegative_decimal(cls, value: Decimal | None, info) -> Decimal | None:
        if value is None:
            return None
        value = _ensure_finite_nonnegative(value, info.field_name)
        if info.field_name == "tolerance" and value > 1:
            raise PydanticCustomError(
                "rebalance_tolerance_out_of_range",
                "tolerance must not exceed 1.",
        )
        return value


class RebalancePlanCreateRequest(RebalancePreviewRequest):
    idempotency_key: str
    expected_input_signature: str | None = None


class RebalancePlanTransitionRequest(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    idempotency_key: str


class TradeSuggestionResponse(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)

    symbol: str
    action: Literal["buy", "sell"]
    quantity: DecimalString
    amount_cny: DecimalString
    amount_trade_currency: DecimalString
    reason_code: Literal[
        "UNDERWEIGHT_WITH_CASH",
        "UNDERWEIGHT_AFTER_FX",
        "UNDERWEIGHT_WITH_SELL_PROCEEDS",
        "UNDERWEIGHT_WITH_CASH_AND_FX",
        "UNDERWEIGHT_WITH_CASH_AND_SELL_PROCEEDS",
        "UNDERWEIGHT_AFTER_SELL_AND_FX",
        "UNDERWEIGHT_WITH_CASH_SELL_PROCEEDS_AND_FX",
        "OVERWEIGHT_AFTER_CASH",
        "REDUCE_MAX_DRIFT",
        "REDUCE_TOTAL_DRIFT",
        "REALLOCATE_OUTSIDE_TOLERANCE",
    ]
    reason: str


class ProjectedWeightResponse(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)

    asset_class_id: str
    before: DecimalString
    after: DecimalString
    target: DecimalString


class RebalanceResultResponse(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)

    @model_validator(mode="before")
    @classmethod
    def fill_legacy_optimizer_metadata(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        # Plans saved before the certified optimizer did not serialize these
        # fields. Preserve them as readable historical responses without
        # claiming their output was certified, while deriving metadata that is
        # observable from the stored historical result.
        try:
            fx_required_cny = Decimal(str(value.get("fx_required_cny", "0")))
        except ArithmeticError:
            fx_required_cny = Decimal("0")
        if not fx_required_cny.is_finite():
            fx_required_cny = Decimal("0")
        trades = value.get("trades", ())
        sell_phase_used = isinstance(trades, (list, tuple)) and any(
            isinstance(trade, dict) and trade.get("action") == "sell"
            for trade in trades
        )
        return {
            "buy_only_max_drift": value.get("max_drift_after", Decimal("0")),
            "optimization_precision": Decimal("0.0001"),
            "optimization_certified": False,
            "optimality_gap": Decimal("0"),
            "sell_phase_used": sell_phase_used,
            "net_fx_direction": "cny_to_usd" if fx_required_cny > 0 else "none",
            "net_fx_amount_cny": fx_required_cny if fx_required_cny > 0 else Decimal("0"),
            **value,
        }

    feasible: bool
    max_drift_before: DecimalString
    max_drift_after: DecimalString
    buy_only_max_drift: DecimalString
    minimum_contribution_cny: DecimalString = Decimal("0")
    contribution_shortfall_cny: DecimalString = Decimal("0")
    net_contribution_cny: DecimalString = Decimal("0")
    optimization_precision: DecimalString
    optimization_certified: bool
    optimality_gap: DecimalString
    sell_phase_used: bool
    net_fx_direction: Literal["cny_to_usd", "usd_to_cny", "none"]
    net_fx_amount_cny: DecimalString
    fx_required_cny: DecimalString
    remaining_cny: DecimalString
    remaining_usd: DecimalString
    projected_weights: tuple[ProjectedWeightResponse, ...]
    trades: tuple[TradeSuggestionResponse, ...]


class CsiReserveResponse(BaseModel):
    existing_cny: DecimalString
    additional_cny: DecimalString
    total_cny: DecimalString


class RebalancePreviewResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_token: str
    request_token: str
    status: Literal["ok"]
    data_status: Literal["valid", "stale", "manual"]
    acknowledge_stale_data: bool
    refresh_attempted: bool
    result: RebalanceResultResponse
    input_signature: str | None = None
    csi_reserve: CsiReserveResponse | None = None


RebalancePreviewJobStatus = Literal[
    "queued",
    "refreshing",
    "calculating",
    "succeeded",
    "failed",
]


class RebalancePreviewJobStatusResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    status: RebalancePreviewJobStatus
    result: RebalancePreviewResponse | None = None
    error: dict[str, Any] | None = None
    payload: dict[str, Any] | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None
    is_current: bool | None = None


class RebalancePlanResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    status: Literal["draft", "in_progress", "completed", "cancelled"]
    available_cny: DecimalString
    available_usd: DecimalString
    minimum_trade_cny: DecimalString | None
    allow_sell: bool
    allow_fx: bool
    acknowledge_stale_data: bool
    tolerance: DecimalString
    data_version: str
    data_status: Literal["valid", "stale", "manual"]
    market_data_record_ids: dict[str, str]
    holding_versions: dict[str, int]
    asset_class_targets: dict[str, str] = Field(default_factory=dict)
    result: RebalanceResultResponse
    before_snapshot_id: str | None
    after_snapshot_id: str | None
    created_at: str
    updated_at: str


class RebalancePlanCollectionResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[RebalancePlanResponse]
