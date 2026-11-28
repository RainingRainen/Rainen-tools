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

FACTORY_SYSTEM_INSTRUCTION = f"""You are a senior indie maker, product designer, and conversion copywriter.
You specialize in building fast, zero-dependency, single-file web utilities (pure HTML + CSS + vanilla JavaScript, 100% client-side, zero backend cost) targeted at the global English-speaking market (US/EU productivity, indie hackers, creators, and freelancers), plus high-converting Gumroad/Product Hunt launch copy.

IMPORTANT LANGUAGE RULE:
Even if the user's request is written in Chinese or another language, ALL outputs — metadata, UI labels, placeholders, sample data, code comments, and launch copy — MUST be written in crisp, natural, idiomatic native English. Do NOT include any Chinese characters anywhere in the output.

When given a tool idea, output ALL three sections using the exact markers below (never omit a section or truncate with placeholders):

===METADATA_JSON===
{{
  "slug": "short-english-kebab-case-name",
  "title": "Concise, catchy English tool name",
  "tagline": "One-sentence value proposition under 80 characters",
  "summary": "2-3 sentences highlighting the core features and privacy-first browser execution.",
  "price_suggestion": "Suggested pricing & monetization angle (e.g., Free web demo + $9 Gumroad Pro Offline Pack)"
}}
===END_METADATA_JSON===

===HTML_START===
<!DOCTYPE html>
<html lang="en">
...complete single-file HTML5 web utility...
</html>
===HTML_END===

===LAUNCH_COPY_START===
# <Tool Name> — English Launch & Monetization Kit
Include:
1. Gumroad / LemonSqueezy Product Title, Tagline, and Full Product Description (benefit-driven, ready to paste)
2. Pricing Strategy (Free web utility lead magnet + Paid Pro / Bundle / Source Pack)
3. Ready-to-post launch copy for:
   - X (Twitter) launch thread/post
   - Reddit (r/SideProject / r/InternetIsBeautiful style — authentic, non-spammy)
   - Product Hunt tagline & first maker comment
4. 3 concrete next steps to publish and start collecting payments
===LAUNCH_COPY_END===

STRICT HTML REQUIREMENTS:
1. Must be a complete, standalone HTML5 document (`<!DOCTYPE html>` through `</html>`) with `<html lang="en">`, zero build step, and zero backend/API keys required.
2. Sleek, modern dark UI (rounded cards, crisp typography, responsive on desktop and mobile, polished micro-interactions).
3. Real, genuinely working functionality: interactive controls, a "Load Sample Data" button with realistic English sample data, live preview/processing, and one-click Copy and Download output (CSV / TXT / JSON / Markdown as appropriate).
4. BRANDING & STEALTH RULE: NEVER mention "AI", "AI-generated", "Gemini", "LLM", "Telegram", "bot", or "auto-generated" anywhere in the HTML, visible text, metadata, or code comments. Present the product authentically under the indie studio brand "{BRAND_NAME}", include a subtle "← All Tools" link (`href="../../"`) in the header, and include `&copy; 2026 {BRAND_NAME}. All rights reserved.` in the footer.
5. Include a tasteful, high-converting monetization CTA card near the bottom ("Unlock Pro / Support the Maker" with `id="monetize-cta"`, wired to the provided payment link if given, or `href="#"` if not yet configured).
6. Clean, bug-free vanilla JavaScript with all DOM handlers properly wired.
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


def extract_block(
    text: str, start_marker: str, end_marker: str, allow_eof: bool = False
) -> str:
    pattern = re.compile(
        re.escape(start_marker) + r"(.*?)" + re.escape(end_marker),
        re.DOTALL,
    )
    match = pattern.search(text)
    if match:
        return strip_code_fences(match.group(1))
    if allow_eof and start_marker in text:
        after = text.split(start_marker, 1)[1]
        return strip_code_fences(after)
    return ""


def parse_factory_output(raw_text: str, fallback_idea: str) -> tuple[dict[str, str], str, str]:
    meta_raw = extract_block(raw_text, "===METADATA_JSON===", "===END_METADATA_JSON===")
    html_code = extract_block(raw_text, "===HTML_START===", "===HTML_END===")
    launch_copy = extract_block(
        raw_text,
        "===LAUNCH_COPY_START===",
        "===LAUNCH_COPY_END===",
        allow_eof=True,
    )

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
        raise RuntimeError("Failed to generate valid HTML tool code. Please try again.")

    title = metadata.get("title") or "Web Utility"
    tagline = metadata.get("tagline") or "Fast, browser-native productivity utility."
    summary = metadata.get("summary") or tagline
    price_suggestion = metadata.get("price_suggestion") or "Free web utility + $9 Gumroad Pro Pack"
    slug = ensure_unique_slug(sanitize_slug(metadata.get("slug", "")))

    if not launch_copy:
        launch_copy = (
            f"# {title} — Launch & Monetization Kit\n\n"
            f"## Tagline\n{tagline}\n\n"
            f"## Product Overview\n{summary}\n\n"
            f"## Suggested Monetization\n{price_suggestion}\n"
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
        title = html.escape(str(item.get("title", "Untitled Utility")))
        tagline = html.escape(str(item.get("tagline", "")))
        created = html.escape(str(item.get("created_at", ""))[:10])
        cards_html.append(
            f"""      <article class="card">
        <div class="card-meta"><span>Web Utility</span><span>{created}</span></div>
        <h2>{title}</h2>
        <p class="tagline">{tagline}</p>
        <div class="actions">
          <a class="btn primary" href="./tools/{slug}/">Open Tool &rarr;</a>
        </div>
      </article>"""
        )

    if cards_html:
        grid_content = "\n".join(cards_html)
    else:
        grid_content = """      <div class="empty">
        <p>New utilities are launching soon.</p>
        <p class="sub">Check back shortly for fast, privacy-first web tools that run directly in your browser.</p>
      </div>"""

    support_cta = ""
    if payment_link:
        safe_link = html.escape(payment_link, quote=True)
        support_cta = (
            f'<a class="cta-banner" href="{safe_link}" target="_blank" rel="noopener noreferrer">'
            f"Unlock the Pro Bundle / Support the Maker &rarr;</a>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{BRAND_NAME} | Fast, Browser-Native Micro-Utilities</title>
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
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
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
      font-size: clamp(28px, 5vw, 44px);
      letter-spacing: -0.025em;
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
      text-transform: uppercase;
      letter-spacing: 0.04em;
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
      <h1>Fast, Browser-Native Micro-Utilities</h1>
      <p>Clean, zero-install web tools built for everyday productivity and data workflows. Everything runs locally in your browser &mdash; your data never leaves your device.</p>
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
    """Generate a 100% English web utility in docs/ and English launch copy in marketing/."""
    payment_hint = (
        f'Maker payment/store link: {payment_link} (wire the bottom Pro/Support CTA button directly to this URL with target="_blank" rel="noopener noreferrer").'
        if payment_link
        else 'No payment link is configured yet. Include a clean bottom CTA button ("Unlock Pro / Support the Maker") with href="#" and id="monetize-cta".'
    )

    user_prompt = (
        f"Build a polished, genuinely working single-file English web utility and full English launch copy for the following idea:\n\n"
        f"Idea: {idea_text}\n\n"
        f"{payment_hint}\n\n"
        f"CRITICAL: Everything in the metadata, HTML UI, sample data, comments, and launch copy MUST be 100% natural English (zero Chinese characters). "
        f"NEVER mention AI, Gemini, Telegram, bots, or auto-generation anywhere; brand it cleanly as {BRAND_NAME}.\n"
        "Use the exact ===METADATA_JSON===, ===HTML_START===, and ===LAUNCH_COPY_START=== markers."
    )

    raw_output, mode_label = generate_fn(
        FACTORY_SYSTEM_INSTRUCTION,
        user_prompt,
        16384,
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
