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
CATALOG_FILE = DOCS_DIR / "tools.json"
INDEX_FILE = DOCS_DIR / "index.html"

FACTORY_SYSTEM_INSTRUCTION = """你是一位頂尖的獨立開發者與產品增長專家，擅長用單一 HTML 檔案（純 HTML + CSS + 原生 JavaScript，零外部相依、零後端成本）打造真正實用、美觀、開箱即用的網頁微工具（Micro-Tool），並撰寫高轉換率的數位商品銷售文案。

當使用者給你一個工具點子時，請嚴格按照以下三個區塊標記輸出完整成品（不要省略任何區塊，也不要用省略號偷懶）：

===METADATA_JSON===
{
  "slug": "short-english-kebab-case-name",
  "title": "繁體中文工具名稱（簡潔吸睛）",
  "tagline": "一句話說明這個工具解決什麼痛點（30字以內）",
  "summary": "2-3句功能特色說明",
  "price_suggestion": "建議定價與變現模式（例如：免費版引流 + Gumroad Pro 模板包 $9）"
}
===END_METADATA_JSON===

===HTML_START===
<!DOCTYPE html>
<html lang="zh-Hant">
...完整的單頁網頁工具程式碼...
</html>
===HTML_END===

===LAUNCH_COPY_START===
# <工具名稱> — 上架與變現套件
（包含：
1. Gumroad / LemonSqueezy 商品標題與賣點簡介（繁中 + 英文）
2. 建議定價策略（免費引流 + 付費進階版 / 源碼包）
3. 可直接複製發佈的社群貼文（Threads / X / Reddit 各一則）
4. 上架領錢的 3 個具體步驟）
===LAUNCH_COPY_END===

HTML 製作硬性要求：
1. 必須是完整可獨立執行的 HTML5 檔案（從 <!DOCTYPE html> 到 </html>），不依賴需要 build 的框架，不依賴任何需要 API Key 的後端。
2. 視覺設計要有高質感現代深色主題（Dark UI，圓角卡片、清晰按鈕、手機與桌機皆可順暢使用），繁體中文介面。
3. 核心功能必須「真的能動」：包含實用的互動操作、範例資料一鍵載入按鈕、即時計算/轉換/生成結果，以及一鍵複製或下載輸出（如 CSV / TXT / JSON / Markdown）的功能。
4. 在頁面底部加入一個乾淨的贊助／進階版 CTA 區塊（如果提示詞中有提供收款連結就直接使用該連結；沒有的話請放一個清楚標示「升級 Pro / 贊助作者」的按鈕並加上 `id="monetize-cta"` 方便之後替換）。
5. 程式碼必須乾淨無語法錯誤，所有 DOM 事件都正確綁定。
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
        # 備援：直接從輸出中抓 <!DOCTYPE html>...</html>
        html_match = re.search(
            r"(<!DOCTYPE html>.*?</html>)",
            raw_text,
            re.DOTALL | re.IGNORECASE,
        )
        if html_match:
            html_code = html_match.group(1).strip()

    if not html_code or "<html" not in html_code.lower():
        raise RuntimeError("Gemini 未回傳有效的 HTML 微工具程式碼，請再試一次或簡化需求。")

    title = metadata.get("title") or fallback_idea[:30]
    tagline = metadata.get("tagline") or "零成本自動產出的實用網頁微工具"
    summary = metadata.get("summary") or fallback_idea
    price_suggestion = metadata.get("price_suggestion") or "免費版引流 + Gumroad 付費進階包"
    slug = ensure_unique_slug(sanitize_slug(metadata.get("slug", "")))

    if not launch_copy:
        launch_copy = (
            f"# {title} — 上架與變現套件\n\n"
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
    with CATALOG_FILE.open("w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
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
        price = html.escape(str(item.get("price_suggestion", "")))
        created = html.escape(str(item.get("created_at", ""))[:10])
        cards_html.append(
            f"""      <article class="card">
        <div class="card-meta"><span>⚡ 微工具</span><span>{created}</span></div>
        <h2>{title}</h2>
        <p class="tagline">{tagline}</p>
        <p class="price">💰 {price}</p>
        <div class="actions">
          <a class="btn primary" href="./tools/{slug}/">立即試用工具 →</a>
          <a class="btn secondary" href="./tools/{slug}/LAUNCH_COPY.md">銷售文案</a>
        </div>
      </article>"""
        )

    if cards_html:
        grid_content = "\n".join(cards_html)
    else:
        grid_content = """      <div class="empty">
        <p>目前尚未產出微工具。</p>
        <p class="sub">在 Telegram 傳送 <code>/build 你的工具點子</code>，系統就會自動寫好完整網頁工具並上架到這裡！</p>
      </div>"""

    support_cta = ""
    if payment_link:
        safe_link = html.escape(payment_link, quote=True)
        support_cta = (
            f'<a class="cta-banner" href="{safe_link}" target="_blank" rel="noopener noreferrer">'
            f"🚀 喜歡這些免費小工具？前往商店解鎖完整 Pro 版 / 贊助作者 →</a>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI 微工具自動工廠 | 零成本實戰工具箱</title>
  <style>
    :root {{
      --bg: #0b1020;
      --surface: #131b31;
      --border: #243154;
      --text: #eef2ff;
      --muted: #9aa7c7;
      --accent: #4f8cff;
      --accent-hover: #3a75eb;
      --gold: #f5c542;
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
      padding: 48px 20px 72px;
    }}
    header {{
      text-align: center;
      margin-bottom: 40px;
    }}
    .badge {{
      display: inline-block;
      padding: 6px 14px;
      border-radius: 999px;
      background: rgba(79, 140, 255, 0.16);
      border: 1px solid rgba(79, 140, 255, 0.35);
      color: #a9c7ff;
      font-size: 13px;
      font-weight: 600;
      margin-bottom: 14px;
    }}
    h1 {{
      margin: 0 0 12px;
      font-size: clamp(28px, 5vw, 42px);
      letter-spacing: -0.02em;
    }}
    header p {{
      margin: 0 auto;
      max-width: 640px;
      color: var(--muted);
      font-size: 16px;
    }}
    .cta-banner {{
      display: block;
      margin: 24px auto 0;
      max-width: 560px;
      padding: 14px 20px;
      border-radius: 12px;
      background: linear-gradient(135deg, #2563eb, #7c3aed);
      color: #fff;
      text-decoration: none;
      font-weight: 700;
      text-align: center;
      box-shadow: 0 8px 24px rgba(37, 99, 235, 0.35);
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
      padding: 22px;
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
      margin: 0;
      color: var(--muted);
      font-size: 14px;
      flex: 1;
    }}
    .price {{
      margin: 4px 0 8px;
      font-size: 13px;
      color: var(--gold);
      font-weight: 600;
    }}
    .actions {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 10px 14px;
      border-radius: 10px;
      text-decoration: none;
      font-size: 14px;
      font-weight: 600;
    }}
    .btn.primary {{
      background: var(--accent);
      color: #fff;
      flex: 1;
    }}
    .btn.primary:hover {{ background: var(--accent-hover); }}
    .btn.secondary {{
      background: rgba(255, 255, 255, 0.06);
      color: var(--text);
      border: 1px solid var(--border);
    }}
    .empty {{
      grid-column: 1 / -1;
      text-align: center;
      padding: 48px 20px;
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 16px;
    }}
    .empty .sub {{ color: var(--muted); font-size: 14px; }}
    code {{
      background: rgba(255, 255, 255, 0.1);
      padding: 2px 8px;
      border-radius: 6px;
    }}
    footer {{
      margin-top: 56px;
      text-align: center;
      color: var(--muted);
      font-size: 13px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="badge">🤖 Telegram AI 微工具自動工廠</div>
      <h1>實戰微工具展示商店</h1>
      <p>透過 Telegram 派單自動生成、部署於 GitHub Pages 的零成本實用小工具集合，每個工具皆可直接試用並附完整變現上架文案。</p>
      {support_cta}
    </header>
    <main class="grid">
{grid_content}
    </main>
    <footer>Powered by Telegram AI Opportunity Agent &amp; GitHub Pages</footer>
  </div>
</body>
</html>
"""


def build_micro_tool(
    idea_text: str,
    generate_fn: Callable[[str, str, int], tuple[str, str]],
    payment_link: str = "",
) -> dict[str, Any]:
    """呼叫 Gemini 生成完整微工具與銷售文案，寫入 docs/ 並更新商店首頁。"""
    payment_hint = (
        f"作者收款／商店連結：{payment_link}（請把頁面底部的贊助或升級 Pro 按鈕直接連到這個網址，並加上 target=\"_blank\" rel=\"noopener noreferrer\"）"
        if payment_link
        else "目前尚未設定作者收款連結，請在頁面底部預留一個美觀的「升級 Pro / 贊助作者」CTA 區塊，按鈕 href 設為 \"#\" 並加上說明文字，方便作者之後替換成 Gumroad 或 Buy Me a Coffee 連結。"
    )

    user_prompt = (
        f"請幫我把以下點子打造成一個「開箱即用、真正能解決問題」的單頁網頁微工具與完整上架銷售文案：\n\n"
        f"點子需求：{idea_text}\n\n"
        f"{payment_hint}\n\n"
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

    tool_html_path = tool_dir / "index.html"
    launch_copy_path = tool_dir / "LAUNCH_COPY.md"
    tool_html_path.write_text(html_code, encoding="utf-8")
    launch_copy_path.write_text(launch_copy.strip() + "\n", encoding="utf-8")

    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    catalog_entry: dict[str, Any] = {
        "slug": slug,
        "title": meta["title"],
        "tagline": meta["tagline"],
        "summary": meta["summary"],
        "price_suggestion": meta["price_suggestion"],
        "idea": idea_text,
        "created_at": created_at,
        "mode": mode_label,
    }

    entries = [e for e in load_catalog() if e.get("slug") != slug]
    entries.insert(0, catalog_entry)
    save_catalog(entries)

    storefront_html = render_storefront_html(entries, payment_link=payment_link)
    INDEX_FILE.write_text(storefront_html, encoding="utf-8")

    return {
        **catalog_entry,
        "html_rel_path": f"docs/tools/{slug}/index.html",
        "copy_rel_path": f"docs/tools/{slug}/LAUNCH_COPY.md",
        "launch_copy_preview": launch_copy[:600],
    }
