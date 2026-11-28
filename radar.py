from __future__ import annotations

import html
import os
import re
from typing import Any, Callable

import requests

RADAR_SYSTEM_INSTRUCTION = """You are a sharp freelance strategist and bounty hunter helping an indie developer (brand: Rainen Tools) win paid English-market coding gigs, micro-tool contracts, and open-source cash bounties.

You will receive a list of freshly fetched, real, live paid opportunities (open GitHub cash bounties with zero competing PRs, Hacker News freelance/contract posts, remote contract listings, or Reddit hiring posts).

Your job:
1. Pick the TOP 3 highest-win-rate, most realistic opportunities that can be completed quickly (prefer Python, JavaScript/TypeScript, HTML/web micro-tools, automation scripts, data cleaning, CLI tools, or well-scoped bounties with clear payouts). Skip vague, scammy, or impossibly complex enterprise roles.
2. Write a concise Telegram digest in Traditional Chinese for the analysis, BUT write the ready-to-send pitch / claim message in crisp, natural, native English (friendly, confident, concise, zero "AI" buzzwords, referencing the maker's live portfolio URL if provided).
3. Do NOT use Markdown syntax (no **, ##, ```). Use clean plain text with 【】 headings and bullet points.
4. For each selected gig (up to 3), strictly include:
   【案件與預算】Title + payout/budget if mentioned
   【直接連結】Exact URL from the candidate list (NEVER invent URLs)
   【切入策略】1-2 sentences in Traditional Chinese on why this is winnable and how to execute fast
   【可直接複製的英文提案】3-5 concise sentences in natural English ready to DM or comment immediately
5. Keep total output under 1800 characters so it reads cleanly on mobile Telegram.
"""

PITCH_SYSTEM_INSTRUCTION = """You are a top-earning English-market freelance closer helping an indie developer (brand: Rainen Tools) win a specific client gig (e.g. from Reddit r/forhire, r/slavelabour, Upwork, or GitHub).

Given a pasted client job post and the developer's portfolio URL:
1. Output in clean plain text (NO Markdown **, ##, ```) suitable for Telegram.
2. Include strictly four sections:
   【快速評估】In Traditional Chinese: win probability, suggested quote ($USD), and red flags if any.
   【英文私訊提案（可直接複製送出）】A short, punchy, native-English DM (under 120 words) that leads with understanding their exact problem, offers a concrete fast turnaround, links the portfolio naturally, and ends with a low-friction next step. Never sound robotic or mention AI.
   【Demo 搶單指令】If a quick browser demo would help close this client immediately, suggest one exact `/build ...` command the user can reply with to generate a live English demo in 30 seconds.
"""


def strip_html_tags(text: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def fetch_github_bounties(max_items: int = 8) -> list[dict[str, str]]:
    """Fetch open GitHub bounty issues with zero linked PRs via official GitHub Search API."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "RainenTools-Radar/1.0",
    }
    gh_token = os.getenv("GITHUB_TOKEN", "").strip()
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    queries = [
        '("algora.io" OR label:bounty) state:open is:issue -linked:pr (python OR javascript OR typescript OR html OR automation OR cli OR web)',
        'label:bounty state:open is:issue -linked:pr',
    ]

    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for query in queries:
        if len(results) >= max_items:
            break
        try:
            resp = requests.get(
                "https://api.github.com/search/issues",
                params={
                    "q": query,
                    "sort": "created",
                    "order": "desc",
                    "per_page": max_items,
                },
                headers=headers,
                timeout=12,
            )
            if not resp.ok:
                print(f"[WARN] GitHub Search API 回傳 {resp.status_code}")
                continue
            for item in resp.json().get("items", []):
                url = (item.get("html_url") or "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                body = strip_html_tags(item.get("body") or "")[:360]
                labels = ", ".join(l.get("name", "") for l in item.get("labels", []) if l.get("name"))
                results.append(
                    {
                        "id": f"gh:{item.get('id')}",
                        "source": "GitHub Bounty (0 PRs)",
                        "title": (item.get("title") or "").strip(),
                        "url": url,
                        "snippet": f"Labels: {labels} | Comments: {item.get('comments', 0)} | {body}",
                    }
                )
                if len(results) >= max_items:
                    break
        except Exception as exc:
            print(f"[WARN] GitHub Bounties 抓取失敗（略過）：{exc}")

    return results


def fetch_hn_freelance_gigs(max_items: int = 6) -> list[dict[str, str]]:
    """Fetch recent Hacker News freelance/contract seeking posts via official Algolia API."""
    results: list[dict[str, str]] = []
    try:
        resp = requests.get(
            "https://hn.algolia.com/api/v1/search_by_date",
            params={
                "query": "freelance OR contract python OR javascript OR automation",
                "tags": "comment",
                "hitsPerPage": 15,
            },
            headers={"User-Agent": "RainenTools-Radar/1.0"},
            timeout=12,
        )
        if not resp.ok:
            return results

        hiring_keywords = ("hiring", "looking for", "seeking", "remote", "contract", "freelance", "$", "budget")
        for hit in resp.json().get("hits", []):
            raw_text = strip_html_tags(hit.get("comment_text") or "")
            lower = raw_text.lower()
            if len(raw_text) < 60 or not any(k in lower for k in hiring_keywords):
                continue
            obj_id = str(hit.get("objectID") or "").strip()
            if not obj_id:
                continue
            story_title = (hit.get("story_title") or "Hacker News Thread").strip()
            results.append(
                {
                    "id": f"hn:{obj_id}",
                    "source": "Hacker News",
                    "title": f"{story_title} — by {hit.get('author', 'user')}",
                    "url": f"https://news.ycombinator.com/item?id={obj_id}",
                    "snippet": raw_text[:360],
                }
            )
            if len(results) >= max_items:
                break
    except Exception as exc:
        print(f"[WARN] Hacker News API 抓取失敗（略過）：{exc}")
    return results


def fetch_remotive_contracts(max_items: int = 5) -> list[dict[str, str]]:
    """Fetch recent remote contract/freelance software gigs via official Remotive public API."""
    results: list[dict[str, str]] = []
    try:
        resp = requests.get(
            "https://remotive.com/api/remote-jobs",
            params={"category": "software-dev", "limit": 25},
            headers={"User-Agent": "RainenTools-Radar/1.0"},
            timeout=12,
        )
        if not resp.ok:
            return results

        for job in resp.json().get("jobs", []):
            job_type = str(job.get("job_type") or "").lower()
            if job_type not in {"contract", "freelance", "part_time"}:
                continue
            job_id = str(job.get("id") or "").strip()
            url = (job.get("url") or "").strip()
            if not job_id or not url:
                continue
            salary = (job.get("salary") or "Not listed").strip()
            company = (job.get("company_name") or "").strip()
            desc = strip_html_tags(job.get("description") or "")[:300]
            results.append(
                {
                    "id": f"remotive:{job_id}",
                    "source": f"Remotive ({job_type})",
                    "title": f"{job.get('title', '').strip()} @ {company}",
                    "url": url,
                    "snippet": f"Salary/Budget: {salary} | {desc}",
                }
            )
            if len(results) >= max_items:
                break
    except Exception as exc:
        print(f"[WARN] Remotive API 抓取失敗（略過）：{exc}")
    return results


def fetch_reddit_oauth_hiring(max_items: int = 8) -> list[dict[str, str]]:
    """Optional official Reddit OAuth fetcher (only active when REDDIT_CLIENT_ID & SECRET are configured)."""
    client_id = os.getenv("REDDIT_CLIENT_ID", "").strip()
    client_secret = os.getenv("REDDIT_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return []

    results: list[dict[str, str]] = []
    user_agent = "RainenTools-Radar/1.0 (official OAuth script)"
    try:
        token_resp = requests.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(client_id, client_secret),
            data={"grant_type": "client_credentials"},
            headers={"User-Agent": user_agent},
            timeout=12,
        )
        if not token_resp.ok:
            print(f"[WARN] Reddit OAuth 驗證失敗：{token_resp.status_code}")
            return []
        access_token = token_resp.json().get("access_token", "")
        if not access_token:
            return []

        auth_headers = {
            "Authorization": f"Bearer {access_token}",
            "User-Agent": user_agent,
        }
        for sub in ("forhire", "slavelabour", "freelance_forhire"):
            r = requests.get(
                f"https://oauth.reddit.com/r/{sub}/new",
                params={"limit": 15},
                headers=auth_headers,
                timeout=12,
            )
            if not r.ok:
                continue
            for child in r.json().get("data", {}).get("children", []):
                post = child.get("data", {})
                title = (post.get("title") or "").strip()
                lower_title = title.lower()
                if "[hiring]" not in lower_title and "[task]" not in lower_title:
                    continue
                post_id = str(post.get("id") or "").strip()
                permalink = (post.get("permalink") or "").strip()
                if not post_id or not permalink:
                    continue
                selftext = (post.get("selftext") or "").strip()[:360]
                results.append(
                    {
                        "id": f"reddit:{post_id}",
                        "source": f"Reddit r/{sub}",
                        "title": title,
                        "url": f"https://www.reddit.com{permalink}",
                        "snippet": selftext,
                    }
                )
                if len(results) >= max_items:
                    return results
    except Exception as exc:
        print(f"[WARN] Reddit OAuth 抓取失敗（略過）：{exc}")
    return results


def scan_paid_gigs(seen_ids: set[str]) -> list[dict[str, str]]:
    """Aggregate live paid opportunities across all enabled official APIs and filter out seen IDs."""
    candidates: list[dict[str, str]] = []
    candidates.extend(fetch_reddit_oauth_hiring())
    candidates.extend(fetch_github_bounties())
    candidates.extend(fetch_hn_freelance_gigs())
    candidates.extend(fetch_remotive_contracts())

    fresh: list[dict[str, str]] = []
    local_seen = set(seen_ids)
    for item in candidates:
        gid = item.get("id", "")
        if gid and gid not in local_seen:
            local_seen.add(gid)
            fresh.append(item)
    return fresh


def build_radar_digest(
    fresh_gigs: list[dict[str, str]],
    generate_fn: Callable[[str, str, int], tuple[str, str]],
    portfolio_url: str = "",
) -> tuple[str, str]:
    """Use Gemini to select the top 3 winnable gigs and draft ready-to-send English pitches."""
    lines = []
    for idx, gig in enumerate(fresh_gigs[:15], start=1):
        lines.append(
            f"{idx}. [{gig['source']}] {gig['title']}\n"
            f"   URL: {gig['url']}\n"
            f"   Details: {gig['snippet']}"
        )

    portfolio_note = (
        f"Maker's live English portfolio URL to reference naturally in pitches: {portfolio_url}"
        if portfolio_url
        else "No portfolio URL provided yet."
    )

    user_prompt = (
        f"Here are {len(lines)} newly discovered live paid opportunities:\n\n"
        + "\n\n".join(lines)
        + f"\n\n{portfolio_note}\n\n"
        "Select up to 3 best, highest-win-rate gigs from the list above and write the digest + ready-to-copy English pitches."
    )

    return generate_fn(RADAR_SYSTEM_INSTRUCTION, user_prompt, 4096)


def generate_client_pitch(
    client_post: str,
    generate_fn: Callable[[str, str, int], tuple[str, str]],
    portfolio_url: str = "",
) -> tuple[str, str]:
    """Generate a ready-to-send English DM pitch + optional /build demo idea for a pasted client post."""
    portfolio_note = (
        f"My live English utility portfolio URL (Rainen Tools): {portfolio_url}"
        if portfolio_url
        else "Brand name: Rainen Tools"
    )
    user_prompt = (
        f"A client posted this paid gig (e.g. on Reddit r/forhire, r/slavelabour, or Upwork):\n\n"
        f"{client_post}\n\n"
        f"{portfolio_note}\n\n"
        "Analyze it and write a high-converting English DM I can send right now to win this gig."
    )
    return generate_fn(PITCH_SYSTEM_INSTRUCTION, user_prompt, 2048)
