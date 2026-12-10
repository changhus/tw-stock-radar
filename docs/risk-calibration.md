# 反養套殺籌碼風控模組校準報告（`docs/risk-calibration.md`）

- 對應規格：系統升級任務規格書 v1.1（2026-12-10）
- 適用系統：`tw_stock_radar`（初篩與橋接層）× `DSA`（風控判決與戰情室）
- 狀態：初始門檻定稿並通過第 7 節 6 檔實測驗收案例；後續每季依 2026-06～2026-12 歷史樣本持續追蹤命中率與 T+5 / T+20 報酬分佈。

## 1. 單位校準與資料完整性檢核

| 指標 | 官方資料源 | 實測單位 | 系統標準化欄位 | 嚴禁事項 |
|---|---|---|---|---|
| 融資使用率（上櫃） | TPEx `tpex_mainboard_margin_balance` | 百分比（例：00411A = `20.08`） | `margin_utilization_rate_pct`（0–100） | 嚴禁與小數 `0.20` 比較 |
| 融資使用率（上市） | TWSE `MI_MARGN` | 餘額／限額自行計算 × 100 | `margin_utilization_rate_pct`（0–100） | 限額為 0 時填 `null` |
| 融券與資券倍數 | TWSE / TPEx | 張數 | `short_balance_lots` / `margin_short_ratio` | 融券為 0 時倍數填 `null`，不填 `0` |
| 注意股 5 日計數 | TWSE `startDate~endDate` ＋ 本地快照 `notice_history` | 交易日去重次數 | `notice_count_5d`（int） | 嚴禁挪用 TWSE「累計次數」欄 |
| 董監本人／關係人質押 | MOPS / OpenAPI 月度快取 | 小數比率（0.0–1.0） | `director_pledge_ratio` / `related_pledge_ratio` | 必須附 `pledge_data_date`（YYYY-MM），分母為 0 填 `null` |

## 2. 現行門檻與 DSA 判決對應定稿（對應規格第 3、5、6 節）

| 標籤 | 觸發條件 | 扣分 | DSA 判決 | 買進清單 | 顯示文字與時效要求 |
|---|---|---|---|---|---|
| `REGULATORY_ALERT` | `is_disposal == True` 或 `notice_count_5d >= 2` 或當日官方注意股（含第一／三／四／五／十三款異常） | —（直接 BLOCK） | **BLOCK** | **剔除** | `⛔處置警戒` / `⛔注意股警戒` ＋ 資料日期 |
| `HIGH_PLEDGE_RISK` | 董監本人 `director_pledge_ratio > 0.20` | −10 | **WARN** | 保留，標示 | `⚠️董監高質押xx%` ＋ 質押月份（YYYY-MM） |
| `HIGH_MARGIN_RISK` | `margin_utilization_rate_pct > 20` 或（`margin_5d_change_pct > 15` 且 `margin_balance_lots >= 100`） | −10 | **WARN** | 保留，標示 | `⚠️高融資xx%` / `⚠️融資暴增` ＋ 資料日期 |
| `SUSPECTED_FAKE_FOREIGN` | `(1)` 近 5 日外資買超 > 0 且 投信＋自營 ≤ 0；且 `(2)` 單日外資買超佔成交量 > 30% 或 `(3)` 5 日融資增幅 > 15%（餘額 ≥ 100 張） | −5 | **WARN** | 保留，標示 | 固定顯示「**疑似假外資拉抬**」（不得寫成定論） |
| `RELATED_PLEDGE_RISK` | 董監關係人 `related_pledge_ratio > 0.40` | −5 | **WARN** | 保留，標示 | `⚠️關係人質押xx%` ＋ 質押月份（YYYY-MM） |
| `BLACKLIST_BRANCH_SIGNAL`（第二期） | 精確分點名稱比對 `==`（僅純本土隔日沖 `watchlist_branches`，排除外資券商）並驗證 T+1 反轉出貨 ≥ 50% | −5 | **WARN** | 保留，標示 | 第一期無付費分點來源時固定 `false` |

## 3. 第 7 節實測驗收案例（2026-12-09 基準日）

所有 6 檔案例已納入自動化測試（`tests/test_phase20_anti_trap.py` 與 `DSA/tests/test_anti_trap_risk_gate.py`）：

| 代號 | 名稱 | 實測輸入條件（2026-12-09） | 預期命中標籤 | 預期 DSA 判決 | 結果 |
|---|---|---|---|---|---|
| **6199** | 天品 | 上櫃注意股（第四款：6日週轉率 93.84%）、融資佔發行 5.40%、董監本人質押 25%（2026-11） | `REGULATORY_ALERT`, `HIGH_PLEDGE_RISK`（不誤中 `HIGH_MARGIN_RISK`） | **BLOCK**（剔除買進） | ✅ 通過 |
| **6782** | 視陽 | 融資 311 張（使用率 0.49%）、董監本人質押 0%、關係人質押 43.07%（2026-11） | 僅 `RELATED_PLEDGE_RISK`（不誤中 `HIGH_MARGIN_RISK` 與 `HIGH_PLEDGE_RISK`） | **WARN**（保留並標示） | ✅ 通過 |
| **3529** | 力旺 | 上櫃注意股（第一款：6日漲幅 33.85%） | `REGULATORY_ALERT` | **BLOCK**（剔除買進） | ✅ 通過 |
| **6245** | 立端 | 上櫃注意股（第一款、第十三款：6日漲幅 37.06%、當沖比 62.05%） | `REGULATORY_ALERT` | **BLOCK**（剔除買進） | ✅ 通過 |
| **6590** | 普鴻 | 上櫃注意股（第一款、第五款：6日漲幅 42.9%、元大受託賣出佔比 30.68%） | `REGULATORY_ALERT` | **BLOCK**（剔除買進） | ✅ 通過 |
| **00411A** | 主動統一前沿科技 | 融資使用率 `20.08%`（TPEx 原始值 `20.08`，邊界案例） | `HIGH_MARGIN_RISK`（精確以百分比 `20.08 > 20` 判定，未誤以小數 `0.20` 誤殺全市場） | **WARN**（保留並標示） | ✅ 通過 |

## 4. 範圍邊界與前端防重繪確認
- **第 5.1 節狀態分離**：Radar 前端以唯讀 `STATIC_RISK_BADGES_BY_CODE` 保存盤後靜態風控徽章，並掛載於獨立 `<span class="risk-badge-container" data-code="...">`，盤中即時報價更新僅改價格／漲跌幅，絕不覆蓋警示徽章。
- **第 9 節範圍邊界**：本次升級完全未混入 2026-12-09 已暫停之五項項目（全市場前 100 檔三刀流、DSA 全口徑 `dt_*`、DSA 細節頁靠攏、60 日三大法人流、同日法人即時標示）。
