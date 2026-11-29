import json
import datetime
import requests
import feedparser
import numpy as np
import pandas as pd
import yfinance as yf
from openai import OpenAI

# ==========================================
# 1. 本機 Strata API 設定 (請確認 Strata 本地埠號，常見為 8000 或 11434)
# ==========================================
STRATA_BASE_URL = "http://127.0.0.1:8000/v1"
STRATA_MODEL_NAME = "qwen3.8-flash-next"  # 對應你本機載入的模型名稱

client = OpenAI(base_url=STRATA_BASE_URL, api_key="not-needed")

# 你要追蹤的自選股清單 (代號, 名稱, 市場別: TW=上市, TWO=上櫃)
WATCHLIST = [
    ("2330", "台積電", "TW"),
    ("0050", "元大台灣50", "TW"),
    ("2308", "台達電", "TW"),
    ("2603", "長榮", "TW"),
]

# ==========================================
# 2. 抓取日 K 線並計算精準技術指標與規則評分
# ==========================================
def analyze_technicals(ticker_code: str, market: str = "TW") -> dict:
    symbol = f"{ticker_code}.{market}"
    df = yf.download(symbol, period="6mo", interval="1d", progress=False)
    if df.empty:
        return {"error": f"無法取得 {symbol} 歷史行情"}

    # 處理 yfinance 多層欄位索引
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    vol = df["Volume"]

    # 均線計算
    ma5 = close.rolling(5).mean()
    ma10 = close.rolling(10).mean()
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    vol_ma5 = vol.rolling(5).mean()

    # KD(9) 計算
    low_9 = low.rolling(9).min()
    high_9 = high.rolling(9).max()
    rsv = (close - low_9) / (high_9 - low_9) * 100
    k_val = rsv.ewm(com=2, adjust=False).mean()
    d_val = k_val.ewm(com=2, adjust=False).mean()

    # MACD(12, 26, 9) 計算
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    macd_signal = dif.ewm(span=9, adjust=False).mean()
    macd_hist = dif - macd_signal

    # RSI(14) 計算
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss
    rsi14 = 100 - (100 / (1 + rs))

    # 最新一日與前一日數值
    c_now = float(close.iloc[-1])
    c_prev = float(close.iloc[-2])
    pct_change = (c_now - c_prev) / c_prev * 100

    ma5_now = float(ma5.iloc[-1])
    ma10_now = float(ma10.iloc[-1])
    ma20_now, ma20_prev = float(ma20.iloc[-1]), float(ma20.iloc[-2])
    ma60_now = float(ma60.iloc[-1])
    vol_now = int(vol.iloc[-1] / 1000)  # 換算為「張」
    vol_ma5_now = int(vol_ma5.iloc[-1] / 1000)

    hist_now, hist_prev = float(macd_hist.iloc[-1]), float(macd_hist.iloc[-2])

    # --- 還原「台股 AI 雷達」規則計分引擎 ---
    tech_score = 0
    reasons = []

    if c_now < ma20_now:
        tech_score -= 1
        reasons.append(f"-1 收盤 {c_now:.2f} 跌破月線 (MA20 {ma20_now:.2f})")
    else:
        tech_score += 1
        reasons.append(f"+1 收盤 {c_now:.2f} 站穩月線 (MA20 {ma20_now:.2f})")

    if c_now < ma60_now:
        tech_score -= 1
        reasons.append(f"-1 位於季線 (MA60 {ma60_now:.2f}) 之下，中期趨勢偏弱")
    else:
        tech_score += 1
        reasons.append(f"+1 站穩季線 (MA60 {ma60_now:.2f}) 之上，中期趨勢偏多")

    if ma20_now < ma20_prev:
        tech_score -= 1
        reasons.append("-1 月線下彎形成蓋頭壓力")
    else:
        tech_score += 1
        reasons.append("+1 月線翻揚助漲")

    if hist_now > 0 and hist_prev <= 0:
        tech_score += 2
        reasons.append("+2 MACD 柱狀體剛由負翻正（短線轉折訊號）")
    elif hist_now > hist_prev:
        tech_score += 1
        reasons.append("+1 MACD 綠柱縮腳／紅柱放大，動能轉強")
    else:
        tech_score -= 1
        reasons.append("-1 MACD 動能轉弱")

    if c_now > c_prev and vol_now < vol_ma5_now:
        tech_score -= 1
        reasons.append(f"-1 價漲量縮（今日 {vol_now} 張 < 5日均量 {vol_ma5_now} 張），追價力道不足")

    # 計算近期支撐與壓力
    support_20d = float(low.tail(20).min())
    resistance_20d = float(high.tail(20).max())

    return {
        "date": str(df.index[-1].date()),
        "close": round(c_now, 2),
        "pct_change": round(pct_change, 2),
        "volume_lots": vol_now,
        "vol_ma5_lots": vol_ma5_now,
        "MA5": round(ma5_now, 2),
        "MA10": round(ma10_now, 2),
        "MA20": round(ma20_now, 2),
        "MA60": round(ma60_now, 2),
        "KD": f"K={k_val.iloc[-1]:.1f}, D={d_val.iloc[-1]:.1f}",
        "RSI14": round(float(rsi14.iloc[-1]), 1),
        "MACD_hist": round(hist_now, 2),
        "support_20d": round(support_20d, 2),
        "resistance_20d": round(resistance_20d, 2),
        "tech_score": tech_score,
        "tech_reasons": reasons,
    }

# ==========================================
# 3. 聯網抓取官方重大訊息 (TWSE OpenAPI) 與即時財經新聞
# ==========================================
def fetch_official_mops(ticker_code: str) -> list:
    """從證交所 OpenAPI 抓取最新官方重大訊息（免金鑰）"""
    url = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
    try:
        resp = requests.get(url, timeout=10)
        data = resp.json()
        matched = [
            f"[官方重訊 {item.get('發言日期', '')}] {item.get('主旨', '')}"
            for item in data
            if item.get("公司代號") == ticker_code
        ]
        return matched[:5]
    except Exception as e:
        return [f"重訊連線略過: {e}"]

def fetch_google_news(stock_name: str, ticker_code: str) -> list:
    """透過 Google News RSS 抓取近 7 天台灣財經新聞"""
    query = requests.utils.quote(f"{stock_name} {ticker_code} 股票")
    rss_url = f"https://news.google.com/rss/search?q={query}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
    feed = feedparser.parse(rss_url)
    headlines = []
    for entry in feed.entries[:6]:
        headlines.append(f"[{entry.published[:16]}] {entry.title}")
    return headlines

# ==========================================
# 4. 呼叫本機 Strata API 進行情報查證與買賣區間評估
# ==========================================
def evaluate_with_local_strata(stock_code: str, stock_name: str, tech_data: dict, mops: list, news: list) -> str:
    prompt = f"""
你是一位專精於台股風險控管的資深投資研究員。請根據以下由系統即時抓取的【{stock_name} ({stock_code})】真實數據，模仿「台股 AI 雷達」的結構化格式輸出評估報告。

【一、本地精算技術面數據與規則計分】
{json.dumps(tech_data, ensure_ascii=False, indent=2)}

【二、證交所官方重大訊息（可信度 100%，全權重計分）】
{json.dumps(mops, ensure_ascii=False, indent=2)}

【三、近期財經媒體新聞（請自動判別是否為未證實傳聞；傳聞減半計分）】
{json.dumps(news, ensure_ascii=False, indent=2)}

請嚴格按照以下四個區塊輸出繁體中文報告（禁止捏造未提供的數字）：
1. **綜合結論與操作建議**：明確給出「觀望 / 分批低接 / 續抱 / 減碼」，並說明信心度（高/中/低）。
2. **關鍵價位與風險報酬比試算**：
   - 合理分批買進區間（參考支撐位與均線）
   - 風險防守／停損參考價
   - 第一反彈壓力目標價
   - 以目前收盤價 {tech_data['close']} 計算的「潛在報酬／風險倍數」（若低於 1.5 倍，明確警告切忌追高）。
3. **技術面明細計分**：條列上述技術面加減分依據。
4. **消息面查證與評分**：逐條標註 [利多/利空] 與 [官方確認/多方報導/未證實傳聞（減半計分）]，並給出消息面總分。
"""
    response = client.chat.completions.create(
        model=STRATA_MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是一位客觀、保守、重視風險報酬比的台股分析師，永遠把資金安全與不追高放在第一位。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
    )
    return response.choices[0].message.content

# ==========================================
# 5. 主程式執行入口
# ==========================================
if __name__ == "__main__":
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    report_lines = [f"# 台股本地 AI 雷達每日簡報 ({today_str})\n"]

    for code, name, market in WATCHLIST:
        print(f"正在掃描：{name} ({code}) ...")
        tech = analyze_technicals(code, market)
        if "error" in tech:
            print(tech["error"])
            continue

        mops_news = fetch_official_mops(code)
        web_news = fetch_google_news(name, code)
        ai_report = evaluate_with_local_strata(code, name, tech, mops_news, web_news)

        report_lines.append(f"## {name} ({code}) — 收盤 `{tech['close']}` ({tech['pct_change']:+.2f}%)\n")
        report_lines.append(ai_report)
        report_lines.append("\n---\n")

    output_file = f"StockRadar_Report_{today_str}.md"
    with open(output_file, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines))

    print(f"\n完成！報告已儲存至：{output_file}")