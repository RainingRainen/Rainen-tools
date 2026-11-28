# Telegram AI 派單找機會系統

一個部署在 **GitHub Actions** 上的零成本自動化 AI 派單助手。  
只要在 Telegram 傳送你想探索的領域、技能或任務給 Bot，排程啟動時就會自動透過 **Gemini 3.8 Flash + Google Search Grounding** 即時搜尋網路，產出包含 **【機會來源、變現邏輯、第一步行動】** 的精簡變現機會報告並回傳到你的 Telegram。

---

## 系統架構與流程

1. GitHub Actions 每 3 小時自動執行（也支援手動觸發 `workflow_dispatch`）。
2. `main.py` 讀取 `state.json` 內的 `last_update_id`，呼叫 Telegram `getUpdates` API 取得來自指定 `TELEGRAM_CHAT_ID` 的最新任務訊息。
3. 若有新任務，呼叫 `gemini-3.8-flash` 並開啟 **Google Search Grounding**，搜尋最新且零成本可執行的變現機會、懸賞（Bounty）或小工具點子。
4. 透過 Telegram `sendMessage` API 將精簡報告與搜尋參考來源回傳給你。
5. 成功發送後更新 `state.json` 的 `last_update_id`，由 GitHub Actions 自動 `git commit` 並 `push` 回 Repo，避免重複執行舊任務。

---

## 檔案結構

```text
.
├── .github/
│   └── workflows/
│       └── agent.yml      # GitHub Actions 排程與自動 commit state.json
├── main.py                # 核心派單與 Gemini 搜尋分析程式
├── requirements.txt       # 輕量化套件相依（requests、google-genai）
├── state.json             # 記錄 last_update_id 防止重複處理
└── README.md              # 說明文件
```

---

## GitHub Secrets 設定（必要環境變數）

請到你的 GitHub Repository：**Settings → Secrets and variables → Actions → New repository secret**，新增以下三個 Secrets：

| Secret 名稱 | 說明 | 取得方式 |
| :--- | :--- | :--- |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot API Token | 在 Telegram 搜尋 `@BotFather`，傳送 `/newbot` 建立機器人並複製 Token |
| `TELEGRAM_CHAT_ID` | 允許派單與接收報告的 Chat ID | 先傳一則訊息給你的 Bot，再開啟瀏覽器造訪 `https://api.telegram.org/bot<你的TOKEN>/getUpdates`，從回應的 `chat.id` 取得數字 ID（個人為正數，群組為負數） |
| `GEMINI_API_KEY` | Google Gemini API Key | 前往 [Google AI Studio](https://aistudio.google.com/apikey) 免費建立 API Key |

---

## 部署與測試步驟

### 1. 推送專案到 GitHub
將本專案推送到你的 GitHub Repository（公開或私有 Repo 皆可；GitHub Actions 免費額度對於輕量排程十分充裕）。

> **權限提醒**：`.github/workflows/agent.yml` 已宣告 `permissions: contents: write`，讓 Action 可以自動把更新後的 `state.json` push 回 Repo。若你的 Repo 有開啟 branch protection，請允許 `github-actions[bot]` 推送或調整分支規則。

### 2. 設定 GitHub Secrets
依上方表格新增 `TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`、`GEMINI_API_KEY`。

### 3. 派單並手動觸發測試
1. 在 Telegram 傳送一則任務訊息給你的 Bot，例如：
   - `幫我找 Python 自動化腳本近期有零成本接案或開源懸賞的機會`
   - `針對 Notion 或 Chrome 擴充功能，找 3 個今天就能開始做的微工具變現點子`
2. 進入 GitHub Repository 的 **Actions** 分頁 → 選擇 **Telegram AI Opportunity Agent** → 點選 **Run workflow** 手動觸發測試。
3. 稍候約 15–30 秒，即可在 Telegram 收到回傳報告，並看到 Repo 自動新增一筆 `chore: update last_update_id in state.json [skip ci]` 的 commit。

---

## 本機測試方式

如果你想先在本機測試 `main.py`：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export TELEGRAM_BOT_TOKEN="你的_BOT_TOKEN"
export TELEGRAM_CHAT_ID="你的_CHAT_ID"
export GEMINI_API_KEY="你的_GEMINI_API_KEY"

python main.py
```

---

## 注意事項

- **勿同時設定 Webhook**：本系統使用 Telegram `getUpdates` 輪詢模式，若該 Bot 曾設定過 Webhook，請先呼叫 `deleteWebhook` 移除，否則 `getUpdates` 會回傳錯誤。
- **Telegram 訊息保留時間**：Telegram 伺服器僅保留未讀取的 `getUpdates` 訊息約 24 小時；每 3 小時排程一次可確保正常讀取不漏訊。
- **多次連續派單**：若在同一個 3 小時區間內傳送多則訊息，系統會以你傳送的**最新一則任務**為準進行分析，避免重複消耗 API 額度。
- **Google Search Grounding 與免費方案自動降級**：Google AI Studio 免費版（未綁定計費帳號）對 Gemini 3 系列不支援 API 原生 Google Search Grounding（會回傳 `429 RESOURCE_EXHAUSTED`）。`main.py` 會優先嘗試啟用 Google Search Grounding；若偵測到 429 免費方案限制，會自動切換為免費版模式（搭配免金鑰 GitHub Bounties 公開線索，並依序降級至 `gemini-3.8-flash` → `gemini-3.5-flash-lite`），確保真正零成本運作。若未來在 Google AI Studio 綁定計費帳號（每月仍內含 5,000 次免費搜尋額度），系統會自動切回原生 Google Search Grounding。
- **GitHub Actions 排程特性**：GitHub Actions 的 `schedule`（cron）在尖峰時段可能會有幾分鐘延遲，且若 Repo 連續 60 天無任何活動，GitHub 會自動暫停排程（手動點一次重新啟用即可）。
