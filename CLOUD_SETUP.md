# 台股 AI 雷達：雲端自動化設定手冊（情境 B）

本專案已支援 **GitHub Actions 免開機排程 ＋ Gemini API 免費額度 ＋ Discord 推播 ＋ GitHub Pages 手機看圖表**，同時保留 **Antigravity 跨主機開發與深度互動**。

## 排程時間（台北時間，週一至週五）
- **08:30**：盤前掃描＋Discord 推播
- **15:30**：盤後掃描＋Discord 推播＋更新網頁圖表報表
- 隨時可在 GitHub 網頁／手機 App 的 **Actions → 台股 AI 雷達雲端排程 → Run workflow** 手動觸發。

---

## 一次性上雲設定（約 5 分鐘）

### 1. 取得兩組免費金鑰
1. **Gemini API Key（免費）**
   - 前往 [Google AI Studio](https://aistudio.google.com/apikey) → 點擊 **Create API key** 複製金鑰（`AIza...`）。
2. **Discord Webhook URL（免費）**
   - 在你的 Discord 私人伺服器新建一個文字頻道（例如 `#台股雷達`）
   - 頻道齒輪「編輯頻道」→ **整合 (Integrations)** → **Webhook** → **新 Webhook** → **複製 Webhook 網址**。

### 2. 建立 GitHub Repository 並上傳 `tw_stock_radar`
- 在 [GitHub](https://github.com/new) 建立一個新儲存庫（例如 `tw-stock-radar`）。
  - 注意：GitHub 免費帳號的 **GitHub Pages** 需要將 Repo 設為 **Public**（你的 API Key 與 Discord Webhook 都放在 GitHub Secrets，不會公開）；若不想公開自選股清單，可設為 **Private**（仍可照常收到 Discord 推播，只是略過 Pages 網頁）。
- 將 `E:\Mdrive\0 gu\tw_stock_radar` 內的檔案推送到該儲存庫。

### 3. 填入 GitHub Secrets
進入 Repo 的 **Settings → Secrets and variables → Actions → New repository secret**，新增 4 組：

| Secret 名稱 | 填入內容 |
| :--- | :--- |
| `GROQ_API_KEY` | 第一組 Groq 金鑰（`gsk_...`，雲端 AI 主力） |
| `GROQ_API_KEY_2` | 第二組 Groq 金鑰（備援；第一組缺失、401／403／429 時自動改用，重試一次） |
| `GEMINI_API_KEY` | 剛申請的 Google AI Studio 金鑰（`AIza...`） |
| `RADAR_NOTIFY_URLS` | 剛複製的 Discord Webhook 完整網址（`https://discord.com/api/webhooks/...`） |

> **Groq 雙 key 備援規則**：第一組缺失／為空、或呼叫回 401（無效或被撤銷）／403／429（rate limit）時，自動改用第二組重試一次；第二組也失敗時，降級為純量化規則模式（與無 key 時相同）。未設定第二組時，行為與舊版完全相同。紀錄檔只寫「第一組／第二組 key」代號，絕不印出金鑰值。

### 4. 開啟 GitHub Pages（Public Repo）
- 進入 Repo 的 **Settings → Pages**
- **Build and deployment → Source** 改選 **GitHub Actions**。

### 5. 手動測試一次
- 進入 Repo 的 **Actions → 台股 AI 雷達雲端排程 → Run workflow**
- 跑完後 Discord 就會收到第一封含網頁報表連結的推播通知！

---

## 換主機時如何用 Antigravity 操作？
1. 在新電腦打開 Antigravity，開啟雲端硬碟同步資料夾（或 `git clone` 你的 GitHub Repo）。
2. 修改 `config/watchlist.yaml`（增減自選股）或策略邏輯 → 跑 `pytest -v` → 推送回 GitHub，雲端下一個排程就會自動套用新設定。
