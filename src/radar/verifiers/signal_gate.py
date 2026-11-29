from __future__ import annotations
from radar.schemas import AISignalDraft, GateResult, TechSnapshot

DEFAULT_CREDIBILITY_WEIGHTS = {
    "官方": 1.0,
    "已確認": 1.0,
    "多方報導": 0.8,
    "未證實": 0.5,
}


def verify_ai_signal(
    draft: AISignalDraft,
    tech: TechSnapshot,
    valid_news_ids: set[str],
    min_rr: float = 1.5,
    max_stop_drop_pct: float = 0.25,
    max_target_gain_pct: float = 0.60,
    credibility_weights: dict[str, float] | None = None,
    red_flags: list[str] | None = None,
) -> GateResult:
    weights = credibility_weights or DEFAULT_CREDIBILITY_WEIGHTS
    violations: list[str] = []
    close = tech.close

    # S02: 價位單調性檢查
    if draft.stop_loss >= close:
        violations.append(f"S02 違規：停損價 {draft.stop_loss} 必須低於現價 {close}")
    if draft.target_price <= close:
        violations.append(f"S02 違規：目標價 {draft.target_price} 必須高於現價 {close}")

    if draft.buy_low is not None and draft.buy_high is not None:
        if draft.buy_low > draft.buy_high:
            violations.append(f"S02 違規：買進下緣 {draft.buy_low} 高於上緣 {draft.buy_high}")
        if draft.stop_loss >= draft.buy_low:
            violations.append(f"S02 違規：停損價 {draft.stop_loss} 必須低於買進下緣 {draft.buy_low}")
        if draft.buy_high >= draft.target_price:
            violations.append(f"S02 違規：買進上緣 {draft.buy_high} 必須低於目標價 {draft.target_price}")

    # S03: 價位合理波幅護欄（攔截打錯位數）
    if draft.stop_loss < close * (1.0 - max_stop_drop_pct):
        violations.append(f"S03 違規：停損價 {draft.stop_loss} 距現價 {close} 跌幅超過 {int(max_stop_drop_pct * 100)}%")
    if draft.target_price > close * (1.0 + max_target_gain_pct):
        violations.append(f"S03 違規：目標價 {draft.target_price} 距現價 {close} 漲幅超過 {int(max_target_gain_pct * 100)}%")

    # S05: 事實引用錨定（禁止編造不存在的新聞 ID）
    for v in draft.news_verdicts:
        if v.news_id not in valid_news_ids:
            violations.append(f"S05 違規：引用了不存在的消息編號 {v.news_id}")

    # S06: Python 確定性結算消息面加權總分（傳聞強制減半）
    computed_news_score = round(
        sum(v.sentiment * weights.get(v.credibility, 0.5) for v in draft.news_verdicts),
        2,
    )

    # S04: 風報比確定性複算與硬性覆寫
    computed_rr = None
    if draft.stop_loss < close < draft.target_price:
        computed_rr = round((draft.target_price - close) / (close - draft.stop_loss), 2)

    final_action = draft.action
    override_reason = None

    # S08: 排雷紅旗一票否決權（參考 AlphaSift 紅旗封頂原則）
    if red_flags and draft.action in ("分批低接", "續抱"):
        final_action = "避開" if draft.action == "分批低接" else "減碼"
        override_reason = f"S08 紅旗否決：觸發排雷紅旗（{'; '.join(red_flags[:2])}），強制降級為「{final_action}」"
    elif computed_rr is not None and computed_rr < min_rr and draft.action == "分批低接":
        final_action = "觀望"
        override_reason = f"S04 硬性覆寫：風報比 {computed_rr:.2f} 低於門檻 {min_rr:.2f}，禁止分批低接"

    return GateResult(
        passed=len(violations) == 0,
        violations=violations,
        final_action=final_action,
        override_reason=override_reason,
        computed_rr=computed_rr,
        computed_news_score=computed_news_score,
    )
