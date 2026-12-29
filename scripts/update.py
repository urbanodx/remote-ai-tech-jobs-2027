#!/usr/bin/env python3
"""Fetch live remote engineering and frontier AI-lab tech jobs from jobsdato.com
and regenerate data/*.csv, data/*.json, AI_LABS.md, REMOTE_JOBS.md, and README.md.

Zero third-party dependencies (Python 3.11+ standard library only).
"""

from __future__ import annotations

import csv
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

BASE_URL = "https://jobsdato.com"
REPO_URL = "https://github.com/urbanodx/remote-ai-tech-jobs-2027"
RAW_BASE = "https://raw.githubusercontent.com/urbanodx/remote-ai-tech-jobs-2027/pro"
UTM_QUERY = "utm_source=github&utm_medium=repo&utm_campaign=remote-ai-tech-jobs-2027"
USER_AGENT = f"urbanodx-remote-ai-tech-jobs/1.0 (+{REPO_URL})"

REQUEST_TIMEOUT = 25
DELAY_SECONDS = 0.18
MIN_TOTAL_ROLES = 150

REMOTE_HUBS: list[tuple[str, str]] = [
    ("ai-engineer", "AI Engineer"),
    ("machine-learning-engineer", "Machine Learning Engineer"),
    ("software-engineer", "Software Engineer"),
    ("backend-developer", "Backend Developer"),
    ("full-stack-developer", "Full Stack Developer"),
    ("frontend-developer", "Frontend Developer"),
    ("data-engineer", "Data Engineer"),
    ("data-scientist", "Data Scientist"),
    ("devops-engineer", "DevOps Engineer"),
    ("security-engineer", "Security Engineer"),
]

# Curated AI labs, AI infrastructure, and high-comp developer-tool employers verified on jobsdato.com
AI_TECH_COMPANIES: list[tuple[str, str, str]] = [
    ("openai", "OpenAI", "AI Lab"),
    ("anthropic", "Anthropic", "AI Lab"),
    ("mistral-ai", "Mistral AI", "AI Lab"),
    ("cohere", "Cohere", "AI Lab"),
    ("perplexity", "Perplexity", "AI Lab"),
    ("cognition", "Cognition", "AI Lab"),
    ("elevenlabs", "ElevenLabs", "AI Lab"),
    ("harvey", "Harvey", "AI Application"),
    ("sierra", "Sierra", "AI Application"),
    ("decagon", "Decagon", "AI Application"),
    ("glean", "Glean", "AI Application"),
    ("scale-ai", "Scale AI", "AI Data & Eval"),
    ("hugging-face", "Hugging Face", "AI Platform"),
    ("langchain", "LangChain", "AI Platform"),
    ("nvidia", "NVIDIA", "AI Hardware & Cloud"),
    ("cerebras", "Cerebras Systems", "AI Hardware & Cloud"),
    ("coreweave", "CoreWeave", "AI Hardware & Cloud"),
    ("crusoe", "Crusoe", "AI Hardware & Cloud"),
    ("lambda", "Lambda", "AI Hardware & Cloud"),
    ("together-ai", "Together AI", "AI Infra"),
    ("fireworks-ai", "Fireworks AI", "AI Infra"),
    ("baseten", "Baseten", "AI Infra"),
    ("modal", "Modal", "AI Infra"),
    ("anyscale", "Anyscale", "AI Infra"),
    ("pinecone", "Pinecone", "AI Infra"),
    ("databricks", "Databricks", "Data & AI"),
    ("snowflake", "Snowflake", "Data & AI"),
    ("datadog", "Datadog", "Cloud & DevTools"),
    ("cloudflare", "Cloudflare", "Cloud & DevTools"),
    ("vercel", "Vercel", "Cloud & DevTools"),
    ("supabase", "Supabase", "Cloud & DevTools"),
    ("mongodb", "MongoDB", "Cloud & DevTools"),
    ("gitlab", "GitLab", "Cloud & DevTools"),
    ("github", "GitHub", "Cloud & DevTools"),
    ("linear", "Linear", "Cloud & DevTools"),
    ("posthog", "PostHog", "Cloud & DevTools"),
    ("replit", "Replit", "Cloud & DevTools"),
    ("figma", "Figma", "Product & DevTools"),
    ("notion", "Notion", "Product & DevTools"),
    ("stripe", "Stripe", "Fintech"),
    ("coinbase", "Coinbase", "Fintech"),
    ("ramp", "Ramp", "Fintech"),
    ("plaid", "Plaid", "Fintech"),
    ("brex", "Brex", "Fintech"),
    ("mercury", "Mercury", "Fintech"),
    ("deel", "Deel", "Remote-First Tech"),
    ("waymo", "Waymo", "Autonomous Systems"),
    ("palantir", "Palantir", "Enterprise AI"),
    ("roblox", "Roblox", "Consumer Tech"),
    ("airbnb", "Airbnb", "Consumer Tech"),
    ("uber", "Uber", "Consumer Tech"),
    ("discord", "Discord", "Consumer Tech"),
]

JOB_LI_RE = re.compile(r'<li class="job">(.*?)</li>', re.S)
TITLE_LINK_RE = re.compile(
    r'<h3 class="job-title">\s*<a href="([^"]+)">(.*?)</a>\s*</h3>', re.S
)
META_P_RE = re.compile(r'<p class="job-meta">(.*?)</p>', re.S)
SALARY_RE = re.compile(r'<span class="salary">(.*?)</span>', re.S)
TIME_RE = re.compile(r'<time datetime="([^"]+)"', re.S)
SPAN_RE = re.compile(r"<span(?:\s+class=\"([^\"]*)\"[^>]*)?>(.*?)</span>", re.S)
TAG_STRIP_RE = re.compile(r"<[^>]+>")
TOTAL_COMPANY_RE = re.compile(r"of ([\d,]+) open roles|Showing all ([\d,]+) open roles|([\d,]+) open roles")
TOTAL_HUB_RE = re.compile(r"Filter all ([\d,]+) in the feed")


def clean_text(value: str) -> str:
    text = TAG_STRIP_RE.sub("", value or "")
    text = html.unescape(text)
    text = text.replace("\u2014", " - ").replace("\u2013", "-").replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def md_escape(value: str) -> str:
    return clean_text(value).replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")


def with_utm(path_or_url: str) -> str:
    url = path_or_url if path_or_url.startswith("http") else f"{BASE_URL}{path_or_url}"
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}{UTM_QUERY}"


def fetch_text(url: str, retries: int = 2) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        },
    )
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            last_err = exc
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 404:
                raise
            time.sleep(0.6 * (attempt + 1))
    assert last_err is not None
    raise last_err


def fetch_json(url: str) -> dict[str, Any]:
    return json.loads(fetch_text(url))


CURRENCY_TO_USD: dict[str, float] = {
    "usd": 1.0,
    "gbp": 1.27,
    "eur": 1.08,
    "chf": 1.13,
    "cad": 0.72,
    "aud": 0.65,
    "sgd": 0.74,
    "pln": 0.25,
    "sek": 0.095,
    "nok": 0.092,
    "dkk": 0.145,
    "czk": 0.043,
    "brl": 0.17,
    "mxn": 0.05,
    "inr": 0.012,
    "jpy": 0.0065,
}


def parse_salary_sort_usd(salary: str) -> float:
    """Rough annualized USD sort key from posted salary string (FX-normalized)."""
    if not salary:
        return 0.0
    s = salary.lower()
    fx = 1.0
    for code, rate in CURRENCY_TO_USD.items():
        if re.search(rf"\b{code}\b", s):
            fx = rate
            break
    else:
        if "£" in s:
            fx = 1.27
        elif "€" in s:
            fx = 1.08

    if "hour" in s or "/hr" in s:
        nums = [float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]
        return (max(nums) * 2080.0 * fx) if nums else 0.0
    if "month" in s or "/mo" in s:
        nums_k = [float(m) * 1000.0 for m in re.findall(r"(\d+(?:\.\d+)?)k\b", s)]
        nums = nums_k or [float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]
        return (max(nums) * 12.0 * fx) if nums else 0.0
    nums_k = [float(m) * 1000.0 for m in re.findall(r"(\d+(?:\.\d+)?)k\b", s)]
    if nums_k:
        return max(nums_k) * fx
    nums = [float(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]
    return (max(nums) * fx) if nums else 0.0


def parse_job_cards(
    body: str,
    *,
    default_company: str = "",
    company_slug: str = "",
    company_category: str = "",
    track_slug: str = "",
    track_name: str = "",
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for li in JOB_LI_RE.findall(body):
        m_title = TITLE_LINK_RE.search(li)
        if not m_title:
            continue
        href = m_title.group(1).strip()
        title = clean_text(m_title.group(2))
        if not href.startswith("/job/") or not title:
            continue

        salary = ""
        m_sal = SALARY_RE.search(li)
        if m_sal:
            salary = clean_text(m_sal.group(1))

        posted_at = ""
        m_time = TIME_RE.search(li)
        if m_time:
            posted_at = m_time.group(1).strip()

        company = default_company
        location = ""
        is_remote = False
        is_direct = False

        m_meta = META_P_RE.search(li)
        if m_meta:
            meta_html = SALARY_RE.sub("", m_meta.group(1))
            plain_spans: list[str] = []
            for cls, inner in SPAN_RE.findall(meta_html):
                val = clean_text(inner)
                if not val:
                    continue
                if "tag" in (cls or ""):
                    low = val.lower()
                    if low == "remote":
                        is_remote = True
                    elif low == "direct":
                        is_direct = True
                else:
                    plain_spans.append(val)
            if default_company:
                location = plain_spans[0] if plain_spans else ""
                is_direct = True
            else:
                if len(plain_spans) >= 2:
                    company = plain_spans[0]
                    location = plain_spans[1]
                elif len(plain_spans) == 1:
                    company = plain_spans[0]

        if "remote" in location.lower() or track_slug:
            is_remote = True

        job_id = href.rsplit("-", 1)[-1]
        rows.append(
            {
                "id": job_id,
                "title": title,
                "company": company,
                "company_slug": company_slug,
                "company_category": company_category,
                "track_slug": track_slug,
                "track": track_name,
                "location": location or ("Remote" if is_remote else ""),
                "remote": is_remote,
                "direct_ats": is_direct,
                "salary": salary,
                "salary_sort": parse_salary_sort_usd(salary),
                "posted_at": posted_at,
                "posted_date": posted_at[:10] if len(posted_at) >= 10 else "",
                "url": with_utm(href),
                "canonical_url": f"{BASE_URL}{href}",
            }
        )
    return rows


def extract_company_total(body: str, fallback: int) -> int:
    m = TOTAL_COMPANY_RE.search(body)
    if m:
        raw = next((g for g in m.groups() if g), "")
        if raw:
            return int(raw.replace(",", ""))
    return fallback


def extract_hub_total(body: str, fallback: int) -> int:
    m = TOTAL_HUB_RE.search(body)
    if m:
        return int(m.group(1).replace(",", ""))
    return fallback


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def build_remote_jobs_md(
    generated_at: str,
    remote_jobs: list[dict[str, Any]],
    hub_summary: list[dict[str, Any]],
) -> str:
    lines = [
        "# Fresh Remote Engineering and AI Roles",
        "",
        f"Snapshot refreshed: `{generated_at}` | Deduplicated sample: **{len(remote_jobs):,}** newest remote roles across 10 engineering tracks | Powered by [JobsDato]({with_utm('/jobs/remote')}).",
        "",
        "## Track Totals (Live on JobsDato)",
        "",
        "| Track | Live Remote Roles | Sampled Here | With Posted Salary | Browse Live |",
        "|---|---:|---:|---:|---|",
    ]
    for h in hub_summary:
        lines.append(
            f"| {md_escape(h['track'])} | {h['live_remote_total']:,} | {h['sampled_count']:,} | {h['with_salary']:,} | [Browse]({h['url']}) |"
        )
    lines.extend(
        [
            "",
            "## All Sampled Remote Roles",
            "",
            "| Track | Company | Role | Location | Posted Salary | Date | Link |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for r in remote_jobs:
        sal = md_escape(r["salary"]) if r["salary"] else "-"
        lines.append(
            f"| {md_escape(r['track'])} | {md_escape(r['company'])} | {md_escape(r['title'])} | {md_escape(r['location'])} | {sal} | {r['posted_date'] or '-'} | [View]({r['url']}) |"
        )
    lines.append("")
    return "\n".join(lines)


def build_ai_labs_md(
    generated_at: str,
    companies: list[dict[str, Any]],
    ai_jobs: list[dict[str, Any]],
) -> str:
    lines = [
        "# AI Labs and Top Tech Companies Hiring Now",
        "",
        f"Snapshot refreshed: `{generated_at}` | Employers tracked: **{len(companies)}** | Newest direct-ATS roles sampled: **{len(ai_jobs):,}** | Powered by [JobsDato]({with_utm('/companies')}).",
        "",
        "## Company Leaderboard",
        "",
        "| Company | Category | Live Open Roles | Sampled Roles | With Posted Salary | Direct Careers Hub |",
        "|---|---|---:|---:|---:|---|",
    ]
    for c in companies:
        lines.append(
            f"| [{md_escape(c['company'])}]({c['url']}) | {md_escape(c['category'])} | {c['open_roles']:,} | {c['sampled_roles']:,} | {c['with_salary']:,} | [Open roles]({c['url']}) |"
        )
    lines.extend(
        [
            "",
            "## Fresh Direct-ATS Roles Across AI Labs and Tech Leaders",
            "",
            "| Company | Role | Location | Posted Salary | Date | Link |",
            "|---|---|---|---|---|---|",
        ]
    )
    for r in ai_jobs:
        sal = md_escape(r["salary"]) if r["salary"] else "-"
        lines.append(
            f"| {md_escape(r['company'])} | {md_escape(r['title'])} | {md_escape(r['location'])} | {sal} | {r['posted_date'] or '-'} | [View]({r['url']}) |"
        )
    lines.append("")
    return "\n".join(lines)


def build_readme(
    generated_at: str,
    stats: dict[str, Any],
    companies: list[dict[str, Any]],
    hub_summary: list[dict[str, Any]],
    remote_jobs: list[dict[str, Any]],
    ai_jobs: list[dict[str, Any]],
) -> str:
    active_jobs = int(stats.get("active_jobs") or 0)
    companies_hiring = int(stats.get("companies_hiring") or 0)
    jobs_24h = int(stats.get("jobs_24h") or 0)
    total_remote_live = sum(h["live_remote_total"] for h in hub_summary)
    total_ai_open = sum(c["open_roles"] for c in companies)

    # Combine unique jobs with posted salaries, newest + highest FX-normalized pay, max 4/company in top-100
    seen_ids: set[str] = set()
    company_counts: dict[str, int] = {}
    salary_highlights: list[dict[str, Any]] = []
    for r in sorted(
        ai_jobs + remote_jobs,
        key=lambda x: (1 if x["salary"] else 0, x["posted_date"], x["salary_sort"]),
        reverse=True,
    ):
        if not r["salary"]:
            continue
        if r["id"] in seen_ids:
            continue
        comp_key = r["company"].lower()
        if company_counts.get(comp_key, 0) >= 4:
            continue
        seen_ids.add(r["id"])
        company_counts[comp_key] = company_counts.get(comp_key, 0) + 1
        salary_highlights.append(r)
        if len(salary_highlights) >= 100:
            break

    lines = [
        "# Remote AI & Tech Jobs 2027 (Daily Open Dataset)",
        "",
        f"A daily-updated open dataset of **remote engineering roles** and **frontier AI-lab / high-growth tech company openings** with posted salary bands, read directly from employer ATS career pages by [JobsDato]({with_utm('/')}).",
        "",
        "## Live Snapshot",
        "",
        f"- **Dataset refreshed (UTC):** `{generated_at}`",
        f"- **Total active direct-ATS roles on JobsDato:** {active_jobs:,} ({jobs_24h:,} posted in the last 24 hours across {companies_hiring:,} hiring employers)",
        f"- **Curated AI labs & top tech employers tracked here:** {len(companies)} companies ({total_ai_open:,} live open roles)",
        f"- **Live remote roles across 10 engineering tracks:** {total_remote_live:,}",
        f"- **Live search, CV matching & AI MCP connector:** [jobsdato.com]({with_utm('/')}) | [Remote jobs]({with_utm('/jobs/remote')}) | [Claude / ChatGPT MCP]({with_utm('/connect')})",
        "",
        "## Files in This Repository",
        "",
        "- [AI_LABS.md](AI_LABS.md): Full Markdown directory of newest direct-ATS openings at frontier AI labs & top tech companies",
        "- [REMOTE_JOBS.md](REMOTE_JOBS.md): Full Markdown directory of newest remote roles across 10 engineering tracks",
        "- [data/companies.csv](data/companies.csv): Company-level live open role counts and posted-salary counts",
        "- [data/ai-lab-jobs.csv](data/ai-lab-jobs.csv) / [data/ai-lab-jobs.json](data/ai-lab-jobs.json): Structured AI-lab & tech employer openings",
        "- [data/remote-tech-jobs.csv](data/remote-tech-jobs.csv) / [data/remote-tech-jobs.json](data/remote-tech-jobs.json): Structured remote engineering openings",
        "",
        "## Remote Engineering Tracks (Live Counts)",
        "",
        "| Engineering Track | Live Remote Roles | Sampled Here | With Posted Salary | Browse Live |",
        "|---|---:|---:|---:|---|",
    ]
    for h in hub_summary:
        lines.append(
            f"| {md_escape(h['track'])} | {h['live_remote_total']:,} | {h['sampled_count']:,} | {h['with_salary']:,} | [Browse]({h['url']}) |"
        )

    lines.extend(
        [
            "",
            "## Frontier AI Labs & Top Tech Employers Hiring Now",
            "",
            f"Showing the top 35 tracked employers by live open roles. See [AI_LABS.md](AI_LABS.md) for all {len(companies)} companies and {len(ai_jobs):,} sampled roles.",
            "",
            "| Company | Category | Live Open Roles | Sampled | With Posted Salary | Careers Hub |",
            "|---|---|---:|---:|---:|---|",
        ]
    )
    for c in companies[:35]:
        lines.append(
            f"| [{md_escape(c['company'])}]({c['url']}) | {md_escape(c['category'])} | {c['open_roles']:,} | {c['sampled_roles']:,} | {c['with_salary']:,} | [View jobs]({c['url']}) |"
        )

    lines.extend(
        [
            "",
            "## Top 100 Fresh AI & Remote Tech Roles With Posted Salaries",
            "",
            f"Every listing below includes an explicit employer-posted salary range from its direct career page. Filter all {active_jobs:,} live roles or match your CV at [jobsdato.com]({with_utm('/jobs/remote')}).",
            "",
            "| Company | Role | Location | Posted Salary | Date | Link |",
            "|---|---|---|---|---|---|",
        ]
    )
    for r in salary_highlights:
        lines.append(
            f"| {md_escape(r['company'])} | {md_escape(r['title'])} | {md_escape(r['location'])} | {md_escape(r['salary'])} | {r['posted_date'] or '-'} | [View]({r['url']}) |"
        )

    lines.extend(
        [
            "",
            "## Quickstart: Load in Python or CLI",
            "",
            "### Download CSV / JSON",
            "",
            "```bash",
            f"curl -sSLO {RAW_BASE}/data/remote-tech-jobs.csv",
            f"curl -sSLO {RAW_BASE}/data/ai-lab-jobs.csv",
            f"curl -sSLO {RAW_BASE}/data/companies.csv",
            "```",
            "",
            "### Query with Python (stdlib only)",
            "",
            "```python",
            "import csv, urllib.request",
            "",
            f'url = "{RAW_BASE}/data/ai-lab-jobs.csv"',
            'rows = list(csv.DictReader(urllib.request.urlopen(url).read().decode("utf-8").splitlines()))',
            'with_pay = [r for r in rows if r["salary"]]',
            'for r in with_pay[:10]:',
            '    print(f"{r[\'company\']} | {r[\'title\']} | {r[\'salary\']} | {r[\'canonical_url\']}")',
            "```",
            "",
            "### Query with jq",
            "",
            "```bash",
            f"curl -sS {RAW_BASE}/data/remote-tech-jobs.json | \\",
            "  jq -r '.jobs[] | select(.salary != \"\") | \"\\(.company)\\t\\(.title)\\t\\(.salary)\\t\\(.canonical_url)\"' | head -n 20",
            "```",
            "",
            "## Connect Live From Claude, ChatGPT, Codex or Cursor",
            "",
            f"JobsDato also exposes a live remote MCP server (`https://jobsdato.com/mcp`, see [setup guide]({with_utm('/connect')})) and an [RSS 2.0 feed]({with_utm('/rss.xml')}) covering {active_jobs:,} active roles across {companies_hiring:,} employers.",
            "",
            "## Notes & License",
            "",
            f"- **Source & cadence:** Refreshed daily at `07:30 UTC` from live server-rendered employer career-page snapshots on [JobsDato]({with_utm('/')}). Listings leave the live index within 21 days or once removed from the employer's ATS.",
            "- **Open datasets:** Explore companion open labour-market repositories under [github.com/urbanodx](https://github.com/urbanodx), including `eu-pay-transparency-data`, `uk-visa-sponsors-hiring`, `uk-hourly-pay-2027-data`, and `job-repost-tracker-data`.",
            "- **License:** Scripts and tooling are released under the [MIT License](LICENSE). Structured summaries and tables are provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) with attribution to [jobsdato.com](https://jobsdato.com).",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    stats = fetch_json(f"{BASE_URL}/api/meta/stats")

    # 1. Fetch 10 remote engineering tracks
    hub_summary: list[dict[str, Any]] = []
    remote_by_id: dict[str, dict[str, Any]] = {}
    for slug, track_name in REMOTE_HUBS:
        path = f"/jobs/{slug}/remote"
        try:
            body = fetch_text(f"{BASE_URL}{path}")
            cards = parse_job_cards(body, track_slug=slug, track_name=track_name)
            live_total = extract_hub_total(body, len(cards))
            hub_summary.append(
                {
                    "track_slug": slug,
                    "track": track_name,
                    "live_remote_total": live_total,
                    "sampled_count": len(cards),
                    "with_salary": sum(1 for c in cards if c["salary"]),
                    "url": with_utm(path),
                }
            )
            for c in cards:
                if c["id"] not in remote_by_id:
                    remote_by_id[c["id"]] = c
        except Exception as exc:
            print(f"WARN hub {slug}: {exc}", file=sys.stderr)
        time.sleep(DELAY_SECONDS)

    remote_jobs = sorted(
        remote_by_id.values(),
        key=lambda x: (x["posted_date"], 1 if x["salary"] else 0, x["company"]),
        reverse=True,
    )

    # 2. Fetch curated AI-lab and frontier tech companies
    companies_rows: list[dict[str, Any]] = []
    ai_by_id: dict[str, dict[str, Any]] = {}
    for slug, name, category in AI_TECH_COMPANIES:
        path = f"/companies/{slug}"
        try:
            body = fetch_text(f"{BASE_URL}{path}")
            cards = parse_job_cards(
                body,
                default_company=name,
                company_slug=slug,
                company_category=category,
            )
            if not cards:
                continue
            open_roles = extract_company_total(body, len(cards))
            # Cap sampled rows per company at 40 newest so repo stays crisp and fast to scan
            kept = cards[:40]
            companies_rows.append(
                {
                    "company_slug": slug,
                    "company": name,
                    "category": category,
                    "open_roles": open_roles,
                    "sampled_roles": len(kept),
                    "with_salary": sum(1 for c in kept if c["salary"]),
                    "url": with_utm(path),
                    "canonical_url": f"{BASE_URL}{path}",
                }
            )
            for c in kept:
                if c["id"] not in ai_by_id:
                    ai_by_id[c["id"]] = c
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                print(f"WARN company {slug}: HTTP {exc.code}", file=sys.stderr)
        except Exception as exc:
            print(f"WARN company {slug}: {exc}", file=sys.stderr)
        time.sleep(DELAY_SECONDS)

    companies_rows.sort(key=lambda x: (-x["open_roles"], x["company"]))
    ai_jobs = sorted(
        ai_by_id.values(),
        key=lambda x: (x["posted_date"], 1 if x["salary"] else 0, x["company"]),
        reverse=True,
    )

    total_sampled = len(remote_jobs) + len(ai_jobs)
    if total_sampled < MIN_TOTAL_ROLES:
        print(
            f"ERROR: only {total_sampled} total roles sampled (< {MIN_TOTAL_ROLES}); refusing to overwrite data.",
            file=sys.stderr,
        )
        return 1

    # Write CSVs and JSONs
    write_csv(
        DATA_DIR / "companies.csv",
        ["company_slug", "company", "category", "open_roles", "sampled_roles", "with_salary", "canonical_url"],
        companies_rows,
    )
    job_fields = [
        "id",
        "company",
        "company_slug",
        "company_category",
        "track",
        "title",
        "location",
        "remote",
        "direct_ats",
        "salary",
        "posted_date",
        "posted_at",
        "canonical_url",
    ]
    write_csv(DATA_DIR / "remote-tech-jobs.csv", job_fields, remote_jobs)
    write_csv(DATA_DIR / "ai-lab-jobs.csv", job_fields, ai_jobs)

    (DATA_DIR / "remote-tech-jobs.json").write_text(
        json.dumps(
            {
                "refreshed_at": generated_at,
                "source": BASE_URL,
                "tracks": hub_summary,
                "count": len(remote_jobs),
                "jobs": [{k: r[k] for k in job_fields} for r in remote_jobs],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (DATA_DIR / "ai-lab-jobs.json").write_text(
        json.dumps(
            {
                "refreshed_at": generated_at,
                "source": BASE_URL,
                "companies": companies_rows,
                "count": len(ai_jobs),
                "jobs": [{k: r[k] for k in job_fields} for r in ai_jobs],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    (ROOT / "REMOTE_JOBS.md").write_text(
        build_remote_jobs_md(generated_at, remote_jobs, hub_summary), encoding="utf-8"
    )
    (ROOT / "AI_LABS.md").write_text(
        build_ai_labs_md(generated_at, companies_rows, ai_jobs), encoding="utf-8"
    )
    (ROOT / "README.md").write_text(
        build_readme(generated_at, stats, companies_rows, hub_summary, remote_jobs, ai_jobs),
        encoding="utf-8",
    )

    print(
        f"OK: {len(companies_rows)} companies, {len(ai_jobs)} ai-lab roles, "
        f"{len(remote_jobs)} remote roles ({sum(1 for r in ai_jobs + remote_jobs if r['salary'])} with posted salary)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
