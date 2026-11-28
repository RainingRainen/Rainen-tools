# Rainen Tools

輕量、免安裝的線上效率工具箱，所有核心運算皆於瀏覽器本地端執行，部署於 GitHub Pages。

## 線上使用

開啟工具首頁即可直接使用所有已發佈的工具（`docs/` 目錄透過 GitHub Pages 自動發佈）。

## 專案結構

```text
.
├── docs/                  # 公開發佈的靜態網頁工具與索引
│   ├── index.html         # 工具首頁
│   ├── tools.json         # 工具目錄索引
│   └── tools/<slug>/      # 各工具獨立頁面
├── main.py                # 自動化同步腳本
├── factory.py             # 工具發佈與靜態頁建置腳本
└── .github/workflows/     # 自動排程與部署設定
```

## 環境變數（GitHub Secrets）

| 變數名稱 | 必填 | 說明 |
| :--- | :---: | :--- |
| `TELEGRAM_BOT_TOKEN` | 必填 | 通知與遠端指令用 Bot Token |
| `TELEGRAM_CHAT_ID` | 必填 | 授權使用的 Chat ID |
| `GEMINI_API_KEY` | 必填 | 內容與工具輔助建置 API Key |
| `PAYMENT_LINK` | 選填 | 進階版／贊助收款連結（如 Gumroad、Buy Me a Coffee、Stripe） |
