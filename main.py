from __future__ import annotations

import html
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests
from google import genai
from google.genai import types

STATE_FILE = Path(__file__).resolve().parent / "state.json"
TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"
TELEGRAM_MAX_MESSAGE_LENGTH = 4000
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
FALLBACK_FREE_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

SYSTEM_INSTRUCTION = """你是一位專注於「零成本變現、獨立開發、懸賞任務與微工具套利」的實戰派商業機會研究員。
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


def get_required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少必要環境變數：{name}")
    return value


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


def generate_opportunity_report(
    api_key: str, task_text: str
) -> tuple[str, list[tuple[str, str]], str]:
    client = genai.Client(api_key=api_key)

    base_prompt = (
        f"我的任務需求如下：\n{task_text}\n\n"
        "請針對這項任務，找出 3 個最值得立刻嘗試的「零成本、具體可執行」"
        "變現機會、懸賞任務或小工具點子，並依規定格式整理成精簡報告。"
    )

    # 依序嘗試：1) 指定模型 + Google Search Grounding；2) 指定模型免費版模式；3) 免費版備援模型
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
            "system_instruction": SYSTEM_INSTRUCTION,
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
            # 若 HTML 解析失敗，降級為純文字重送，確保訊息必達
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

    return f"{header}{body}{footer}"


def main() -> int:
    telegram_token = get_required_env("TELEGRAM_BOT_TOKEN")
    telegram_chat_id = get_required_env("TELEGRAM_CHAT_ID")
    gemini_api_key = get_required_env("GEMINI_API_KEY")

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

    if latest_task.lower() in {"/start", "/help"}:
        help_text = (
            "🤖 Telegram AI 派單找機會系統已就緒！\n\n"
            "請直接傳送你想探索的領域、技能或問題，例如：\n"
            "• 幫我找 Python 自動化腳本的零成本懸賞或接案機會\n"
            "• 針對 Notion 模板或 Chrome 外掛找近期有需求的微工具點子\n\n"
            "系統會在排程執行（每 3 小時）或手動觸發後，自動回傳精簡機會報告。"
        )
        send_telegram_message(telegram_token, telegram_chat_id, help_text)
        save_state(max_update_id)
        print(f"[INFO] 已回覆使用說明，更新 last_update_id -> {max_update_id}")
        return 0

    print(f"[INFO] 收到最新任務：{latest_task}")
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
