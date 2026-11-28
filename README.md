# Telegram AI 派單找機會 + 微工具自動工廠

一個部署在 **GitHub Actions + GitHub Pages** 上的零成本自動化 AI 派單與變現微工具工廠。  
在 Telegram 一句話就能切換兩種模式：

1. **找機會模式（一般訊息）**：自動尋找 3 個零成本、具體可執行的變現機會、開源懸賞或微工具點子，整理成 **【機會來源、變現邏輯、第一步行動】** 回傳給你。
2. **微工具自動工廠模式（`/build <點子>`）**：AI 自動把點子寫成**完整可獨立執行的網頁微工具**（`docs/tools/<slug>/index.html`）+ **Gumroad 銷售與社群發文文案**（`LAUNCH_COPY.md`），自動更新工具展示商店首頁（`docs/index.html`）並推送到 GitHub Pages 免費上線，同時把線上 Demo 連結與文案連結傳回你的 Telegram！

---

## Telegram 派單指令

| 傳送內容 | 系統行為 |
| :--- | :--- |
| 任意問題或領域關鍵字 | **找機會模式**：回傳 3 個零成本變現機會報告 |
| `/build <工具點子>`（或 `做一個...`、`幫我做...`） | **微工具工廠模式**：自動生成完整 HTML 微工具 + 銷售文案 + 更新商店並回傳 Demo 連結 |
| `/list` | 列出目前已產出的所有微工具與連結 |
| `/start` 或 `/help` | 顯示操作說明 |

---

## GitHub Secrets 設定

請到 Repository 的 **Settings → Secrets and variables → Actions → New repository secret**：

| Secret 名稱 | 必填 | 說明 |
| :--- | :---: | :--- |
| `TELEGRAM_BOT_TOKEN` | 必填 | `@BotFather` 提供的純 Token（`數字:英數字串`，不要加 `bot`） |
| `TELEGRAM_CHAT_ID` | 必填 | 你的 Telegram 數字 Chat ID |
| `GEMINI_API_KEY` | 必填 | [Google AI Studio](https://aistudio.google.com/apikey) 免費 API Key |
| `PAYMENT_LINK` | 選填 | 你的收款連結（如 Gumroad、Buy Me a Coffee、Stripe Payment Link）。設定後，之後自動產出的每個微工具都會內建你的收款／升級 Pro 按鈕！ |

---

## 開啟免費 GitHub Pages（讓工具自動上線展示）

1. 確認本 Repo 為 **Public**（GitHub 免費帳號需公開 Repo 才能使用 GitHub Pages；若維持 Private，所有產出的 `index.html` 與 `LAUNCH_COPY.md` 仍會自動存入 Repo 供下載或上架 Gumroad）。
2. 到 Repo 的 **Settings → Pages**。
3. 在 **Build and deployment → Source** 選擇 **Deploy from a branch**。
4. Branch 選擇 **`main`**、資料夾選擇 **`/docs`**，點 **Save**。
5. 約 1 分鐘後，你的微工具商店就會在 `https://<你的帳號>.github.io/<repo名稱>/` 正式上線！以後每次 `/build` 產出新工具都會自動部署上去。

---

## 領錢工作流（每次只要 5 分鐘）

1. 在 Telegram 傳送 `/build 一個把雜亂文字整理成 CSV 與表格的網頁工具`（等排程或手動點 **Run workflow**）。
2. 在 Telegram 收到回報後，點開 **線上 Demo** 測試功能。
3. 打開自動生成的 **`LAUNCH_COPY.md`**，複製裡面的 Gumroad 商品介紹、定價建議與社群貼文（Threads / X / Reddit），上架販售 Pro 版／源碼包，或把收款連結填入 `PAYMENT_LINK` 開始收款。

---

## 檔案結構

```text
.
├── .github/workflows/agent.yml   # 每 3 小時排程 + 手動觸發 + 自動 commit state.json & docs/
├── main.py                       # Telegram 派單路由、Gemini 免費版自動重試/降級引擎
├── factory.py                    # 微工具自動工廠（生成 HTML 工具、銷售文案與商店首頁）
├── docs/                         # GitHub Pages 發布目錄
│   ├── index.html                # 自動更新的工具展示商店首頁
│   ├── tools.json                # 已產出工具索引
│   └── tools/<slug>/             # 每個微工具的 index.html 與 LAUNCH_COPY.md
├── state.json                    # 記錄 last_update_id 防止重複處理
└── requirements.txt              # 輕量相依（requests、google-genai）
```
