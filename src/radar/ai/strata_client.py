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
    # 優先保留所有官方重訊，加上最多 5 則最新財經/國際新聞
    official = [n for n in news if n.is_official][:4]
    media = [n for n in news if not n.is_official][:5]
    selected_news = official + media
    news_brief = [
        {"id": n.news_id, "src": n.source, "title": n.title[:90]}
        for n in selected_news
    ]

    compact = {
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
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.api_key = (api_key or "").replace("\ufeff", "").strip() or None
        # Groq 第二組 key（備援）：第一組回 401／403／429 時改用，重試一次。
        # 紀錄檔只寫「第一組／第二組」代號，絕不印出金鑰值。
        self.api_key_fallback = (api_key_fallback or "").replace("\ufeff", "").strip() or None
        self._fallback_used = False
        self.api_key_slot = 1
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

    def _build_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _build_payload(self, messages: list[dict[str, str]], include_extras: bool) -> dict[str, Any]:
        # 雲端端點（如 Groq 免費層 8000 TPM）不需預留 1400 輸出 token，純 JSON 僅需 ~320 token，壓至 700 可倍增吞吐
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

    def _call_model(self, messages: list[dict[str, str]], label: str) -> str:
        if self._transport is not None:
            return self._transport(messages)
        try:
            return self._call_model_once(messages, label)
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
                return self._call_model_once(messages, label)
            raise

    def _call_model_once(self, messages: list[dict[str, str]], label: str) -> str:
        attempts_extras = [True, False] if self._extra_params_supported else [False]
        last_exc: Optional[Exception] = None

        for use_extras in attempts_extras:
            payload = self._build_payload(messages, include_extras=use_extras)
            for rate_attempt in range(3):
                try:
                    if self.request_delay_sec > 0 and rate_attempt == 0:
                        time.sleep(self.request_delay_sec)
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
                    if status == 429 and rate_attempt < 2:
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
