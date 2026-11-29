# AI 開發紅線（精簡版）
1. `engines/` 內嚴禁匯入任何聯網套件（requests, yfinance, openai），必須維持 100% 離線可重測。
2. 所有算術（均線、RSI、KD、風報比、消息總分）一律由 Python 確定性計算，禁止交給 LLM。
3. 跨模組資料傳遞一律使用 `src/radar/schemas.py` 定義的 Pydantic 模型。
4. 新增任何資料欄位或修復 Bug 後，必須先在 `tests/` 補上對應測試並通過 `pytest -v`。
