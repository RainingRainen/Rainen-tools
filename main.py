from __future__ import annotations

import html
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
from google import genai
from google.genai import types

from factory import build_micro_tool, load_catalog

STATE_FILE = Path(__file__).resolve().parent / "state.json"
TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"
TELEGRAM_MAX_MESSAGE_LENGTH = 4000
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
FALLBACK_FREE_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

OPPORTUNITY_SYSTEM_INSTRUCTION = """你是一位專注於「零成本變現、獨立開發、懸賞任務與微工具套利」的實戰派商業機會研究員。
當使用者提供一個主題、技能、領域或任務指令時，請結合可用搜尋工具或最新公開資訊，找出 3 個「零成本、門檻低、今天就能動手」的具體變現機會、懸賞（Bounty）或小工具點子。

輸出規則：
1. 全程使用繁體中文，語氣精練直接，不要廢話與空泛建議。
2. 不要使用 Markdown 語法（例如 **、##、```），改用純文字、項目符號（•）與中文括號【】排版，確保在 Telegram 手機版好讀。
3. 每個機會必須嚴格包含以下三個欄位：
   【機會來源】明確寫出平台名稱、社群、懸賞來源或真實需求痛點
   【變現邏輯】說明如何零成本切入、收費或獲利方式、預估潛力
   【第一步行動】具體到今天 30 分鐘內就能完成的第一個動作
4. 若某個領域近期有真實的公開懸賞、免費競賽、需求缺口或熱門趨勢，優先列出。
5. 總字數控制在 1200 字以內。
"""

BUILD_PREFIX_PATTERN = re.compile(
    r"^(?:/build|/make|build\s*:|做一個|幫我做一個|幫我做|開發一個|打造一個)\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)


def get_required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少必要環境變數：{name}")
    return value


def get_repo_urls() -> tuple[str, str]:
    """回傳 (github_repo_url, github_pages_base_url)。"""
    repo = os.getenv("GITHUB_REPOSITORY", "").strip()
    if "/" not in repo:
        return "", ""
    owner, name = repo.split("/", 1)
    repo_url = f"https://github.com/{owner}/{name}"
    pages_url = f"https://{owner.lower()}.github.io/{name}"
    return repo_url, pages_url


def load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return {"last_update_id": 0}
    try:
        with STATE_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"last_update_id": 0}
        return {"last_update_id": int(data.get("last_update_id", 0))}
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        print(f"[WARN] 讀取 state.json 失敗，將重設狀態：{exc}")
        return {"last_update_id": 0}


def save_state(last_update_id: int) -> None:
    payload = {"last_update_id": int(last_update_id)}
    with STATE_FILE.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


def telegram_request(token: str, method: str, payload: dict[str, Any]) -> dict[str, Any]:
    url = TELEGRAM_API_BASE.format(token=token, method=method)
    response = requests.post(url, json=payload, timeout=30)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API {method} 呼叫失敗：{data}")
    return data


def fetch_updates(token: str, last_update_id: int) -> list[dict[str, Any]]:
    payload: dict[str, Any] = {
        "timeout": 0,
        "allowed_updates": ["message"],
    }
    if last_update_id > 0:
        payload["offset"] = last_update_id + 1

    data = telegram_request(token, "getUpdates", payload)
    return data.get("result", [])


def extract_latest_task(
    updates: list[dict[str, Any]], target_chat_id: str
) -> tuple[int | None, str | None]:
    """回傳 (最新 update_id, 來自目標 CHAT_ID 的最新任務文字)。"""
    if not updates:
        return None, None

    max_update_id = max(int(u["update_id"]) for u in updates if "update_id" in u)
    latest_task: str | None = None

    for update in sorted(updates, key=lambda u: int(u.get("update_id", 0))):
        message = update.get("message")
        if not isinstance(message, dict):
            continue

        chat = message.get("chat", {})
        chat_id = str(chat.get("id", "")).strip()
        if chat_id != target_chat_id:
            continue

        text = (message.get("text") or "").strip()
        if not text:
            continue

        latest_task = text

    return max_update_id, latest_task


def extract_grounding_sources(response: Any, max_sources: int = 5) -> list[tuple[str, str]]:
    """從 Gemini Search Grounding metadata 提取參考來源 (title, uri)。"""
    sources: list[tuple[str, str]] = []
    seen_uris: set[str] = set()

    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return sources

    metadata = getattr(candidates[0], "grounding_metadata", None)
    if not metadata:
        return sources

    chunks = getattr(metadata, "grounding_chunks", None) or []
    for chunk in chunks:
        web = getattr(chunk, "web", None)
        if not web:
            continue
        uri = (getattr(web, "uri", None) or "").strip()
        title = (getattr(web, "title", None) or "").strip() or "參考來源"
        if uri and uri not in seen_uris:
            seen_uris.add(uri)
            sources.append((title, uri))
        if len(sources) >= max_sources:
            break

    return sources


def is_fallback_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if code in {404, 429, 500, 502, 503, 504}:
        return True
    msg = str(exc).upper()
    return any(
        marker in msg
        for marker in (
            "429",
            "RESOURCE_EXHAUSTED",
            "404",
            "NOT_FOUND",
            "503",
            "UNAVAILABLE",
            "500",
            "INTERNAL",
            "DEADLINE_EXCEEDED",
        )
    )


def is_transient_overload(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if code in {500, 502, 503, 504}:
        return True
    msg = str(exc).upper()
    return any(marker in msg for marker in ("503", "UNAVAILABLE", "HIGH DEMAND", "OVERLOADED"))


def fetch_free_bounty_leads(max_items: int = 5) -> list[tuple[str, str]]:
    """從免金鑰公開 API（GitHub Bounties）補充即時開源懸賞線索，失敗則靜默略過。"""
    leads: list[tuple[str, str]] = []
    try:
        resp = requests.get(
            "https://api.github.com/search/issues",
            params={
                "q": "label:bounty state:open",
                "sort": "updated",
                "order": "desc",
                "per_page": max_items,
            },
            headers={"Accept": "application/vnd.github+json"},
            timeout=8,
        )
        if resp.ok:
            for item in resp.json().get("items", [])[:max_items]:
                title = (item.get("title") or "").strip()
                url = (item.get("html_url") or "").strip()
                if title and url:
                    leads.append((f"[GitHub Bounty] {title}", url))
    except Exception as exc:
        print(f"[WARN] 無法取得公開懸賞補充資料（略過）：{exc}")
    return leads


def call_gemini_free_models(
    api_key: str,
    system_instruction: str,
    user_prompt: str,
    max_output_tokens: int = 8192,
) -> tuple[str, str]:
    """使用免費版模型順序呼叫 Gemini（自動重試 503 與降級備援模型）。"""
    client = genai.Client(api_key=api_key)
    models = [GEMINI_MODEL] + [m for m in FALLBACK_FREE_MODELS if m != GEMINI_MODEL]
    last_error: Exception | None = None

    for model_name in models:
        mode_label = f"{model_name}（微工具工廠）"
        print(f"[INFO] 嘗試呼叫 Gemini：{mode_label}...")
        for retry_idx in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=0.6,
                        max_output_tokens=max_output_tokens,
                    ),
                )
                text = (response.text or "").strip()
                if not text:
                    raise RuntimeError("Gemini API 回傳內容為空。")
                return text, mode_label
            except Exception as exc:
                last_error = exc
                if is_transient_overload(exc) and retry_idx == 0:
                    print(f"[WARN] {mode_label} 暫時滿載（503），3 秒後重試一次...")
                    time.sleep(3)
                    continue
                if is_fallback_error(exc):
                    print(f"[WARN] {mode_label} 無法使用，切換備援模型：{exc}")
                    break
                raise

    raise RuntimeError(f"所有 Gemini 模型皆呼叫失敗，最後錯誤：{last_error}")


def generate_opportunity_report(
    api_key: str, task_text: str
) -> tuple[str, list[tuple[str, str]], str]:
    client = genai.Client(api_key=api_key)

    base_prompt = (
        f"我的任務需求如下：\n{task_text}\n\n"
        "請針對這項任務，找出 3 個最值得立刻嘗試的「零成本、具體可執行」"
        "變現機會、懸賞任務或小工具點子，並依規定格式整理成精簡報告。"
    )

    attempts: list[tuple[str, bool]] = [
        (GEMINI_MODEL, True),
        (GEMINI_MODEL, False),
    ]
    for fallback_model in FALLBACK_FREE_MODELS:
        if fallback_model != GEMINI_MODEL:
            attempts.append((fallback_model, False))

    free_leads_cache: list[tuple[str, str]] | None = None
    last_error: Exception | None = None

    for model_name, use_search in attempts:
        mode_label = (
            f"{model_name} + Google Search Grounding"
            if use_search
            else f"{model_name}（免費版模式）"
        )
        print(f"[INFO] 嘗試呼叫 Gemini：{mode_label}...")

        prompt = base_prompt
        extra_sources: list[tuple[str, str]] = []
        config_kwargs: dict[str, Any] = {
            "system_instruction": OPPORTUNITY_SYSTEM_INSTRUCTION,
            "temperature": 0.7,
        }

        if use_search:
            config_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
        else:
            if free_leads_cache is None:
                free_leads_cache = fetch_free_bounty_leads()
            if free_leads_cache:
                extra_sources = free_leads_cache
                leads_text = "\n".join(
                    f"- {title} ({url})" for title, url in free_leads_cache
                )
                prompt = (
                    f"{base_prompt}\n\n"
                    f"以下為近期公開開源懸賞參考線索（若與任務相關可納入，不相關可自行補充更貼切的機會）：\n"
                    f"{leads_text}"
                )

        max_retries = 2 if not use_search else 1
        for retry_idx in range(max_retries):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                report_text = (response.text or "").strip()
                if not report_text:
                    raise RuntimeError("Gemini API 回傳內容為空。")

                sources = extract_grounding_sources(response) if use_search else extra_sources
                return report_text, sources, mode_label
            except Exception as exc:
                last_error = exc
                if is_transient_overload(exc) and retry_idx + 1 < max_retries:
                    print(f"[WARN] {mode_label} 暫時滿載（503），3 秒後重試一次...")
                    time.sleep(3)
                    continue
                if is_fallback_error(exc):
                    print(f"[WARN] {mode_label} 無法使用（配額/尖峰/模型限制），切換下一個方案：{exc}")
                    break
                raise

    raise RuntimeError(f"所有 Gemini 方案皆呼叫失敗，最後錯誤：{last_error}")


def split_message(text: str, max_length: int = TELEGRAM_MAX_MESSAGE_LENGTH) -> list[str]:
    if len(text) <= max_length:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_length:
        split_at = remaining.rfind("\n", 0, max_length)
        if split_at <= 0:
            split_at = max_length
        chunks.append(remaining[:split_at].rstrip())
        remaining = remaining[split_at:].lstrip("\n")

    if remaining:
        chunks.append(remaining)
    return chunks


def send_telegram_message(
    token: str,
    chat_id: str,
    text: str,
    parse_mode: str | None = None,
    fallback_text: str | None = None,
) -> None:
    chunks = split_message(text)
    try:
        for chunk in chunks:
            payload: dict[str, Any] = {
                "chat_id": chat_id,
                "text": chunk,
                "disable_web_page_preview": True,
            }
            if parse_mode:
                payload["parse_mode"] = parse_mode
            telegram_request(token, "sendMessage", payload)
    except Exception:
        if parse_mode:
            plain = fallback_text if fallback_text is not None else text
            for chunk in split_message(plain):
                telegram_request(
                    token,
                    "sendMessage",
                    {
                        "chat_id": chat_id,
                        "text": chunk,
                        "disable_web_page_preview": True,
                    },
                )
        else:
            raise


def format_report_plain(
    task_text: str,
    report_text: str,
    sources: list[tuple[str, str]],
    mode_label: str,
) -> str:
    parts = [f"🎯 任務派單回報\n📌 任務：{task_text}\n🤖 模式：{mode_label}\n\n{report_text}"]
    if sources:
        links = "\n".join(f"• {title}: {uri}" for title, uri in sources)
        parts.append(f"\n\n🔎 參考來源\n{links}")
    parts.append("\n\n🛠️ 想直接把某個點子做成上線成品？直接傳送：\n/build <貼上你想做的工具點子>")
    return "".join(parts)


def format_report_html(
    task_text: str,
    report_text: str,
    sources: list[tuple[str, str]],
    mode_label: str,
) -> str:
    header = (
        f"🎯 <b>任務派單回報</b>\n"
        f"📌 任務：{html.escape(task_text)}\n"
        f"🤖 模式：{html.escape(mode_label)}\n\n"
    )
    body = html.escape(report_text)

    footer = ""
    if sources:
        links = "\n".join(
            f'• <a href="{html.escape(uri, quote=True)}">{html.escape(title)}</a>'
            for title, uri in sources
        )
        footer = f"\n\n🔎 <b>參考來源</b>\n{links}"

    tip = "\n\n🛠️ 想直接把某個點子做成成品並上線？直接回覆：\n<code>/build 你的工具點子</code>"
    return f"{header}{body}{footer}{tip}"


def format_factory_result_messages(
    result: dict[str, Any], repo_url: str, pages_url: str, has_payment_link: bool
) -> tuple[str, str]:
    slug = result["slug"]
    title = result["title"]
    tagline = result["tagline"]
    price = result["price_suggestion"]
    mode = result["mode"]
    html_rel = result["html_rel_path"]
    copy_rel = result["copy_rel_path"]

    demo_url = f"{pages_url}/tools/{slug}/" if pages_url else html_rel
    store_url = f"{pages_url}/" if pages_url else "docs/index.html"
    copy_url = f"{repo_url}/blob/main/{copy_rel}" if repo_url else copy_rel
    code_url = f"{repo_url}/blob/main/{html_rel}" if repo_url else html_rel

    payment_tip = (
        "已自動嵌入你的 PAYMENT_LINK 收款按鈕。"
        if has_payment_link
        else "還沒設收款連結？去 GitHub Secrets 新增 PAYMENT_LINK（Gumroad / Buy Me a Coffee 網址），之後每個工具都會自動掛上你的收款按鈕！"
    )

    html_msg = (
        f"🏭 <b>微工具自動工廠 — 成品已產出！</b>\n\n"
        f"📦 名稱：<b>{html.escape(title)}</b>\n"
        f"✨ 定位：{html.escape(tagline)}\n"
        f"💰 建議變現：{html.escape(price)}\n"
        f"🤖 模式：{html.escape(mode)}\n\n"
        f"🔗 <b>成品與上架檔案</b>（push 後約 1 分鐘生效）\n"
        f'• 線上 Demo：<a href="{html.escape(demo_url, quote=True)}">{html.escape(demo_url)}</a>\n'
        f'• 工具總商店：<a href="{html.escape(store_url, quote=True)}">{html.escape(store_url)}</a>\n'
        f'• 銷售與社群文案：<a href="{html.escape(copy_url, quote=True)}">LAUNCH_COPY.md</a>\n'
        f'• 完整原始碼：<a href="{html.escape(code_url, quote=True)}">index.html</a>\n\n'
        f"🚀 <b>下一步領錢動作</b>\n"
        f"1. 點開 Demo 測試功能是否順手。\n"
        f"2. 打開 LAUNCH_COPY.md 複製銷售頁文案，上架 Gumroad / LemonSqueezy 或貼到社群導流。\n"
        f"3. {html.escape(payment_tip)}"
    )

    plain_msg = (
        f"🏭 微工具自動工廠 — 成品已產出！\n\n"
        f"📦 名稱：{title}\n"
        f"✨ 定位：{tagline}\n"
        f"💰 建議變現：{price}\n"
        f"🤖 模式：{mode}\n\n"
        f"🔗 成品與上架檔案：\n"
        f"• 線上 Demo：{demo_url}\n"
        f"• 工具總商店：{store_url}\n"
        f"• 銷售與社群文案：{copy_url}\n"
        f"• 完整原始碼：{code_url}\n\n"
        f"🚀 下一步領錢動作：\n"
        f"1. 點開 Demo 測試功能。\n"
        f"2. 打開 LAUNCH_COPY.md 複製文案上架 Gumroad 或發社群導流。\n"
        f"3. {payment_tip}"
    )
    return html_msg, plain_msg


def parse_build_idea(task_text: str) -> str | None:
    match = BUILD_PREFIX_PATTERN.match(task_text.strip())
    if not match:
        return None
    idea = match.group(1).strip()
    return idea if idea else None


def handle_list_command(
    telegram_token: str, telegram_chat_id: str, repo_url: str, pages_url: str
) -> None:
    entries = load_catalog()
    if not entries:
        send_telegram_message(
            telegram_token,
            telegram_chat_id,
            "📦 目前還沒有已產出的微工具。\n\n直接傳送：/build <你的工具點子> 來打造第一個成品！",
        )
        return

    lines = ["🏪 <b>已產出的微工具清單</b>\n"]
    plain_lines = ["🏪 已產出的微工具清單\n"]
    for idx, item in enumerate(entries[:15], start=1):
        slug = item.get("slug", "")
        title = item.get("title", slug)
        demo = f"{pages_url}/tools/{slug}/" if pages_url else f"docs/tools/{slug}/index.html"
        copy_link = (
            f"{repo_url}/blob/main/docs/tools/{slug}/LAUNCH_COPY.md"
            if repo_url
            else f"docs/tools/{slug}/LAUNCH_COPY.md"
        )
        lines.append(
            f'{idx}. <b>{html.escape(title)}</b>\n'
            f'   • <a href="{html.escape(demo, quote=True)}">試用 Demo</a> | '
            f'<a href="{html.escape(copy_link, quote=True)}">銷售文案</a>'
        )
        plain_lines.append(f"{idx}. {title}\n   • Demo: {demo}\n   • 文案: {copy_link}")

    if pages_url:
        lines.append(f'\n🌐 總商店首頁：<a href="{html.escape(pages_url, quote=True)}/">{html.escape(pages_url)}/</a>')
        plain_lines.append(f"\n🌐 總商店首頁：{pages_url}/")

    send_telegram_message(
        telegram_token,
        telegram_chat_id,
        "\n".join(lines),
        parse_mode="HTML",
        fallback_text="\n".join(plain_lines),
    )


def main() -> int:
    telegram_token = get_required_env("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = get_required_env("TELEGRAM_CHAT_ID")
    gemini_api_key = get_required_env("GEMINI_API_KEY")
    payment_link = os.getenv("PAYMENT_LINK", "").strip()
    repo_url, pages_url = get_repo_urls()

    state = load_state()
    last_update_id = state["last_update_id"]
    print(f"[INFO] 載入狀態：last_update_id={last_update_id}")

    updates = fetch_updates(telegram_token, last_update_id)
    if not updates:
        print("[INFO] 沒有新的 Telegram 訊息，結束執行。")
        return 0

    max_update_id, latest_task = extract_latest_task(updates, telegram_chat_id)
    if max_update_id is None:
        print("[INFO] 未取得有效的 update_id，結束執行。")
        return 0

    if not latest_task:
        print(
            f"[INFO] 收到 {len(updates)} 筆更新，但沒有來自指定 CHAT_ID 的文字任務。"
            f"更新 last_update_id -> {max_update_id}"
        )
        save_state(max_update_id)
        return 0

    lower_cmd = latest_task.lower().strip()

    if lower_cmd in {"/start", "/help"}:
        help_text = (
            "🤖 Telegram AI 派單找機會 + 微工具自動工廠已就緒！\n\n"
            "【模式 1：找零成本變現機會】\n"
            "直接傳送領域或關鍵字，例如：\n"
            "• 幫我找 AI 小工具或 Python 自動化近期有哪些零成本變現機會\n\n"
            "【模式 2：微工具自動工廠（自動寫成品＋銷售文案＋上線）】\n"
            "傳送 /build 加上點子，例如：\n"
            "• /build 一個把雜亂文字自動整理成 CSV 與 Notion 表格的網頁小工具\n"
            "• /build 一個加密貨幣交易損益與風報比計算機\n\n"
            "【其他指令】\n"
            "• /list — 查看所有已產出的工具與商店連結"
        )
        send_telegram_message(telegram_token, telegram_chat_id, help_text)
        save_state(max_update_id)
        print(f"[INFO] 已回覆使用說明，更新 last_update_id -> {max_update_id}")
        return 0

    if lower_cmd == "/list":
        handle_list_command(telegram_token, telegram_chat_id, repo_url, pages_url)
        save_state(max_update_id)
        print(f"[INFO] 已回覆工具清單，更新 last_update_id -> {max_update_id}")
        return 0

    build_idea = parse_build_idea(latest_task)
    if build_idea:
        print(f"[INFO] 進入微工具自動工廠模式：{build_idea}")
        result = build_micro_tool(
            idea_text=build_idea,
            generate_fn=lambda sys_inst, prompt, max_tok: call_gemini_free_models(
                gemini_api_key, sys_inst, prompt, max_output_tokens=max_tok
            ),
            payment_link=payment_link,
        )
        html_msg, plain_msg = format_factory_result_messages(
            result, repo_url, pages_url, has_payment_link=bool(payment_link)
        )
        send_telegram_message(
            telegram_token,
            telegram_chat_id,
            html_msg,
            parse_mode="HTML",
            fallback_text=plain_msg,
        )
        save_state(max_update_id)
        print(f"[INFO] 微工具已產出（{result['slug']}），更新 last_update_id -> {max_update_id}")
        return 0

    print(f"[INFO] 進入找機會研究模式：{latest_task}")
    report_text, sources, mode_label = generate_opportunity_report(
        gemini_api_key, latest_task
    )

    formatted_html = format_report_html(latest_task, report_text, sources, mode_label)
    formatted_plain = format_report_plain(latest_task, report_text, sources, mode_label)
    send_telegram_message(
        telegram_token,
        telegram_chat_id,
        formatted_html,
        parse_mode="HTML",
        fallback_text=formatted_plain,
    )

    save_state(max_update_id)
    print(f"[INFO] 報告已發送完成，更新 last_update_id -> {max_update_id}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[ERROR] 執行失敗：{exc}", file=sys.stderr)
        sys.exit(1)
