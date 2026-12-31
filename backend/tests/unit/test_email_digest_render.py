from datetime import UTC, date, datetime
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from types import SimpleNamespace

from app.domain.book_performance import BookPoint, BookPosition, build_book_report
from app.schemas.performance import PeriodPerformanceResponse, PerformanceResponse
from app.services import email_digest
from decimal import Decimal
import pytest

from app.schemas.analytics import (
    AssetClassAnalyticsResponse,
    HoldingAnalyticsResponse,
    PortfolioAnalyticsResponse,
    PortfolioDecisionResponse,
)
from app.schemas.rebalance import (
    ProjectedWeightResponse,
    RebalancePreviewResponse,
    RebalanceResultResponse,
    TradeSuggestionResponse,
)
from app.services.email_digest import build_anomaly_html, build_digest_html


def _holding() -> HoldingAnalyticsResponse:
    return HoldingAnalyticsResponse(
        holding_id="00000000-0000-0000-0000-000000000001",
        asset_class_id="00000000-0000-0000-0000-0000000000aa",
        symbol="SPY",
        name="标普 500",
        account_name="账户A",
        trade_currency="USD",
        quantity="3",
        current_price="100",
        current_fx_to_cny="7.26",
        price_status="valid",
        fx_status="valid",
        cost_trade_currency="270",
        market_value_trade_currency="300",
        unrealized_pnl_trade_currency="30",
        cost_cny="1944",
        market_value_cny="2160",
        unrealized_pnl="216",
        unrealized_return="0.111111111111",
    )


def _asset_class() -> AssetClassAnalyticsResponse:
    return AssetClassAnalyticsResponse(
        id="00000000-0000-0000-0000-0000000000aa",
        name="美股",
        target_weight="0.5",
        display_order=1,
        actual_weight="0.5",
        drift="0",
        cost_cny="1944",
        market_value_cny="2160",
        unrealized_pnl="216",
    )


def _analytics() -> PortfolioAnalyticsResponse:
    return PortfolioAnalyticsResponse(
        as_of=None,
        data_status="valid",
        has_stale_data=False,
        has_manual_data=False,
        tolerance="0.02",
        cost_cny="1944",
        market_value_cny="2160",
        unrealized_pnl="216",
        unrealized_return="0.111111111111",
        overseas_weight="1",
        decision=PortfolioDecisionResponse(
            status="rebalance",
            title="建议再平衡",
            reason="至少一个资产类别超出策略区间。",
            max_drift="0.05",
            primary_action="view_rebalance",
        ),
        asset_classes=[_asset_class()],
        holdings=[_holding()],
        data_inputs=[],
    )


def _result() -> RebalanceResultResponse:
    return RebalanceResultResponse(
        feasible=True,
        max_drift_before="0.05",
        max_drift_after="0.01",
        fx_required_cny="0",
        remaining_cny="0",
        remaining_usd="0",
        projected_weights=(
            ProjectedWeightResponse(
                asset_class_id="00000000-0000-0000-0000-0000000000aa",
                before="0.5",
                after="0.5",
                target="0.5",
            ),
        ),
        trades=(
            TradeSuggestionResponse(
                symbol="SPY",
                action="buy",
                quantity="0.1",
                amount_cny="72",
                amount_trade_currency="10",
                reason_code="UNDERWEIGHT_WITH_CASH",
                reason="当前低配，可直接使用同币种现金补足目标仓位。",
            ),
        ),
    )


def _rebalance() -> RebalancePreviewResponse:
    result = _result()
    return RebalancePreviewResponse(
        session_token="t",
        request_token="r",
        status="ok",
        data_status="valid",
        acknowledge_stale_data=True,
        refresh_attempted=False,
        result=result,
    )


def test_digest_html_contains_summary_holdings_and_trades() -> None:
    html = build_digest_html(
        analytics=_analytics(),
        rebalance=_rebalance(),
        local_date=date(2026, 8, 3),
    )

    assert "投资组合日报" in html
    assert "2026-08-03" in html
    assert "总市值" in html
    assert "美股" in html
    assert "SPY" in html
    assert "<b>SPY</b>" in html
    assert "标普 500</span>" in html
    assert ">原因</th>" not in html
    assert "当前低配，可直接使用同币种现金补足目标仓位。" not in html
    assert "建议再平衡" in html
    assert "买入" in html
    assert "72.00" in html
    assert "2,160.00" in html
    assert "216.00" in html
    assert "11.1%" in html
    assert "11.11%" not in html
    assert "50.0%" in html
    assert "+0.0 个百分点" in html
    assert "3 份" in html
    assert "100 USD" in html
    assert "账户A" not in html
    assert "本次测算无建议交易" not in html


def test_digest_trade_totals_are_separate_and_rounded_after_summing() -> None:
    trade = _result().trades[0]
    trades = (
        trade.model_copy(update={"amount_cny": "9007199254740993.005"}),
        trade.model_copy(update={"amount_cny": "0.005"}),
        trade.model_copy(update={"action": "sell", "amount_cny": "123.456"}),
    )
    result = _result().model_copy(update={"trades": trades})
    rebalance = _rebalance().model_copy(update={"result": result})

    html = build_digest_html(analytics=_analytics(), rebalance=rebalance, local_date=date(2026, 8, 3))

    assert "¥9,007,199,254,740,993.01" in html
    assert "预计卖出金额 ¥123.46" in html
    assert "按参考行情和汇率折算" not in html
    assert "再平衡建议基于当前默认约束计算" not in html


def test_digest_buy_only_trade_total_has_no_sell_total() -> None:
    html = build_digest_html(analytics=_analytics(), rebalance=_rebalance(), local_date=date(2026, 8, 3))

    assert "¥72.00" in html
    assert "预计卖出金额" not in html


def test_digest_sell_only_shows_zero_buys_and_sale_amount() -> None:
    trade = _result().trades[0].model_copy(update={"action": "sell", "amount_cny": "123.45"})
    result = _result().model_copy(update={"trades": (trade,)})
    rebalance = _rebalance().model_copy(update={"result": result})
    html = build_digest_html(analytics=_analytics(), rebalance=rebalance, local_date=date(2026, 8, 3))

    assert "¥0.00" in html
    assert "预计卖出金额 ¥123.45" in html


def test_digest_html_omits_optimizer_trade_reason_column() -> None:
    optimizer_reason = "该交易用于降低投资组合的最大配置偏离。"
    trade = _result().trades[0].model_copy(
        update={"reason_code": "REDUCE_MAX_DRIFT", "reason": optimizer_reason}
    )
    preview = _rebalance()
    preview = preview.model_copy(
        update={"result": preview.result.model_copy(update={"trades": (trade,)})}
    )

    html = build_digest_html(
        analytics=_analytics(),
        rebalance=preview,
        local_date=date(2026, 8, 3),
    )

    assert ">原因</th>" not in html
    assert optimizer_reason not in html
    assert "<b>SPY</b>" in html
    assert "标普 500</span>" in html


def test_digest_html_no_trades_shows_hold_copy() -> None:
    empty = _result().model_copy(update={"trades": ()})
    html = build_digest_html(
        analytics=_analytics(),
        rebalance=RebalancePreviewResponse(
            session_token="t",
            request_token="r",
            status="ok",
            data_status="valid",
            acknowledge_stale_data=True,
            refresh_attempted=False,
            result=empty,
        ),
        local_date=date(2026, 8, 3),
    )

    assert "本次测算无建议交易" in html
    assert "预计买入金额" not in html


def _render_trade_label(
    *, holding_symbol: str, holding_name: str, trade_symbol: str
) -> str:
    holding = _holding().model_copy(
        update={"symbol": holding_symbol, "name": holding_name}
    )
    analytics = _analytics().model_copy(update={"holdings": [holding]})
    trade = _result().trades[0].model_copy(update={"symbol": trade_symbol})
    result = _result().model_copy(update={"trades": (trade,)})
    rebalance = _rebalance().model_copy(update={"result": result})
    return build_digest_html(
        analytics=analytics,
        rebalance=rebalance,
        local_date=date(2026, 8, 26),
    )


def test_digest_html_shows_symbol_once_when_holding_name_matches() -> None:
    html = _render_trade_label(
        holding_symbol="QQQ",
        holding_name="QQQ",
        trade_symbol="QQQ",
    )

    assert "QQQ" in html
    assert "QQQ（QQQ）" not in html


def test_digest_html_falls_back_to_symbol_when_trade_has_no_holding() -> None:
    html = _render_trade_label(
        holding_symbol="SPY",
        holding_name="标普 500",
        trade_symbol="159209",
    )

    assert "159209" in html
    assert "标普 500（159209）" not in html


def test_digest_html_falls_back_when_one_symbol_has_different_names() -> None:
    first = _holding().model_copy(update={"symbol": "159209", "name": "名称 A"})
    second = _holding().model_copy(
        update={
            "holding_id": "00000000-0000-0000-0000-000000000002",
            "symbol": "159209",
            "name": "名称 B",
        }
    )
    analytics = _analytics().model_copy(update={"holdings": [first, second]})
    trade = _result().trades[0].model_copy(update={"symbol": "159209"})
    result = _result().model_copy(update={"trades": (trade,)})
    rebalance = _rebalance().model_copy(update={"result": result})

    html = build_digest_html(
        analytics=analytics,
        rebalance=rebalance,
        local_date=date(2026, 8, 26),
    )

    assert "159209" in html
    assert "名称 A（159209）" not in html
    assert "名称 B（159209）" not in html


def test_digest_html_escapes_the_complete_trade_label() -> None:
    html = _render_trade_label(
        holding_symbol="159209",
        holding_name="成长<&",
        trade_symbol="159209",
    )

    assert "成长&lt;&amp;</span>" in html
    assert "成长<&（159209）" not in html


def test_digest_html_escapes_asset_class_names() -> None:
    asset_class = _asset_class().model_copy(update={"name": "A&B <ETF>"})
    analytics = _analytics().model_copy(update={"asset_classes": [asset_class]})

    html = build_digest_html(
        analytics=analytics,
        rebalance=None,
        local_date=date(2026, 8, 3),
    )

    assert "A&amp;B &lt;ETF&gt;" in html
    assert "A&B <ETF>" not in html
    assert "再平衡建议暂不可用" in html


def test_digest_html_stale_banner() -> None:
    analytics = _analytics().model_copy(update={"has_stale_data": True})

    html = build_digest_html(
        analytics=analytics,
        rebalance=None,
        local_date=date(2026, 8, 3),
    )

    assert "部分行情数据可能过期" in html


def test_digest_html_shows_data_time_in_shanghai() -> None:
    analytics = _analytics().model_copy(
        update={"as_of": datetime(2026, 8, 3, 16, 0, tzinfo=UTC)}
    )

    html = build_digest_html(
        analytics=analytics,
        rebalance=None,
        local_date=date(2026, 8, 3),
    )

    assert "2026-08-04 00:00:00" in html
    assert "16:00:00 UTC" not in html


def test_anomaly_html_lists_items_without_analysis() -> None:
    html = build_anomaly_html(
        items=[
            {
                "holding_id": "00000000-0000-0000-0000-000000000001",
                "symbol": "SPY",
                "input": "price",
                "key": "price:SPY",
                "status": "failed",
                "value": None,
                "market_time": None,
                "source": "yahoo",
                "error_summary": "provider_request_failed: hidden",
            }
        ],
        local_date=date(2026, 8, 3),
    )

    assert "数据异常" in html
    assert "SPY" in html
    assert "price" in html
    assert "总市值" not in html


def test_digest_layout_preserves_fractional_shares_and_escaped_identity() -> None:
    holding = _holding().model_copy(update={
        "name": '<ETF & "growth">', "symbol": "<SPY>",
        "quantity": "1.23000001", "current_price": "0.001061",
    })
    analytics = _analytics().model_copy(update={"holdings": [holding]})
    html = build_digest_html(analytics=analytics, rebalance=None, local_date=date(2026, 8, 3))
    assert "1.23000001 份" in html
    assert "0.001061 USD" in html
    assert "&lt;SPY&gt;" in html
    assert "&lt;ETF &amp; &quot;growth&quot;&gt;" in html
    assert '<ETF & "growth">' not in html
    assert "max-width:600px" in html
    assert 'align="right"' in html
    assert html.index("本次再平衡建议") < html.index("资产配置") < html.index("持仓盈亏")


def test_digest_shows_contribution_shortfall_without_trades() -> None:
    result = _result().model_copy(update={
        "trades": (), "minimum_contribution_cny": "10000",
        "net_contribution_cny": "0", "contribution_shortfall_cny": "10000",
        "optimization_certified": False,
    })
    html = build_digest_html(
        analytics=_analytics(), rebalance=_rebalance().model_copy(update={"result": result}),
        local_date=date(2026, 8, 3),
    )
    assert "最低净投入 ¥10,000.00" in html
    assert "预计净投入 ¥0.00" in html
    assert "尚差 ¥10,000.00" in html
    assert "尚未确认最优性" in html
    assert "本次测算无建议交易" in html


def test_digest_public_link_uses_configured_http_url(monkeypatch) -> None:
    from app.core.config import Settings
    settings = Settings(public_url="https://portfolio.example/path?x=1&y=2")
    monkeypatch.setattr("app.services.email_digest.get_settings", lambda: settings)
    html = build_digest_html(analytics=_analytics(), rebalance=None, local_date=date(2026, 8, 3))
    assert 'href="https://portfolio.example/path?x=1&amp;y=2"' in html
    assert "打开组合校准台" in html

def _day(*, gap=False, quality=None):
    d = date(2026, 12, 30)
    opening = date(2026, 12, 27) if gap else date(2026, 12, 29)
    before = BookPoint(opening, (
        BookPosition("a", "510300", "沪深300", Decimal("-100"), Decimal("1000")),
        BookPosition("b", "VOO", "标普500", Decimal("30"), Decimal("2000")),
        BookPosition("sold", "OLD", "<旧标的>", Decimal("-5"), Decimal("200")),
    ))
    current = BookPoint(d, (
        BookPosition("a", "510300", "沪深300", Decimal("-112.25"), Decimal("1000")),
        BookPosition("b", "VOO", "标普500", Decimal("50.50"), Decimal("2000")),
    ), quality=quality)
    return build_book_report([before, current], opening, d, d, require_end=True)


def test_daily_contributions_precede_rebalance_and_reconcile():
    report = _day()
    row = PeriodPerformanceResponse.model_validate(report.days[0])
    html = build_digest_html(
        analytics=_analytics(), rebalance=None, local_date=date(2026, 12, 30),
        daily_pnl=row,
    )
    section = html[html.index("昨日盈亏"):html.index("本次再平衡建议")]
    assert "标的" in section and "盈亏 ¥" in section
    assert "<b>510300</b>" in section and "-12.25" in section
    assert "<b>VOO</b>" in section and "+20.50" in section
    assert "&lt;旧标的&gt;" in section and "+5.00" in section
    assert "<旧标的>" not in section
    assert "合计" in section and "+13.25" in section
    assert "#b64435" in section and "#2e7458" in section
    assert "2026-12-30" in section
    assert section.index("VOO") < section.index("510300")


def test_daily_contributions_mark_gap_and_exclude_stale_estimates():
    d=date(2026,12,30)
    gap=PeriodPerformanceResponse.model_validate(_day(gap=True).days[0])
    stale=PeriodPerformanceResponse.model_validate(_day(quality="snapshot_stale").days[0])
    html=build_digest_html(analytics=_analytics(),rebalance=None,local_date=d,daily_pnl=gap)
    section=html[html.index("昨日盈亏"):html.index("本次再平衡建议")]
    assert "跨日变化" in section and "+13.25" in section
    assert "2026-12-28" in section and "2026-12-30" in section
    html=build_digest_html(analytics=_analytics(),rebalance=None,local_date=d,daily_pnl=stale)
    section=html[html.index("昨日盈亏"):html.index("本次再平衡建议")]
    assert "过期快照已排除" in section
    assert "+13.25" not in section and "<b>510300</b>" not in section


def test_daily_contributions_missing_are_not_zero():
    d = date(2026, 12, 30)
    row = PeriodPerformanceResponse(
        date_from=d, date_to=d, coverage_from=None, coverage_to=None, pnl=None,
        return_rate=None, complete=False, reason="snapshot_missing", contributions=[],
    )
    for day in [None, row]:
        html = build_digest_html(analytics=_analytics(), rebalance=None, local_date=d, daily_pnl=day)
        section = html[html.index("昨日盈亏"):html.index("本次再平衡建议")]
        assert "—" in section and "数据" in section
        assert "+0.00" not in section


@pytest.mark.asyncio
async def test_digest_uses_previous_weekday_from_shared_performance(monkeypatch):
    d = date(2027, 1, 2)  # Saturday morning
    target = date(2027, 1, 1)  # Friday; weekday-only convention
    report = PerformanceResponse.from_report(_day(), date(2026, 12, 29), d)
    report.days[0] = report.days[0].model_copy(update={"date_from": target, "date_to": target})
    @asynccontextmanager
    async def savepoint():
        yield
    session = SimpleNamespace(begin_nested=savepoint)
    performance = AsyncMock(return_value=report)
    send = AsyncMock()
    monkeypatch.setattr(email_digest, "get_performance", performance)
    monkeypatch.setattr(email_digest, "get_portfolio_analytics", AsyncMock(return_value=_analytics()))
    monkeypatch.setattr(email_digest, "preview_rebalance_with_defaults", AsyncMock(return_value=None))
    monkeypatch.setattr(email_digest, "send_email", send)
    assert await email_digest._run_digest(session, object(), d) == "sent"
    performance.assert_awaited_once_with(session, from_date=target, to_date=target, allow_provisional=False)
    assert target.isoformat() in send.await_args.kwargs["html"]
    assert "+13.25" in send.await_args.kwargs["html"]


@pytest.mark.asyncio
async def test_digest_still_sends_when_optional_performance_fails(monkeypatch):
    d = date(2026, 12, 30)
    @asynccontextmanager
    async def savepoint():
        yield
    session = SimpleNamespace(begin_nested=savepoint)
    send = AsyncMock()
    monkeypatch.setattr(email_digest, "get_performance", AsyncMock(side_effect=RuntimeError("test")))
    monkeypatch.setattr(email_digest, "get_portfolio_analytics", AsyncMock(return_value=_analytics()))
    monkeypatch.setattr(email_digest, "preview_rebalance_with_defaults", AsyncMock(return_value=None))
    monkeypatch.setattr(email_digest, "send_email", send)
    assert await email_digest._run_digest(session, object(), d) == "sent"
    html = send.await_args.kwargs["html"]
    assert "昨日盈亏" in html and "本次再平衡建议" in html
    assert "数据暂不可用" in html
