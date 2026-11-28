from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT_DIR = Path(__file__).resolve().parent
DOCS_DIR = ROOT_DIR / "docs"
TOOLS_DIR = DOCS_DIR / "tools"
MARKETING_DIR = ROOT_DIR / "marketing"
CATALOG_FILE = DOCS_DIR / "tools.json"
INDEX_FILE = DOCS_DIR / "index.html"

BRAND_NAME = "Rainen Tools"

FACTORY_SYSTEM_INSTRUCTION = f"""你是一位頂尖的獨立開發者與 UI/UX 設計師，擅長用單一 HTML 檔案（純 HTML + CSS + 原生 JavaScript，零外部相依、零後端成本）打造真正實用、美觀、開箱即用的網頁工具，並同時撰寫高轉換率的商品上架文案。

當使用者給你一個工具點子時，請嚴格按照以下三個區塊標記輸出完整成品（不要省略任何區塊，也不要用省略號偷懶）：

===METADATA_JSON===
{{
  "slug": "short-english-kebab-case-name",
  "title": "繁體中文工具名稱（簡潔專業）",
  "tagline": "一句話說明這個工具解決什麼問題（30字以內）",
  "summary": "2-3句功能特色說明",
  "price_suggestion": "建議定價與變現模式（僅供作者參考，不會顯示在公開網頁上）"
}}
===END_METADATA_JSON===

===HTML_START===
<!DOCTYPE html>
<html lang="zh-Hant">
...完整的單頁網頁工具程式碼...
</html>
===HTML_END===

===LAUNCH_COPY_START===
# <工具名稱> — 上架與推廣文案
（包含：
1. Gumroad / LemonSqueezy 商品標題與賣點簡介（繁中 + 英文）
2. 建議定價策略（免費體驗版 + 付費進階版 / 離線模板包）
3. 可直接複製發佈的社群貼文（Threads / X / Reddit 各一則）
4. 上架收款的 3 個具體步驟）
===LAUNCH_COPY_END===

HTML 製作硬性要求：
1. 必須是完整可獨立執行的 HTML5 檔案（從 <!DOCTYPE html> 到 </html>），不依賴需要 build 的框架，不依賴任何需要 API Key 的後端。
2. 視覺設計要有高質感現代深色主題（Dark UI，圓角卡片、清晰按鈕、手機與桌機皆可順暢使用），繁體中文介面。
3. 核心功能必須「真的能動」：包含實用的互動操作、範例資料一鍵載入按鈕、即時計算/轉換/生成結果，以及一鍵複製或下載輸出（如 CSV / TXT / JSON / Markdown）的功能。
4. 【品牌與隱私要求】絕對不要在 HTML 頁面文字、標題、頁尾或程式碼註解中提及「AI 生成」、「Gemini」、「Telegram」、「機器人」、「自動工廠」等字眼；請自然使用獨立工作室品牌「{BRAND_NAME}」作為頁尾署名，並在頂部提供「← 返回工具列表」（href="../../"）連結。
5. 在頁面底部加入一個乾淨的贊助／進階版按鈕區塊（如果提示詞中有提供收款連結就直接使用該連結；沒有的話請放一個清楚的「解鎖進階版 / 支持開發者」按鈕並加上 `id="monetize-cta"` 方便之後替換）。
6. 程式碼必須乾淨無語法錯誤，所有 DOM 事件都正確綁定。
"""


def sanitize_slug(raw_slug: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (raw_slug or "").lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)[:48].strip("-")
    if not slug:
        slug = "tool-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return slug


def ensure_unique_slug(base_slug: str) -> str:
    if not (TOOLS_DIR / base_slug).exists():
        return base_slug
    counter = 2
    while (TOOLS_DIR / f"{base_slug}-{counter}").exists():
        counter += 1
    return f"{base_slug}-{counter}"


def strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    return cleaned.strip()


def extract_block(text: str, start_marker: str, end_marker: str) -> str:
    pattern = re.compile(
        re.escape(start_marker) + r"(.*?)" + re.escape(end_marker),
        re.DOTALL,
    )
    match = pattern.search(text)
    if match:
        return strip_code_fences(match.group(1))
    return ""


def parse_factory_output(raw_text: str, fallback_idea: str) -> tuple[dict[str, str], str, str]:
    meta_raw = extract_block(raw_text, "===METADATA_JSON===", "===END_METADATA_JSON===")
    html_code = extract_block(raw_text, "===HTML_START===", "===HTML_END===")
    launch_copy = extract_block(raw_text, "===LAUNCH_COPY_START===", "===LAUNCH_COPY_END===")

    metadata: dict[str, str] = {}
    if meta_raw:
        try:
            parsed = json.loads(meta_raw)
            if isinstance(parsed, dict):
                metadata = {str(k): str(v).strip() for k, v in parsed.items() if v is not None}
        except json.JSONDecodeError:
            pass

    if not html_code:
        html_match = re.search(
            r"(<!DOCTYPE html>.*?</html>)",
            raw_text,
            re.DOTALL | re.IGNORECASE,
        )
        if html_match:
            html_code = html_match.group(1).strip()

    if not html_code or "<html" not in html_code.lower():
        raise RuntimeError("未產出有效的 HTML 工具程式碼，請再試一次或簡化需求。")

    title = metadata.get("title") or fallback_idea[:30]
    tagline = metadata.get("tagline") or "輕量實用的線上效率工具"
    summary = metadata.get("summary") or tagline
    price_suggestion = metadata.get("price_suggestion") or "免費版體驗 + Gumroad Pro 進階包"
    slug = ensure_unique_slug(sanitize_slug(metadata.get("slug", "")))

    if not launch_copy:
        launch_copy = (
            f"# {title} — 上架與推廣文案\n\n"
            f"## 一句話介紹\n{tagline}\n\n"
            f"## 功能簡介\n{summary}\n\n"
            f"## 建議變現策略\n{price_suggestion}\n"
        )

    normalized_meta = {
        "slug": slug,
        "title": title,
        "tagline": tagline,
        "summary": summary,
        "price_suggestion": price_suggestion,
    }
    return normalized_meta, html_code, launch_copy


def load_catalog() -> list[dict[str, Any]]:
    if not CATALOG_FILE.exists():
        return []
    try:
        with CATALOG_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_catalog(entries: list[dict[str, Any]]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    # 公開目錄僅保存對外展示的安全欄位，不寫入內部 prompt 或模型資訊
    public_entries = [
        {
            "slug": e.get("slug", ""),
            "title": e.get("title", ""),
            "tagline": e.get("tagline", ""),
            "summary": e.get("summary", ""),
            "created_at": e.get("created_at", ""),
        }
        for e in entries
    ]
    with CATALOG_FILE.open("w", encoding="utf-8") as f:
        json.dump(public_entries, f, ensure_ascii=False, indent=2)
        f.write("\n")


def render_storefront_html(
    entries: list[dict[str, Any]],
    payment_link: str = "",
) -> str:
    cards_html = []
    for item in entries:
        slug = html.escape(str(item.get("slug", "")), quote=True)
        title = html.escape(str(item.get("title", "未命名工具")))
        tagline = html.escape(str(item.get("tagline", "")))
        created = html.escape(str(item.get("created_at", ""))[:10])
        cards_html.append(
            f"""      <article class="card">
        <div class="card-meta"><span>Web Utility</span><span>{created}</span></div>
        <h2>{title}</h2>
        <p class="tagline">{tagline}</p>
        <div class="actions">
          <a class="btn primary" href="./tools/{slug}/">開啟工具 →</a>
        </div>
      </article>"""
        )

    if cards_html:
        grid_content = "\n".join(cards_html)
    else:
        grid_content = """      <div class="empty">
        <p>工具箱即將上線，敬請期待。</p>
        <p class="sub">我們正在整理第一批實用的免安裝線上效率工具。</p>
      </div>"""

    support_cta = ""
    if payment_link:
        safe_link = html.escape(payment_link, quote=True)
        support_cta = (
            f'<a class="cta-banner" href="{safe_link}" target="_blank" rel="noopener noreferrer">'
            f"解鎖完整 Pro 工具包 / 支持開發者 →</a>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{BRAND_NAME} | 輕量高效線上工具箱</title>
  <style>
    :root {{
      --bg: #0b1020;
      --surface: #131b31;
      --border: #243154;
      --text: #eef2ff;
      --muted: #9aa7c7;
      --accent: #4f8cff;
      --accent-hover: #3a75eb;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang TC", "Noto Sans TC", sans-serif;
      background: radial-gradient(circle at top, #152142 0%, var(--bg) 60%);
      color: var(--text);
      min-height: 100vh;
      line-height: 1.6;
    }}
    .container {{
      max-width: 1040px;
      margin: 0 auto;
      padding: 56px 20px 72px;
    }}
    header {{
      text-align: center;
      margin-bottom: 44px;
    }}
    .badge {{
      display: inline-block;
      padding: 6px 14px;
      border-radius: 999px;
      background: rgba(79, 140, 255, 0.14);
      border: 1px solid rgba(79, 140, 255, 0.32);
      color: #a9c7ff;
      font-size: 13px;
      font-weight: 600;
      letter-spacing: 0.03em;
      margin-bottom: 14px;
    }}
    h1 {{
      margin: 0 0 12px;
      font-size: clamp(28px, 5vw, 42px);
      letter-spacing: -0.02em;
    }}
    header p {{
      margin: 0 auto;
      max-width: 600px;
      color: var(--muted);
      font-size: 16px;
    }}
    .cta-banner {{
      display: inline-block;
      margin-top: 24px;
      padding: 13px 24px;
      border-radius: 12px;
      background: linear-gradient(135deg, #2563eb, #4f46e5);
      color: #fff;
      text-decoration: none;
      font-weight: 600;
      box-shadow: 0 8px 24px rgba(37, 99, 235, 0.32);
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
      gap: 20px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 24px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      transition: transform 0.15s ease, border-color 0.15s ease;
    }}
    .card:hover {{
      transform: translateY(-3px);
      border-color: var(--accent);
    }}
    .card-meta {{
      display: flex;
      justify-content: space-between;
      font-size: 12px;
      color: var(--muted);
    }}
    .card h2 {{
      margin: 0;
      font-size: 20px;
      line-height: 1.35;
    }}
    .tagline {{
      margin: 0 0 8px;
      color: var(--muted);
      font-size: 14px;
      flex: 1;
    }}
    .actions {{
      display: flex;
      gap: 10px;
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 10px 16px;
      border-radius: 10px;
      text-decoration: none;
      font-size: 14px;
      font-weight: 600;
    }}
    .btn.primary {{
      background: var(--accent);
      color: #fff;
      width: 100%;
    }}
    .btn.primary:hover {{ background: var(--accent-hover); }}
    .empty {{
      grid-column: 1 / -1;
      text-align: center;
      padding: 56px 20px;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 16px;
    }}
    .empty .sub {{ color: var(--muted); font-size: 14px; }}
    footer {{
      margin-top: 64px;
      text-align: center;
      color: var(--muted);
      font-size: 13px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="badge">{BRAND_NAME}</div>
      <h1>輕量高效的免安裝線上工具箱</h1>
      <p>專為日常工作與數據整理設計的實用網頁小工具，打開瀏覽器即可直接使用，所有運算皆在本地端完成。</p>
      {support_cta}
    </header>
    <main class="grid">
{grid_content}
    </main>
    <footer>&copy; 2026 {BRAND_NAME}. All rights reserved.</footer>
  </div>
</body>
</html>
"""


def build_micro_tool(
    idea_text: str,
    generate_fn: Callable[[str, str, int], tuple[str, str]],
    payment_link: str = "",
) -> dict[str, Any]:
    """生成完整工具與行銷文案：公開網頁放 docs/，內部銷售文案放 marketing/（不發佈到公開網站）。"""
    payment_hint = (
        f"開發者收款／商店連結：{payment_link}（請把頁面底部的支持或進階版按鈕直接連到這個網址，並加上 target=\"_blank\" rel=\"noopener noreferrer\"）"
        if payment_link
        else "目前尚未設定收款連結，請在頁面底部預留一個低調有質感的「解鎖進階版 / 支持開發者」按鈕，href 設為 \"#\" 並加上 id=\"monetize-cta\"。"
    )

    user_prompt = (
        f"請把以下需求打造成一個「開箱即用、設計精美、真正能解決問題」的單頁網頁工具，並同時撰寫上架銷售文案：\n\n"
        f"需求：{idea_text}\n\n"
        f"{payment_hint}\n\n"
        f"注意：公開 HTML 頁面絕對不要出現 AI、Gemini、Telegram、機器人、自動生成等字眼，署名統一使用 {BRAND_NAME}。\n"
        "請務必嚴格使用 ===METADATA_JSON===、===HTML_START===、===LAUNCH_COPY_START=== 三組標記輸出完整內容。"
    )

    raw_output, mode_label = generate_fn(
        FACTORY_SYSTEM_INSTRUCTION,
        user_prompt,
        8192,
    )

    meta, html_code, launch_copy = parse_factory_output(raw_output, idea_text)
    slug = meta["slug"]

    tool_dir = TOOLS_DIR / slug
    tool_dir.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / ".nojekyll").touch()

    marketing_dir = MARKETING_DIR / slug
    marketing_dir.mkdir(parents=True, exist_ok=True)

    tool_html_path = tool_dir / "index.html"
    launch_copy_path = marketing_dir / "LAUNCH_COPY.md"
    tool_html_path.write_text(html_code, encoding="utf-8")
    launch_copy_path.write_text(launch_copy.strip() + "\n", encoding="utf-8")

    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    catalog_entry: dict[str, Any] = {
        "slug": slug,
        "title": meta["title"],
        "tagline": meta["tagline"],
        "summary": meta["summary"],
        "created_at": created_at,
    }

    entries = [e for e in load_catalog() if e.get("slug") != slug]
    entries.insert(0, catalog_entry)
    save_catalog(entries)

    storefront_html = render_storefront_html(entries, payment_link=payment_link)
    INDEX_FILE.write_text(storefront_html, encoding="utf-8")

    return {
        **catalog_entry,
        "price_suggestion": meta["price_suggestion"],
        "mode": mode_label,
        "html_rel_path": f"docs/tools/{slug}/index.html",
        "copy_rel_path": f"marketing/{slug}/LAUNCH_COPY.md",
        "launch_copy_preview": launch_copy[:600],
    }
