from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
from html import escape
import logging
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import SessionFactory
from app.schemas.analytics import PortfolioAnalyticsResponse
from app.schemas.email_settings import EmailDigestTriggerResult
from app.schemas.rebalance import RebalancePreviewResponse
from app.services.analytics import get_portfolio_analytics
from app.services.email_sender import send_email
from app.services.email_settings import load_email_config
from app.services.errors import ServiceError
from app.services.market_data import refresh_all_required_data
from app.services.rebalancing import preview_rebalance_with_defaults
from app.services.snapshots import create_daily_snapshot_if_complete
from app.services.valuation_strategy import read_strategy, strategy_setting, strategy_view

logger = logging.getLogger(__name__)


def _esc(value: object) -> str:
    return escape(str(value))


def _money(value: object) -> str:
    return f"{Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"


def _signed_money(value: object) -> str:
    return f"{Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):+,.2f}"


def _percent(value: object) -> str:
    return f"{Decimal(str(value)) * 100:.1f}%"


def _data_time(value: datetime | None) -> str:
    if value is None:
        return "-"
    local = value.astimezone(ZoneInfo(get_settings().timezone))
    return local.strftime("%Y-%m-%d %H:%M:%S %Z")


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(
        f"<th style=\"padding:6px 10px;border-bottom:1px solid #ddd;text-align:left;font-size:12px;\">{_esc(header)}</th>"
        for header in headers
    )
    body = "".join(
        "<tr>"
        + "".join(
            f"<td style=\"padding:6px 10px;border-bottom:1px solid #eee;font-size:12px;\">{cell}</td>"
            for cell in row
        )
        + "</tr>"
        for row in rows
    )
    return f"<table style=\"border-collapse:collapse;width:100%;\"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _digest_section(title: str, content: str) -> str:
    return (
        '<tr><td style="padding:26px 24px;border-top:1px solid #e2e8e3;">'
        f'<h2 style="font-size:17px;margin:0 0 18px;color:#18221d;">{_esc(title)}</h2>'
        f'{content}</td></tr>'
    )


def _digest_table(headers: list[str], rows: list[list[str]]) -> str:
    head = []
    for index, header in enumerate(headers):
        align = "left" if index == 0 else "right"
        head.append(
            f'<th scope="col" align="{align}" style="padding:10px 6px;font-size:12px;'
            'font-weight:500;color:#67746b;border-bottom:1px solid #dbe3dc;">'
            f'{_esc(header)}</th>'
        )
    body = []
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            align = "left" if index == 0 else "right"
            cells.append(
                f'<td align="{align}" style="padding:14px 6px;font-size:14px;'
                'line-height:1.5;vertical-align:top;overflow-wrap:anywhere;'
                f'border-bottom:1px solid #edf0ed;font-variant-numeric:tabular-nums;">{cell}</td>'
            )
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">'
        f'<thead><tr>{"".join(head)}</tr></thead><tbody>{"".join(body)}</tbody></table>'
    )


def _exact_decimal(value: object) -> str:
    # String formatting preserves fractional shares and source price precision.
    text = format(Decimal(str(value)), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _pnl_color(value: object) -> str:
    amount = Decimal(str(value))
    if amount > 0:
        return "#b64435"
    if amount < 0:
        return "#2e7458"
    return "#18221d"


def _holding_identity(symbol: str, name: str | None) -> str:
    label = f'<b>{_esc(symbol)}</b>'
    if name and name != symbol:
        label += f'<br><span style="font-size:12px;color:#728076;">{_esc(name)}</span>'
    return label


def build_digest_html(
    *,
    analytics: PortfolioAnalyticsResponse,
    rebalance: RebalancePreviewResponse | None,
    local_date: date,
    strategy: dict | None = None,
) -> str:
    warning = ""
    if analytics.has_stale_data:
        warning = (
            '<p style="margin:16px 0 0;font-size:12px;color:#926d19;">'
            '部分行情数据可能过期，采用最近可用值。</p>'
        )
    pnl_color = _pnl_color(analytics.unrealized_pnl)
    summary = f'''<tr><td style="padding:28px 24px;background:#f0f5f0;">
      <p style="margin:0 0 10px;color:#637167;font-size:13px;">核心资产池总市值 · 人民币</p>
      <p style="margin:0 0 24px;font-size:36px;line-height:1.15;font-weight:700;letter-spacing:-1px;color:#18221d;">¥{_money(analytics.market_value_cny)}</p>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
        <td width="60%"><p style="margin:0 0 6px;color:#637167;font-size:12px;">浮动盈亏</p><strong style="font-size:23px;color:{pnl_color};">{_signed_money(analytics.unrealized_pnl)}</strong></td>
        <td><p style="margin:0 0 6px;color:#637167;font-size:12px;">盈亏率</p><strong style="font-size:23px;color:{pnl_color};">{_percent(analytics.unrealized_return)}</strong></td>
      </tr></table>
      <p style="margin:22px 0 0;font-size:13px;color:#465a4b;line-height:1.6;">{_esc(analytics.decision.title)} · 允许偏离 ±{_exact_decimal(Decimal(analytics.tolerance) * 100)} 个百分点</p>
    </td></tr>'''

    names_by_symbol: dict[str, set[str]] = {}
    for holding in analytics.holdings:
        names_by_symbol.setdefault(holding.symbol, set()).add(holding.name)
    holding_names = {
        symbol: next(iter(names))
        for symbol, names in names_by_symbol.items()
        if len(names) == 1
    }
    if rebalance is None:
        rebalance_html = '<p style="font-size:14px;">再平衡建议暂不可用。</p>'
    else:
        result = rebalance.result
        rebalance_html = ""
        if result.trades:
            with localcontext() as context:
                context.prec = 60
                buy_total = sum(
                    (Decimal(trade.amount_cny) for trade in result.trades if trade.action == "buy"),
                    Decimal("0"),
                )
                sell_total = sum(
                    (Decimal(trade.amount_cny) for trade in result.trades if trade.action == "sell"),
                    Decimal("0"),
                )
            rebalance_html = (
                '<div style="padding:18px;background:#eef3f8;margin-bottom:16px;">'
                '<p style="margin:0 0 6px;font-size:12px;color:#50677e;">预计买入金额</p>'
                f'<strong style="font-size:28px;color:#2f5da8;">¥{_money(buy_total)}</strong>'
            )
            if any(trade.action == "sell" for trade in result.trades):
                rebalance_html += (
                    '<p style="font-size:13px;margin:12px 0 0;">'
                    f'预计卖出金额 ¥{_money(sell_total)}</p>'
                )
        if Decimal(result.minimum_contribution_cny) > 0:
            progress = (
                f'尚差 ¥{_money(result.contribution_shortfall_cny)}'
                if Decimal(result.contribution_shortfall_cny) > 0 else '已达下限'
            )
            rebalance_html += (
                '<p style="margin:14px 0;font-size:13px;line-height:1.7;">'
                f'最低净投入 ¥{_money(result.minimum_contribution_cny)}<br>'
                f'预计净投入 ¥{_money(result.net_contribution_cny)} · {progress}'
                + ('' if result.optimization_certified else ' · 尚未确认最优性')
                + '</p>'
            )
        if result.trades:
            rebalance_html += '</div>'
            trade_rows = []
            for trade in result.trades:
                action = "买入" if trade.action == "buy" else "卖出"
                color = "#2f5da8" if trade.action == "buy" else "#926d19"
                trade_rows.append([
                    _holding_identity(trade.symbol, holding_names.get(trade.symbol)),
                    f'<span style="color:{color};font-weight:600;">{action}</span><br>{_exact_decimal(trade.quantity)}',
                    _money(trade.amount_cny),
                ])
            rebalance_html += _digest_table(["标的", "动作 / 份额", "参考金额 ¥"], trade_rows)
        else:
            rebalance_html += '<p style="font-size:14px;">本次测算无建议交易。</p>'

    allocation = []
    for item in analytics.asset_classes:
        actual = Decimal(item.actual_weight) * 100
        drift = Decimal(item.drift) * 100
        width = min(Decimal("100"), max(Decimal("0"), actual))
        color = "#b68622" if abs(Decimal(item.drift)) > Decimal(analytics.tolerance) else "#2e7458"
        # A real width on the background avoids expanding a zero-width bar in mail clients.
        bar = (
            f'<td width="{width:f}%" style="height:7px;background:#2f5da8;font-size:0;">&nbsp;</td>'
            if width > 0 else ""
        )
        if width < 100:
            bar += f'<td width="{100 - width:f}%" style="height:7px;background:#e8ede8;font-size:0;">&nbsp;</td>'
        allocation.append(f'''<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:18px;">
          <tr><td style="font-size:14px;font-weight:600;">{_esc(item.name)}</td><td align="right" style="font-size:13px;color:{color};">{drift:+.1f} 个百分点</td></tr>
          <tr><td colspan="2" style="padding:9px 0;"><table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="table-layout:fixed;"><tr>{bar}</tr></table></td></tr>
          <tr><td colspan="2" style="font-size:12px;color:#728076;">实际 {_percent(item.actual_weight)} · 目标 {_percent(item.target_weight)}</td></tr>
        </table>''')

    holding_rows = []
    for holding in analytics.holdings:
        color = _pnl_color(holding.unrealized_pnl)
        holding_rows.append([
            _holding_identity(holding.symbol, holding.name),
            f'{_exact_decimal(holding.quantity)} 份<br>'
            f'<span style="font-size:12px;color:#728076;">{_exact_decimal(holding.current_price)} {_esc(holding.trade_currency)}</span>',
            f'<span style="color:{color};">{_signed_money(holding.unrealized_pnl)}</span><br>'
            f'<span style="font-size:12px;color:{color};">{_percent(holding.unrealized_return)}</span>',
        ])
    holdings_html = (
        _digest_table(["标的", "持仓 / 现价", "浮动盈亏 ¥"], holding_rows)
        if holding_rows else '<p style="font-size:14px;">暂无持仓。</p>'
    )
    strategy_section = ""
    if strategy is not None:
        state = strategy["state"]
        trade = strategy["trade"]
        signal = state.signal
        valuation = (
            f'十年 PE 分位 {_exact_decimal(signal.percentile)}% · {_esc(signal.observation_date)} · {_esc(signal.source)}'
            if signal else '尚未登记月末估值'
        )
        if not strategy["signal_current"]:
            action = f'等待 {_esc(strategy["completed_month"])} 月末估值'
        elif strategy["csi_holdings_value"] is None:
            action = '等待有效行情'
        elif trade and Decimal(trade["quantity"]) > 0:
            direction = "买入" if trade["action"] == "buy" else "卖出"
            action = f'P{trade["tier"]} 档 · 建议{direction} {_exact_decimal(trade["quantity"])} 份 · 约 ¥{_money(trade["amount"])}'
        else:
            action = '本期无买卖建议'
        strategy_section = _digest_section("沪深 300 估值策略", (
            f'<p>{valuation}</p><p><strong>{action}</strong></p>'
            f'<p>沪深 300 可用 ¥{_money(state.csi_cash)} · 待到期 ¥{_money(state.csi_repo)}</p>'
            f'<p>其余资产可用 ¥{_money(state.rebalance_cny)} · USD {_money(state.rebalance_usd)}</p>'
        ))
    footer = ""
    public_url = get_settings().public_url
    if public_url:
        footer = (
            '<tr><td style="padding:22px 24px;border-top:1px solid #e2e8e3;">'
            f'<a href="{_esc(public_url)}" style="display:inline-block;background:#233d30;color:#ffffff;'
            'text-decoration:none;padding:12px 20px;font-size:14px;">打开组合校准台 ↗</a></td></tr>'
        )
    return f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;padding:24px 8px;background:#f3f5f3;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',Arial,sans-serif;color:#18221d;">
<table role="presentation" align="center" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #e0e6e0;">
  <tr><td style="padding:24px;"><h1 style="margin:0;font-size:21px;font-weight:700;">投资组合日报</h1>
    <p style="margin:8px 0 0;font-size:12px;color:#728076;">{_esc(local_date.isoformat())} · 行情截至 {_esc(_data_time(analytics.as_of))}</p>{warning}
  </td></tr>
  {summary}
  {strategy_section}
  {_digest_section("其余资产再平衡" if strategy else "本次再平衡建议", rebalance_html)}
  {_digest_section("资产配置", "".join(allocation))}
  {_digest_section("持仓盈亏", holdings_html)}
  {footer}
</table></body></html>'''


def build_anomaly_html(*, items: list[dict[str, object]], local_date: date) -> str:
    rows = [
        [
            _esc(item.get("symbol", "-")),
            _esc(item.get("input", "-")),
            _esc(item.get("key", "-")),
            _esc(item.get("status", "-")),
            _esc(item.get("source", "-") or "-"),
            _esc(item.get("error_summary", "-") or "-"),
        ]
        for item in items
    ]
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<body style="margin:0;padding:20px;background:#f5f5f5;font-family:'Microsoft YaHei',sans-serif;">
  <div style="max-width:760px;margin:0 auto;background:#ffffff;padding:24px;border:1px solid #e5e5e5;">
    <h1 style="margin:0 0 4px;font-size:20px;">投资组合日报（数据异常）</h1>
    <p style="margin:0 0 16px;color:#666;font-size:12px;">{_esc(local_date.isoformat())}</p>
    <p style="font-size:13px;">部分必要行情或汇率数据不完整，本次未生成盈亏分析与再平衡建议。请到「数据源」页面检查以下异常项：</p>
    {_table(["标的", "类型", "数据项", "状态", "来源", "错误摘要"], rows)}
  </div>
</body>
</html>"""


def _is_digest_send_day(local_date: date) -> bool:
    # Send the previous weekday's market data on Tuesday through Saturday.
    return 1 <= local_date.weekday() <= 5


async def send_daily_digest_if_configured(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> None:
    config = await load_email_config(session)
    if config is None:
        return
    local_now = now or datetime.now(UTC)
    local_date = local_now.astimezone(ZoneInfo(get_settings().timezone)).date()
    if not _is_digest_send_day(local_date):
        return
    await _run_digest(session, config, local_date)


async def _run_digest(session: AsyncSession, config, local_date: date) -> str:
    try:
        analytics = await get_portfolio_analytics(session)
    except ServiceError as exc:
        if exc.code == "PORTFOLIO_DATA_INCOMPLETE":
            await send_email(
                config,
                subject=f"投资组合日报 {local_date.isoformat()}（数据异常）",
                html=build_anomaly_html(items=exc.extra["items"], local_date=local_date),
            )
            return "anomaly_sent"
        raise
    if analytics.data_status == "setup" or not analytics.holdings:
        return "skipped_empty"

    rebalance: RebalancePreviewResponse | None = None
    try:
        rebalance = await preview_rebalance_with_defaults(session)
    except ServiceError:
        rebalance = None
    strategy = None
    state = read_strategy(await strategy_setting(session))
    if state is not None:
        try:
            strategy = await strategy_view(session, state)
        except ServiceError:
            pass
    await send_email(
        config,
        subject=f"投资组合日报 {local_date.isoformat()}",
        html=build_digest_html(
            analytics=analytics,
            rebalance=rebalance,
            local_date=local_date,
            strategy=strategy,
        ),
    )
    return "sent"


async def trigger_manual_digest(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> EmailDigestTriggerResult:
    config = await load_email_config(session)
    if config is None:
        return EmailDigestTriggerResult(status="not_configured", sent_at=None)
    local_now = now or datetime.now(UTC)
    local_date = local_now.astimezone(ZoneInfo(get_settings().timezone)).date()
    status = await _run_digest(session, config, local_date)
    sent_at = datetime.now(UTC) if status in {"sent", "anomaly_sent"} else None
    return EmailDigestTriggerResult(status=status, sent_at=sent_at)


async def run_manual_digest(*, now: datetime | None = None) -> EmailDigestTriggerResult:
    async with SessionFactory() as session:
        async with session.begin():
            await refresh_all_required_data(session)
    try:
        async with SessionFactory() as session:
            async with session.begin():
                await create_daily_snapshot_if_complete(session)
    except Exception:
        logger.exception("Daily snapshot creation failed before manual email digest")
    async with SessionFactory() as session:
        async with session.begin():
            return await trigger_manual_digest(session, now=now)
