from __future__ import annotations
import json
import re
import sys
import time
from typing import Any, Callable, Optional
import requests
from pydantic import ValidationError
from radar.schemas import (
    AISignalDraft,
    ChipsSnapshot,
    FactorScores,
    GateResult,
    MarginSnapshot,
    MonthlyRevenueSnapshot,
    NewsItem,
    RiskAssessment,
    TdccSnapshot,
    TechSnapshot,
    ValuationSnapshot,
    WatchlistItem,
)
from radar.timer import format_duration
from radar.verifiers.signal_gate import verify_ai_signal


def _balanced_json_objects(text: str) -> list[str]:
    """擷取平衡的頂層 JSON 物件字串。"""
    values: list[str] = []
    stack: list[str] = []
    start: Optional[int] = None
    in_string = False
    escaped = False
    for idx, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == "{":
            if not stack:
                start = idx
            stack.append("}")
        elif ch == "}" and stack:
            stack.pop()
            if not stack and start is not None:
                values.append(text[start : idx + 1])
                start = None
    return values


def extract_json_lenient(raw: str) -> dict[str, Any]:
    """容忍思考標籤、Markdown code fence 或尾隨逗號的寬容 JSON 解析器。"""
    cleaned = re.sub(r"<think>.*?</think>", "", (raw or ""), flags=re.DOTALL).strip()
    if not cleaned:
        raise ValueError("LLM 回傳空白內容")

    candidates: list[str] = []
    for match in re.finditer(r"```(?:json|JSON)?\s*(.*?)```", cleaned, re.DOTALL):
        candidates.append(match.group(1).strip())
    candidates.append(cleaned)
    candidates.extend(_balanced_json_objects(cleaned))

    last_err: Optional[Exception] = None
    for cand in candidates:
        if not cand:
            continue
        for variant in (cand, re.sub(r",(\s*[}\]])", r"\1", cand)):
            try:
                parsed = json.loads(variant)
                if isinstance(parsed, dict):
                    return parsed
            except Exception as exc:
                last_err = exc
    raise ValueError(f"無法解析合法 JSON 物件: {last_err}")


def parse_sse_line(raw_line: str) -> tuple[str, str, bool]:
    """解析單行 OpenAI 相容 SSE，回傳 (content_delta, reasoning_delta, is_done)。"""
    line = (raw_line or "").strip()
    if not line or not line.startswith("data:"):
        return "", "", False
    data_str = line[5:].strip()
    if data_str == "[DONE]":
        return "", "", True
    try:
        chunk = json.loads(data_str)
    except Exception:
        return "", "", False
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return "", "", False
    delta = choices[0].get("delta")
    if not isinstance(delta, dict):
        return "", "", False
    content = str(delta.get("content") or "")
    reasoning = str(delta.get("reasoning_content") or delta.get("reasoning") or "")
    return content, reasoning, False


def _build_compact_stock_dict(
    item: WatchlistItem,
    tech: TechSnapshot,
    factors: FactorScores,
    risk: RiskAssessment,
    valuation: Optional[ValuationSnapshot],
    revenue: Optional[MonthlyRevenueSnapshot],
    chips: Optional[ChipsSnapshot],
    news: list[NewsItem],
    margin: Optional[MarginSnapshot] = None,
    tdcc: Optional[TdccSnapshot] = None,
    *,
    max_official_news: int = 4,
    max_media_news: int = 5,
) -> dict[str, Any]:
    val_brief = (
        {
            "PE": valuation.pe_ratio,
            "PB": valuation.pb_ratio,
            "殖利率%": valuation.dividend_yield_pct,
            "近四季EPS": valuation.trailing_eps,
            "近期季EPS": [f"{q.period}:{q.eps}" for q in valuation.quarterly_history[:4] if q.eps is not None],
        }
        if valuation
        else None
    )
    rev_brief = (
        {
            "年月": revenue.year_month,
            "YoY%": revenue.yoy_pct,
            "MoM%": revenue.mom_pct,
            "累計YoY%": revenue.cum_yoy_pct,
        }
        if revenue
        else None
    )
    chips_brief = (
        {
            "最新日": chips.latest_date,
            "1日合計張": chips.total_1d_lots,
            "5日外資張": chips.foreign_5d_lots,
            "外資連買賣日": chips.foreign_streak_days,
            "5日投信張": chips.trust_5d_lots,
            "投信連買賣日": chips.trust_streak_days,
        }
        if chips
        else None
    )
    official = [n for n in news if n.is_official][:max_official_news]
    media = [n for n in news if not n.is_official][:max_media_news]
    selected_news = official + media
    news_brief = [
        {"id": n.news_id, "src": n.source, "title": n.title[:90]}
        for n in selected_news
    ]

    return {
        "code": item.code,
        "標的": f"{item.code} {item.name} ({item.market})",
        "技術": {
            "日期": tech.date,
            "收盤": tech.close,
            "漲跌%": tech.pct_change,
            "量張": tech.volume_lots,
            "5日均量": tech.vol_ma5_lots,
            "MA20": tech.ma20,
            "MA60": tech.ma60,
            "KD": f"{tech.kd_k}/{tech.kd_d}",
            "RSI14": tech.rsi14,
            "MACD柱": tech.macd_hist,
            "20日支撐": tech.support_20d,
            "20日壓力": tech.resistance_20d,
            "技術分": tech.tech_score,
        },
        "多因子": {
            "動能": factors.momentum,
            "穩定": factors.stability,
            "籌碼": factors.chips,
            "估值": factors.value,
            "調整後總分": risk.adjusted_score,
            "上方套牢%": factors.overhead_supply_pct,
            "風險等級": risk.risk_level,
            "風險標籤": risk.risk_flags,
            "排雷紅旗": risk.red_flags,
        },
        "參考價位基準": {
            "buy_low": factors.ref_buy_low,
            "buy_high": factors.ref_buy_high,
            "stop_loss": factors.ref_stop_loss,
            "target_price": factors.ref_target_price,
        },
        "估值": val_brief,
        "月營收": rev_brief,
        "法人籌碼": chips_brief,
        "融資融券": (
            {
                "融資餘額張": margin.margin_balance,
                "融資5日增減": margin.margin_change_5d,
                "融券餘額張": margin.short_balance,
                "券資比%": margin.short_margin_ratio_pct,
            }
            if margin
            else None
        ),
        "集保大戶": (
            {
                "400張以上%": tdcc.whale_400_pct,
                "1000張以上%": tdcc.whale_1000_pct,
                "散戶<10張%": tdcc.retail_under10_pct,
                "週增減%": tdcc.whale_400_wow_diff,
            }
            if tdcc
            else None
        ),
        "消息清單": news_brief,
    }


def build_stock_analysis_prompt(
    item: WatchlistItem,
    tech: TechSnapshot,
    factors: FactorScores,
    risk: RiskAssessment,
    valuation: Optional[ValuationSnapshot],
    revenue: Optional[MonthlyRevenueSnapshot],
    chips: Optional[ChipsSnapshot],
    news: list[NewsItem],
    margin: Optional[MarginSnapshot] = None,
    tdcc: Optional[TdccSnapshot] = None,
) -> str:
    """極簡高密度 Prompt（較初版縮減約 65% 輸入 Token，大幅降低本地模型推理耗時）。"""
    compact = _build_compact_stock_dict(
        item=item,
        tech=tech,
        factors=factors,
        risk=risk,
        valuation=valuation,
        revenue=revenue,
        chips=chips,
        news=news,
        margin=margin,
        tdcc=tdcc,
    )
    compact.pop("code", None)

    return (
        f"請以保守風控視角分析台股【{item.name} ({item.code})】，直接輸出單一純 JSON（禁止 Markdown 或多餘文字）。\n"
        f"硬性規則：\n"
        f"1. action 僅限五選一：分批低接/續抱/觀望/減碼/避開；confidence 僅限高/中/低。\n"
        f"2. 價位必滿足 stop_loss < buy_low <= buy_high < target_price，且 stop_loss < {tech.close} < target_price；"
        f"可直接沿用或微調「參考價位基準」。\n"
        f"3. 僅挑選最重要的 1~4 則消息填入 news_verdicts（無則 []），news_id 必完全符合消息清單 id；"
        f"credibility 僅限 官方/已確認/多方報導/未證實，sentiment 僅限 -1/0/1。\n"
        f"4. 若排雷紅旗非空，禁止分批低接。每欄短語簡潔（≤30字，繁體中文）。\n"
        f"數據：{json.dumps(compact, ensure_ascii=False, separators=(',', ':'))}\n"
        f'輸出格式：{{"action":"觀望","confidence":"中","buy_low":{factors.ref_buy_low},"buy_high":{factors.ref_buy_high},'
        f'"stop_loss":{factors.ref_stop_loss},"target_price":{factors.ref_target_price},'
        f'"thesis":"一句核心結論","catalysts":["催化1"],"watch_items":["追蹤1"],"invalidators":["推翻條件1"],'
        f'"news_verdicts":[{{"news_id":"NEWS_TW_01","sentiment":0,"credibility":"多方報導","summary":"簡評"}}],'
        f'"rationale":"2句綜合操作理由"}}'
    )


def build_batch_analysis_prompt(entries: list[dict[str, Any]]) -> str:
    """多檔（預設 5 檔）合併高密度 Prompt，大幅減少系統提示詞重複與雲端 API 次數。"""
    payload_list = [
        _build_compact_stock_dict(
            item=e["item"],
            tech=e["tech"],
            factors=e["factors"],
            risk=e["risk"],
            valuation=e.get("valuation"),
            revenue=e.get("revenue"),
            chips=e.get("chips"),
            news=e.get("news") or [],
            margin=e.get("margin"),
            tdcc=e.get("tdcc"),
            max_official_news=3,
            max_media_news=3,
        )
        for e in entries
    ]
    codes_str = ", ".join(str(e["item"].code) for e in entries)
    return (
        f"請以保守風控視角一次分析以下 {len(entries)} 檔台股（{codes_str}），直接輸出單一純 JSON（禁止 Markdown 或多餘文字）。\n"
        f"硬性規則（每檔皆須遵守）：\n"
        f"1. action 僅限五選一：分批低接/續抱/觀望/減碼/避開；confidence 僅限高/中/低。\n"
        f"2. 價位必滿足 stop_loss < buy_low <= buy_high < target_price，且 stop_loss < 該檔收盤 < target_price；"
        f"可直接沿用該檔「參考價位基準」。\n"
        f"3. 僅挑選最重要的 1~3 則消息填入 news_verdicts（無則 []），news_id 必完全符合該檔消息清單 id；"
        f"credibility 僅限 官方/已確認/多方報導/未證實，sentiment 僅限 -1/0/1。\n"
        f"4. 若排雷紅旗非空，禁止分批低接。每欄短語簡潔（≤25字，繁體中文）。\n"
        f"5. items 陣列必涵蓋全部 {len(entries)} 檔，且每筆含完全一致的 code。\n"
        f"數據：{json.dumps(payload_list, ensure_ascii=False, separators=(',', ':'))}\n"
        f'輸出格式：{{"items":[{{"code":"2330","action":"觀望","confidence":"中","buy_low":100,"buy_high":102,'
        f'"stop_loss":95,"target_price":115,"thesis":"一句結論","catalysts":["催化1"],"watch_items":["追蹤1"],'
        f'"invalidators":["推翻1"],"news_verdicts":[{{"news_id":"NEWS_TW_01","sentiment":0,"credibility":"多方報導","summary":"簡評"}}],'
        f'"rationale":"1~2句操作理由"}}]}}'
    )


def extract_batch_items_lenient(raw: str) -> dict[str, dict[str, Any]]:
    """從批次 JSON 回應解析 {code: draft_dict}；同時容忍 {"items":[...]}、{code: {...}} 或頂層 [...] 結構。"""
    cleaned = re.sub(r"<think>.*?</think>", "", (raw or ""), flags=re.DOTALL).strip()
    if not cleaned:
        raise ValueError("LLM 批次呼叫回傳空白內容")

    raw_list: Optional[list[Any]] = None
    try:
        parsed_obj = extract_json_lenient(cleaned)
        if isinstance(parsed_obj.get("items"), list):
            raw_list = parsed_obj["items"]
        elif isinstance(parsed_obj.get("results"), list):
            raw_list = parsed_obj["results"]
        else:
            mapped: dict[str, dict[str, Any]] = {}
            for k, v in parsed_obj.items():
                if isinstance(v, dict) and ("action" in v or "thesis" in v):
                    norm_k = str(k).strip().upper().split(".")[0]
                    if norm_k:
                        mapped[norm_k] = v
            if mapped:
                return mapped
    except ValueError:
        pass

    if raw_list is None:
        m_arr = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
        if m_arr:
            arr_txt = m_arr.group(0)
            for variant in (arr_txt, re.sub(r",(\s*[}\]])", r"\1", arr_txt)):
                try:
                    loaded = json.loads(variant)
                    if isinstance(loaded, list):
                        raw_list = loaded
                        break
                except Exception:
                    continue

    if raw_list is None:
        raise ValueError("無法從批次回應解析 items 陣列")

    out: dict[str, dict[str, Any]] = {}
    for entry in raw_list:
        if not isinstance(entry, dict):
            continue
        code_raw = str(entry.get("code") or entry.get("stock_code") or "").strip().upper()
        norm_code = code_raw.split(".")[0]
        if not norm_code:
            continue
        cleaned_entry = {k: v for k, v in entry.items() if k not in ("code", "stock_code")}
        out[norm_code] = cleaned_entry
    return out


def build_ai_cache_key(
    code: str,
    trade_date: str,
    close: float,
    chips_date: Optional[str],
    model_id: str,
    official_news_ids: Optional[list[str]] = None,
) -> str:
    """建立同交易日 AI 評語快取鍵（收盤價、法人最新日、官方重訊或模型一變動即自動失效）。"""
    import hashlib

    mops_sig = "none"
    if official_news_ids:
        joined = "|".join(sorted(str(x) for x in official_news_ids))
        mops_sig = hashlib.sha1(joined.encode("utf-8")).hexdigest()[:8]
    model_sig = hashlib.sha1(str(model_id or "").encode("utf-8")).hexdigest()[:8]
    c_date = str(chips_date or "none").strip()[:10]
    return f"ai_draft_v1_{str(code).upper()}_{trade_date}_{round(float(close), 2):.2f}_{c_date}_{mops_sig}_{model_sig}"


def parse_retry_after_seconds(headers: Any, attempt_idx: int = 0) -> float:
    """解析雲端 API (Groq/OpenAI/Gemini) 的 429 Retry-After 或 x-ratelimit-reset-tokens 標頭秒數。"""
    default_wait = min(40.0, 8.0 * (attempt_idx + 1))
    if not headers or not hasattr(headers, "get"):
        return default_wait

    def _parse_dur(raw: Any) -> Optional[float]:
        if raw is None:
            return None
        s = str(raw).strip().lower()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            pass
        # 支援 Groq 格式如 "12.5s"、"1m4.2s"、"850ms"
        total = 0.0
        matched = False
        for m in re.finditer(r"(\d+(?:\.\d+)?)(ms|s|m)", s):
            matched = True
            val = float(m.group(1))
            unit = m.group(2)
            if unit == "m":
                total += val * 60.0
            elif unit == "s":
                total += val
            elif unit == "ms":
                total += val / 1000.0
        return total if matched else None

    for key in ("retry-after", "Retry-After", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        sec = _parse_dur(headers.get(key))
        if sec is not None and sec > 0:
            return round(min(45.0, max(sec + 1.0, 4.0)), 2)
    return default_wait


class StrataAnalyst:
    """OpenAI 相容推論封裝器（同時支援本機 Strata 與雲端 Gemini / OpenAI 相容 API）。"""

    def __init__(
        self,
        base_url: str,
        model_id: str,
        api_key: Optional[str] = None,
        api_key_fallback: Optional[str] = None,
        timeout_sec: int = 180,
        connect_timeout_sec: int = 15,
        token_timeout_sec: int = 90,
        temperature: float = 0.1,
        max_tokens: int = 1400,
        reasoning_effort: Optional[str] = "low",
        enable_thinking: bool = False,
        use_stream: bool = True,
        max_retries: int = 1,
        request_delay_sec: float = 0.0,
        min_rr: float = 1.5,
        credibility_weights: Optional[dict[str, float]] = None,
        transport: Optional[Callable[[list[dict[str, str]]], str]] = None,
        show_live_timer: bool = True,
        round_robin_keys: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.api_key = (api_key or "").replace("\ufeff", "").strip() or None
        # Groq 第二組 key（備援／輪流）：第一組回 401／403／429 時切換，紀錄檔只寫代號。
        self.api_key_fallback = (api_key_fallback or "").replace("\ufeff", "").strip() or None
        self._fallback_used = False
        self.api_key_slot = 1
        self.round_robin_keys = bool(round_robin_keys and self.api_key and self.api_key_fallback)
        self._key_pool: list[tuple[int, str]] = []
        if self.api_key:
            self._key_pool.append((1, self.api_key))
        if self.api_key_fallback and self.api_key_fallback != self.api_key:
            self._key_pool.append((2, self.api_key_fallback))
        self._rr_cursor = 0
        self._slot_last_call_at: dict[int, float] = {}
        self.timeout_sec = timeout_sec
        self.connect_timeout_sec = connect_timeout_sec
        self.token_timeout_sec = token_timeout_sec
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.reasoning_effort = reasoning_effort
        self.enable_thinking = enable_thinking
        self.use_stream = use_stream
        self.max_retries = max_retries
        self.request_delay_sec = max(0.0, float(request_delay_sec))
        self.min_rr = min_rr
        self.credibility_weights = credibility_weights
        self._transport = transport
        self.show_live_timer = show_live_timer and (transport is None)
        self._is_local_endpoint = ("127.0.0.1" in self.base_url) or ("localhost" in self.base_url)
        self._extra_params_supported = self._is_local_endpoint

    @property
    def supports_batch(self) -> bool:
        """雲端端點（如 Groq／Gemini／OpenAI）啟用多檔合併批次推論，本機 Strata 維持單檔串流。"""
        return not self._is_local_endpoint

    def _build_headers(self, api_key_override: Optional[str] = None) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        eff_key = api_key_override if api_key_override is not None else self.api_key
        if eff_key:
            headers["Authorization"] = f"Bearer {eff_key}"
        return headers

    def _build_payload(
        self,
        messages: list[dict[str, str]],
        include_extras: bool,
        max_tokens_override: Optional[int] = None,
    ) -> dict[str, Any]:
        # 雲端端點（如 Groq 免費層 8000 TPM）不需預留 1400 輸出 token，純 JSON 僅需 ~320 token，壓至 700 可倍增吞吐
        if max_tokens_override is not None:
            eff_max_tokens = int(max_tokens_override)
        else:
            eff_max_tokens = self.max_tokens if self._is_local_endpoint else min(self.max_tokens, 700)
        payload: dict[str, Any] = {
            "model": self.model_id,
            "temperature": self.temperature,
            "max_tokens": eff_max_tokens,
            "messages": messages,
            "stream": self.use_stream,
        }
        if include_extras and self._is_local_endpoint:
            if self.reasoning_effort:
                payload["reasoning_effort"] = self.reasoning_effort
            if not self.enable_thinking:
                payload["chat_template_kwargs"] = {"enable_thinking": False}
        return payload

    def _stream_request(self, payload: dict[str, Any], label: str) -> str:
        t0 = time.monotonic()
        content_parts: list[str] = []
        reason_chunks = 0
        content_chunks = 0
        last_draw = 0.0
        last_len = 0

        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers=self._build_headers(),
            json=payload,
            timeout=(self.connect_timeout_sec, self.token_timeout_sec),
            stream=True,
        )
        try:
            resp.raise_for_status()
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                now = time.monotonic()
                elapsed = now - t0
                if elapsed > self.timeout_sec:
                    raise TimeoutError(
                        f"總推論時間超過上限 {self.timeout_sec}s（已收思考片段 {reason_chunks} / 正文片段 {content_chunks}）"
                    )
                if not raw_bytes:
                    continue
                line = raw_bytes.decode("utf-8", errors="ignore")
                c_delta, r_delta, is_done = parse_sse_line(line)
                if r_delta:
                    reason_chunks += 1
                if c_delta:
                    content_chunks += 1
                    content_parts.append(c_delta)

                if self.show_live_timer and (now - last_draw >= 0.35 or is_done):
                    total_chunks = reason_chunks + content_chunks
                    speed = total_chunks / max(elapsed, 0.1)
                    phase = "輸出JSON" if content_chunks > 0 else ("模型思考中" if reason_chunks > 0 else "等待首字")
                    status = (
                        f"  [計時 {format_duration(elapsed)}/{self.timeout_sec}s] {label} | "
                        f"{phase} (思:{reason_chunks} 字:{content_chunks} · {speed:.1f} tok/s)"
                    )
                    pad = max(0, last_len - len(status))
                    sys.stdout.write(f"\r{status}{' ' * pad}")
                    sys.stdout.flush()
                    last_len = len(status)
                    last_draw = now

                if is_done:
                    break
        finally:
            resp.close()
            if self.show_live_timer and last_len > 0:
                sys.stdout.write(f"\r{' ' * (last_len + 8)}\r")
                sys.stdout.flush()

        return "".join(content_parts)

    def _call_model(
        self,
        messages: list[dict[str, str]],
        label: str,
        *,
        max_tokens_override: Optional[int] = None,
    ) -> str:
        if self._transport is not None:
            return self._transport(messages)
        if self.round_robin_keys and len(self._key_pool) >= 2:
            return self._call_model_round_robin(messages, label, max_tokens_override=max_tokens_override)
        try:
            return self._call_model_once(messages, label, max_tokens_override=max_tokens_override)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            if status in (401, 403, 429) and self.api_key_fallback and not self._fallback_used:
                # 第一組 key 失效（無效／被撤銷／rate limit）：改用第二組重試一次。
                # 第二組也失敗時讓例外繼續往上，由 analyze_stock 降級為規則模式。
                print(f"  -> 第一組 Groq key 失效（HTTP {status}），改用第二組 key 重試...")
                self.api_key = self.api_key_fallback
                self.api_key_fallback = None
                self._fallback_used = True
                self.api_key_slot = 2
                return self._call_model_once(messages, label, max_tokens_override=max_tokens_override)
            raise

    def _call_model_round_robin(
        self,
        messages: list[dict[str, str]],
        label: str,
        *,
        max_tokens_override: Optional[int] = None,
    ) -> str:
        """雙 key 輪流負載平衡：每組 key 獨立計算節流間隔，429 先秒切另一組，401/403 永久剔除死 key。"""
        pool_snapshot = list(self._key_pool)
        n = len(pool_snapshot)
        start = self._rr_cursor % n
        self._rr_cursor = (self._rr_cursor + 1) % n
        order = [pool_snapshot[(start + i) % n] for i in range(n)]

        last_exc: Optional[Exception] = None
        for idx_try, (slot, key_val) in enumerate(order):
            self.api_key = key_val
            self.api_key_slot = slot
            try:
                # 還有另一組可用時，429 僅嘗試 1 次即秒切另一組，不空等 25 秒
                max_429_attempts = 1 if (idx_try < len(order) - 1) else 3
                return self._call_model_once(
                    messages,
                    label,
                    max_tokens_override=max_tokens_override,
                    max_429_attempts=max_429_attempts,
                    slot_for_pacing=slot,
                )
            except requests.HTTPError as exc:
                last_exc = exc
                status = exc.response.status_code if exc.response is not None else 0
                if status in (401, 403):
                    print(f"  -> 第 {slot} 組 Groq key 無效（HTTP {status}），移出輪流池...")
                    self._key_pool = [(s, k) for s, k in self._key_pool if s != slot]
                    if len(self._key_pool) == 1:
                        self.api_key_slot, self.api_key = self._key_pool[0]
                        self.api_key_fallback = None
                        self.round_robin_keys = False
                    continue
                if status == 429 and idx_try < len(order) - 1:
                    next_slot = order[idx_try + 1][0]
                    print(f"  -> 第 {slot} 組 Groq key 限速（HTTP 429），立即切換至第 {next_slot} 組...")
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("無法送出 LLM 請求（輪流池無可用金鑰）")

    def _call_model_once(
        self,
        messages: list[dict[str, str]],
        label: str,
        *,
        max_tokens_override: Optional[int] = None,
        max_429_attempts: int = 3,
        slot_for_pacing: Optional[int] = None,
    ) -> str:
        attempts_extras = [True, False] if self._extra_params_supported else [False]
        last_exc: Optional[Exception] = None

        for use_extras in attempts_extras:
            payload = self._build_payload(
                messages,
                include_extras=use_extras,
                max_tokens_override=max_tokens_override,
            )
            for rate_attempt in range(max(1, max_429_attempts)):
                try:
                    if self.request_delay_sec > 0 and rate_attempt == 0:
                        if slot_for_pacing is not None:
                            last_at = self._slot_last_call_at.get(slot_for_pacing)
                            if last_at is not None:
                                wait_gap = self.request_delay_sec - (time.monotonic() - last_at)
                                if wait_gap > 0:
                                    time.sleep(wait_gap)
                        else:
                            time.sleep(self.request_delay_sec)
                    if slot_for_pacing is not None:
                        self._slot_last_call_at[slot_for_pacing] = time.monotonic()
                    if self.use_stream:
                        return self._stream_request(payload, label=label)
                    resp = requests.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._build_headers(),
                        json=payload,
                        timeout=(self.connect_timeout_sec, self.timeout_sec),
                    )
                    resp.raise_for_status()
                    return str(resp.json()["choices"][0]["message"].get("content") or "")
                except requests.HTTPError as exc:
                    status = exc.response.status_code if exc.response is not None else 0
                    if status == 429 and rate_attempt < (max_429_attempts - 1):
                        wait_s = parse_retry_after_seconds(
                            exc.response.headers if exc.response is not None else None,
                            attempt_idx=rate_attempt,
                        )
                        # 若雲端告知需等待 > 40 秒（代表日額度或長窗限制），立即降級不浪費 3 分鐘空等
                        if wait_s > 40.0:
                            raise
                        time.sleep(min(25.0, wait_s))
                        last_exc = exc
                        continue
                    if use_extras and status in (400, 422):
                        # 本機 Strata 版本不支援 reasoning_effort / chat_template_kwargs，自動降級為純標準欄位
                        self._extra_params_supported = False
                        last_exc = exc
                        break
                    raise
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("無法送出 LLM 請求")

    def analyze_stocks_batch(
        self,
        entries: list[dict[str, Any]],
        *,
        batch_size: int = 5,
    ) -> dict[str, tuple[Optional[AISignalDraft], Optional[GateResult], int, float, Optional[str]]]:
        """每批最多 `batch_size`（預設 5）檔合併呼叫一次雲端 LLM，漏答或未過守門員者單檔自動補跑。"""
        results: dict[str, tuple[Optional[AISignalDraft], Optional[GateResult], int, float, Optional[str]]] = {}
        if not entries:
            return results

        eff_batch = max(1, int(batch_size))
        total_chunks = (len(entries) + eff_batch - 1) // eff_batch
        for chunk_idx in range(total_chunks):
            chunk = entries[chunk_idx * eff_batch : (chunk_idx + 1) * eff_batch]
            if len(chunk) == 1:
                e0 = chunk[0]
                code0 = str(e0["item"].code).upper()
                results[code0] = self.analyze_stock(
                    item=e0["item"],
                    tech=e0["tech"],
                    factors=e0["factors"],
                    risk=e0["risk"],
                    valuation=e0.get("valuation"),
                    revenue=e0.get("revenue"),
                    chips=e0.get("chips"),
                    news=e0.get("news") or [],
                    margin=e0.get("margin"),
                    tdcc=e0.get("tdcc"),
                )
                continue

            t_chunk = time.time()
            codes_list = [str(e["item"].code).upper() for e in chunk]
            prompt = build_batch_analysis_prompt(chunk)
            messages = [
                {
                    "role": "system",
                    "content": "你是客觀保守的台股量化研究員。一次分析多檔台股並只輸出合法的單一 JSON 物件（含 items 陣列）。",
                },
                {"role": "user", "content": prompt},
            ]
            parsed_map: dict[str, dict[str, Any]] = {}
            batch_err: Optional[str] = None
            try:
                raw_text = self._call_model(
                    messages,
                    label=f"批次 {chunk_idx + 1}/{total_chunks} ({','.join(codes_list)})",
                    max_tokens_override=min(max(self.max_tokens, 2600), 3200),
                )
                parsed_map = extract_batch_items_lenient(raw_text)
            except Exception as exc:
                batch_err = f"批次呼叫失敗: {exc}"

            chunk_elapsed = max(0.01, time.time() - t_chunk)
            per_stock_sec = round(chunk_elapsed / len(chunk), 2)
            fallback_entries: list[dict[str, Any]] = []
            passed_in_batch = 0

            for e in chunk:
                code = str(e["item"].code).upper()
                item_dict = parsed_map.get(code)
                if not item_dict:
                    fallback_entries.append(e)
                    continue
                valid_news_ids = {n.news_id for n in (e.get("news") or [])}
                try:
                    draft = AISignalDraft(**item_dict)
                    gate = verify_ai_signal(
                        draft=draft,
                        tech=e["tech"],
                        valid_news_ids=valid_news_ids,
                        min_rr=self.min_rr,
                        credibility_weights=self.credibility_weights,
                        red_flags=e["risk"].red_flags,
                    )
                    if gate.passed:
                        results[code] = (draft, gate, 1, per_stock_sec, None)
                        passed_in_batch += 1
                    else:
                        fallback_entries.append(e)
                except (ValueError, ValidationError):
                    fallback_entries.append(e)

            print(
                f"  [LLM 批次 {chunk_idx + 1}/{total_chunks}] {','.join(codes_list)} -> "
                f"通過 {passed_in_batch}/{len(chunk)} 檔 ({chunk_elapsed:.1f}s"
                + (f"，原因：{batch_err}" if batch_err else "")
                + ")"
            )

            # 若整批皆因 429/網路錯誤失敗，直接記錄降級避免重複空等；僅對部分漏答／違規標的單檔補跑
            if batch_err and passed_in_batch == 0:
                for e in fallback_entries:
                    code = str(e["item"].code).upper()
                    results[code] = (None, None, 1, per_stock_sec, batch_err)
            else:
                for e in fallback_entries:
                    code = str(e["item"].code).upper()
                    results[code] = self.analyze_stock(
                        item=e["item"],
                        tech=e["tech"],
                        factors=e["factors"],
                        risk=e["risk"],
                        valuation=e.get("valuation"),
                        revenue=e.get("revenue"),
                        chips=e.get("chips"),
                        news=e.get("news") or [],
                        margin=e.get("margin"),
                        tdcc=e.get("tdcc"),
                    )

        return results

    def analyze_stock(
        self,
        item: WatchlistItem,
        tech: TechSnapshot,
        factors: FactorScores,
        risk: RiskAssessment,
        valuation: Optional[ValuationSnapshot],
        revenue: Optional[MonthlyRevenueSnapshot],
        chips: Optional[ChipsSnapshot],
        news: list[NewsItem],
        margin: Optional[MarginSnapshot] = None,
        tdcc: Optional[TdccSnapshot] = None,
    ) -> tuple[Optional[AISignalDraft], Optional[GateResult], int, float, Optional[str]]:
        t0 = time.time()
        valid_news_ids = {n.news_id for n in news}
        base_prompt = build_stock_analysis_prompt(
            item=item,
            tech=tech,
            factors=factors,
            risk=risk,
            valuation=valuation,
            revenue=revenue,
            chips=chips,
            news=news,
            margin=margin,
            tdcc=tdcc,
        )
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": "你是客觀保守的台股量化研究員。直接輸出簡潔合法的單一 JSON，避免冗長思考。",
            },
            {"role": "user", "content": base_prompt},
        ]

        last_error: Optional[str] = None
        last_draft: Optional[AISignalDraft] = None
        last_gate: Optional[GateResult] = None
        max_attempts = self.max_retries + 1

        for attempt in range(1, max_attempts + 1):
            try:
                label = f"{item.code} {item.name} ({attempt}/{max_attempts})"
                raw_text = self._call_model(messages, label=label)
                parsed_dict = extract_json_lenient(raw_text)
                draft = AISignalDraft(**parsed_dict)
                gate = verify_ai_signal(
                    draft=draft,
                    tech=tech,
                    valid_news_ids=valid_news_ids,
                    min_rr=self.min_rr,
                    credibility_weights=self.credibility_weights,
                    red_flags=risk.red_flags,
                )
                last_draft = draft
                last_gate = gate
                if gate.passed:
                    return draft, gate, attempt, round(time.time() - t0, 2), None

                last_error = "; ".join(gate.violations)
                if self.show_live_timer:
                    print(f"  -> 第 {attempt} 次未過守門員（{last_error}），自動退件重寫...")
                messages.append({"role": "assistant", "content": raw_text})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "你的輸出違規：\n- "
                            + "\n- ".join(gate.violations)
                            + "\n請修正並只回傳純 JSON。"
                        ),
                    }
                )
            except (ValueError, ValidationError) as exc:
                last_error = f"JSON/Schema 驗證失敗: {exc}"
                if self.show_live_timer:
                    print(f"  -> 第 {attempt} 次格式驗證未過，自動重試...")
                messages.append(
                    {
                        "role": "user",
                        "content": f"格式錯誤（{exc}）。請只回傳單一合法 JSON 物件。",
                    }
                )
            except Exception as exc:
                last_error = f"Strata 連線或執行失敗: {exc}"
                return None, None, attempt, round(time.time() - t0, 2), last_error

        return last_draft, last_gate, max_attempts, round(time.time() - t0, 2), last_error
