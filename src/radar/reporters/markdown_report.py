from __future__ import annotations
import datetime
import os
from pathlib import Path
from typing import Optional
from radar.schemas import MarketScreenerResult, PortfolioSummary, StockReportRecord


def render_markdown_report(
    records: list[StockReportRecord],
    generated_at: str,
    model_id: str,
    elapsed_sec: float,
    screener: Optional[MarketScreenerResult] = None,
    portfolio: Optional[PortfolioSummary] = None,
) -> str:
    trade_dates = [r.tech.date for r in records if r.tech is not None]
    trade_date = max(trade_dates) if trade_dates else datetime.date.today().strftime("%Y-%m-%d")

    lines: list[str] = [
        f"# 台股本地 AI 雷達量化投研日報 ({trade_date})",
        "",
        f"- 產出時間：`{generated_at}` ｜ 推論引擎：`{model_id}` ｜ 總耗時：`{elapsed_sec:.1f}s`",
        "",
        "## 一、自選股總覽表",
        "",
        "| 代號 | 名稱 | 市場 | 收盤 | 漲跌 | 綜合分 | 風險 | 5日外資(張) | 5日投信(張) | 上方套牢 | 最終建議 | 風報比 | 驗證狀態 |",
        "|---|---|---|---:|---:|---:|---|---:|---:|---:|---|---:|---|",
    ]

    for r in records:
        if not r.tech or not r.factors or not r.risk:
            lines.append(f"| {r.item.code} | {r.item.name} | {r.item.market} | - | - | - | high | - | - | - | 阻斷 | - | DataGate 攔截 |")
            continue
        f5 = f"{r.chips.foreign_5d_lots:+d}" if r.chips else "-"
        t5 = f"{r.chips.trust_5d_lots:+d}" if r.chips else "-"
        ov = f"{r.factors.overhead_supply_pct:.0f}%" if r.factors.overhead_supply_pct is not None else "-"
        act = r.signal_gate.final_action if r.signal_gate else "觀望"
        rr = f"{r.signal_gate.computed_rr:.2f}x" if (r.signal_gate and r.signal_gate.computed_rr is not None) else "-"
        mode = "Strata 通過" if r.ai_mode == "strata_verified" else "規則降級"
        lines.append(
            f"| {r.item.code} | {r.item.name} | {r.item.market} | {r.tech.close:.2f} | {r.tech.pct_change:+.2f}% | "
            f"{r.risk.adjusted_score:.1f} | {r.risk.risk_level} | {f5} | {t5} | {ov} | **{act}** | {rr} | {mode} |"
        )

    if screener and (screener.add_picks or screener.hold_picks):
        lines.extend([
            "",
            f"## 二、全市場趨勢績優股初篩（掃描 {screener.universe_scanned} 檔，排除紅旗 {screener.red_flag_excluded} 檔）",
            "",
            "| 建議 | 代號 | 名稱 | 產業別 | 收盤 | 漲跌 | PE | 殖利率 | 月營收YoY | 5日外/投(張) | 評分 | 核心理由 |",
            "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for p in (screener.add_picks + screener.hold_picks):
            pe_s = f"{p.pe_ratio:.1f}" if p.pe_ratio is not None else "-"
            dy_s = f"{p.dividend_yield_pct:.1f}%" if p.dividend_yield_pct is not None else "-"
            yoy_s = f"{p.rev_yoy_pct:+.1f}%" if p.rev_yoy_pct is not None else "-"
            lines.append(
                f"| **{p.recommendation}** | {p.code}.{p.market} | {p.name} | {p.industry} | {p.close:.2f} | {p.pct_change:+.2f}% | "
                f"{pe_s} | {dy_s} | {yoy_s} | {p.foreign_5d_lots:+d}/{p.trust_5d_lots:+d} | {p.score:.1f} | {'；'.join(p.reasons)} |"
            )

    if portfolio and portfolio.rows:
        roi_s = f"{portfolio.total_net_roi_pct:+.2f}%" if portfolio.total_net_roi_pct is not None else "-"
        lines.extend([
            "",
            "## 三、持股成本與即時淨損益帳本",
            "",
            f"- 總投入成本：`NT$ {portfolio.total_cost:,}` ｜ 目前總市值：`NT$ {portfolio.total_market_value:,}` ｜ 預估賣出費用+稅：`NT$ {portfolio.total_est_sell_fees + portfolio.total_est_sell_tax:,}` ｜ 未實現淨損益：**`NT$ {portfolio.total_unrealized_net_pnl:+,}` ({roi_s})**",
            "",
            "| 購入日 | 標的 | 股數 | 買價 | 買進手續費 | 現價 | 賣出手續費 | 證交稅 | 兩平價 | 淨損益 | 淨報酬% |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for row in portfolio.rows:
            cp = f"{row.current_price:.2f}" if row.current_price is not None else "-"
            sf = f"{row.est_sell_fee:,}" if row.est_sell_fee is not None else "-"
            st = f"{row.est_sell_tax:,}" if row.est_sell_tax is not None else "-"
            pnl = f"{row.unrealized_net_pnl:+,}" if row.unrealized_net_pnl is not None else "-"
            r_pct = f"{row.net_roi_pct:+.2f}%" if row.net_roi_pct is not None else "-"
            lines.append(
                f"| {row.lot.buy_date} | {row.lot.name} ({row.lot.code}) | {row.lot.shares:,} | {row.lot.buy_price:.2f} | "
                f"{row.buy_fee_used:,} | {cp} | {sf} | {st} | {row.breakeven_price:.2f} | **{pnl}** | {r_pct} |"
            )

    lines.extend(["", "## 四、自選股深度分析", ""])

    for r in records:
        lines.append(f"### {r.item.name} ({r.item.code}.{r.item.market})")
        if not r.tech or not r.factors or not r.risk:
            lines.append(f"- **DataGate 阻斷**：{'; '.join(r.data_gate.blocking_errors)}")
            lines.append("")
            continue

        act = r.signal_gate.final_action if r.signal_gate else "觀望"
        conf = r.ai_draft.confidence if r.ai_draft else "中"
        buy_lo = r.ai_draft.buy_low if (r.ai_draft and r.ai_draft.buy_low) else r.factors.ref_buy_low
        buy_hi = r.ai_draft.buy_high if (r.ai_draft and r.ai_draft.buy_high) else r.factors.ref_buy_high
        sl = r.ai_draft.stop_loss if r.ai_draft else r.factors.ref_stop_loss
        tp = r.ai_draft.target_price if r.ai_draft else r.factors.ref_target_price
        rr = r.signal_gate.computed_rr if r.signal_gate else None

        lines.append(
            f"- **操作建議**：`{act}`（信心度：{conf}）｜ **風險等級**：`{r.risk.risk_level}`（扣分 -{r.risk.risk_penalty}，調整後綜合分 **{r.risk.adjusted_score:.1f} / 100**）"
        )
        if r.signal_gate and r.signal_gate.override_reason:
            lines.append(f"- **守門員強制覆寫**：{r.signal_gate.override_reason}")
        if r.risk.red_flags:
            lines.append(f"- **排雷紅旗警示**：{'; '.join(r.risk.red_flags)}")

        lines.append(
            f"- **關鍵價位**：分批買進區間 `{buy_lo} ~ {buy_hi}` ｜ 防守停損 `{sl}` ｜ 目標價 `{tp}` ｜ 複算風報比 `{f'{rr:.2f}x' if rr else '-'}`"
        )
        lines.append(
            f"- **技術與波動**：收盤 `{r.tech.close}` ({r.tech.pct_change:+.2f}%) ｜ MA20 `{r.tech.ma20}` / MA60 `{r.tech.ma60 or '樣本不足'}` ｜ "
            f"KD `({r.tech.kd_k}/{r.tech.kd_d})` ｜ RSI `{r.tech.rsi14}` ｜ 20日回撤 `{r.factors.max_drawdown_20d_pct}%` ｜ 上方套牢 `{r.factors.overhead_supply_pct}%`"
        )
        if r.valuation:
            q_str = ", ".join(f"{q.period}:{q.eps}" for q in r.valuation.quarterly_history[:4] if q.eps is not None) or "-"
            lines.append(
                f"- **估值與季報**：PE `{r.valuation.pe_ratio or '-'}` ｜ PB `{r.valuation.pb_ratio or '-'}` ｜ 殖利率 `{r.valuation.dividend_yield_pct or '-'}%` ｜ "
                f"近四季 EPS `{r.valuation.trailing_eps or '-'}` ｜ 近期單季 EPS `[{q_str}]`"
            )
        if r.revenue:
            lines.append(
                f"- **最新月營收 ({r.revenue.year_month})**：年增 YoY `{r.revenue.yoy_pct}%` ｜ 月增 MoM `{r.revenue.mom_pct}%` ｜ 累計 YoY `{r.revenue.cum_yoy_pct}%`"
            )
        if r.chips:
            _fs = r.chips.foreign_streak_days
            _ts = r.chips.trust_streak_days
            _fs_s = f"外資連買{_fs}日" if _fs > 0 else (f"外資連賣{abs(_fs)}日" if _fs < 0 else "外資連0日")
            _ts_s = f"投信連買{_ts}日" if _ts > 0 else (f"投信連賣{abs(_ts)}日" if _ts < 0 else "投信連0日")
            lines.append(
                f"- **三大法人 ({r.chips.days_collected}日截至 {r.chips.latest_date})**：1日合計 `{r.chips.total_1d_lots:+d}`張（外資 `{r.chips.foreign_1d_lots:+d}` / 投信 `{r.chips.trust_1d_lots:+d}` / 自營 `{r.chips.dealer_1d_lots:+d}`）｜ "
                f"5日外資 `{r.chips.foreign_5d_lots:+d}`張（`{_fs_s}`）｜ 5日投信 `{r.chips.trust_5d_lots:+d}`張（`{_ts_s}`）"
            )
        tm_mc = (r.time_machine or {}).get("mc") if isinstance(r.time_machine, dict) else None
        if isinstance(tm_mc, dict) and tm_mc.get("available"):
            lines.append(
                f"- **萬次模擬（10,000次歷史重抽樣 · {tm_mc.get('horizon_days', 10)}日）**："
                f"萬次先觸目標 `{tm_mc.get('p_target_pct', 0)}%` ｜ 萬次先觸停損 `{tm_mc.get('p_stop_pct', 0)}%` ｜ "
                f"萬次收紅勝率 `{tm_mc.get('p_green_pct', 0)}%` ｜ 萬次平均期望 `{tm_mc.get('avg_R', 0):+.3f}R` ｜ "
                f"萬次中位價 `{tm_mc.get('median_close', 0)}`（P5 `{tm_mc.get('p5_close', 0)}` ~ P95 `{tm_mc.get('p95_close', 0)}`）｜ "
                f"**{tm_mc.get('verdict_short', '')}**"
            )

        if r.ai_draft:
            if r.ai_draft.thesis:
                lines.append(f"- **核心論點**：{r.ai_draft.thesis}")
            lines.append(f"- **綜合解讀**：{r.ai_draft.rationale}")
            if r.ai_draft.catalysts:
                lines.append(f"- **潛在催化**：{'、'.join(r.ai_draft.catalysts)}")
            if r.ai_draft.watch_items:
                lines.append(f"- **後續追蹤**：{'、'.join(r.ai_draft.watch_items)}")
            if r.ai_draft.invalidators:
                lines.append(f"- **推翻條件**：{'、'.join(r.ai_draft.invalidators)}")
            if r.ai_draft.news_verdicts:
                lines.append(f"- **消息面查證（確定性加權總分 `{r.signal_gate.computed_news_score if r.signal_gate else 0.0:+.1f}`）**：")
                for nv in r.ai_draft.news_verdicts:
                    s_lbl = "利多" if nv.sentiment > 0 else ("利空" if nv.sentiment < 0 else "中性")
                    lines.append(f"  - `[{nv.news_id}]` [{nv.credibility} / {s_lbl}] {nv.summary}")
        elif r.ai_error:
            lines.append(f"- **降級說明**：{r.ai_error}")

        lines.append("")

    lines.append("---")
    lines.append("*免責聲明：本報告為本地量化程式與本機 AI 模型之自動化研究驗證輸出，僅供個人研究參考，不構成任何投資建議。*")
    return "\n".join(lines) + "\n"


def write_markdown_report(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)
    return path
