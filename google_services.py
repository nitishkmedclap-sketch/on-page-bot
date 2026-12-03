from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlparse

import httpx

PAGESPEED_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
GOOGLE_SEARCH_BLOG_FEEDS = [
    ("Google Search Central Blog", "https://feeds.feedburner.com/blogspot/amDG"),
    ("Google Search Status / Ranking Updates", "https://status.search.google.com/en/feed.atom"),
]
OPEN_PAGERANK_ENDPOINT = "https://openpagerank.com/api/v1.0/getPageRank"


def fetch_pagespeed_insights(
    url: str,
    api_key: str = "",
    strategies: tuple[str, ...] = ("mobile", "desktop"),
) -> dict[str, Any]:
    """Run real-time Google Lighthouse / Core Web Vitals check via official PageSpeed Insights API."""
    results: dict[str, Any] = {}
    with httpx.Client(timeout=45.0) as client:
        for strategy in strategies:
            params: list[tuple[str, str]] = [
                ("url", url),
                ("strategy", strategy),
                ("category", "performance"),
                ("category", "seo"),
                ("category", "accessibility"),
                ("category", "best-practices"),
            ]
            if api_key.strip():
                params.append(("key", api_key.strip()))
            try:
                resp = client.get(PAGESPEED_ENDPOINT, params=params)
                if resp.status_code != 200:
                    err_msg = resp.text[:300]
                    try:
                        err_msg = resp.json().get("error", {}).get("message", err_msg)
                    except Exception:
                        pass
                    if resp.status_code == 429 and not api_key.strip():
                        err_msg = (
                            "Shared free anonymous quota reached. Paste your own free Google PageSpeed API key "
                            "in the left sidebar (takes 2 minutes, 100% free) to run unlimited personal checks."
                        )
                    results[strategy] = {"error": f"HTTP {resp.status_code}: {err_msg}"}
                    continue

                data = resp.json()
                lhr = data.get("lighthouseResult", {})
                cats = lhr.get("categories", {})
                audits = lhr.get("audits", {})

                def _score(cat_key: str) -> int | None:
                    raw = cats.get(cat_key, {}).get("score")
                    return round(raw * 100) if raw is not None else None

                vitals = {
                    "FCP": audits.get("first-contentful-paint", {}).get("displayValue", "N/A"),
                    "LCP": audits.get("largest-contentful-paint", {}).get("displayValue", "N/A"),
                    "CLS": audits.get("cumulative-layout-shift", {}).get("displayValue", "N/A"),
                    "TBT": audits.get("total-blocking-time", {}).get("displayValue", "N/A"),
                    "Speed Index": audits.get("speed-index", {}).get("displayValue", "N/A"),
                }

                opportunities = []
                for audit_id, audit in audits.items():
                    score = audit.get("score")
                    details = audit.get("details", {})
                    if score is not None and score < 0.9 and details.get("type") == "opportunity":
                        opportunities.append(
                            {
                                "id": audit_id,
                                "title": audit.get("title", audit_id),
                                "savings": audit.get("displayValue", ""),
                                "description": (audit.get("description") or "").split("[Learn")[0].strip(),
                            }
                        )

                failed_seo_audits = []
                seo_refs = cats.get("seo", {}).get("auditRefs", [])
                for ref in seo_refs:
                    aid = ref.get("id")
                    audit = audits.get(aid, {})
                    if audit.get("score") == 0:
                        failed_seo_audits.append(
                            {
                                "title": audit.get("title", aid),
                                "description": (audit.get("description") or "").split("[Learn")[0].strip(),
                            }
                        )

                results[strategy] = {
                    "scores": {
                        "performance": _score("performance"),
                        "seo": _score("seo"),
                        "accessibility": _score("accessibility"),
                        "best_practices": _score("best-practices"),
                    },
                    "vitals": vitals,
                    "opportunities": opportunities[:8],
                    "failed_seo_audits": failed_seo_audits,
                }
            except Exception as exc:
                results[strategy] = {"error": str(exc)}
    return results


def fetch_latest_google_seo_updates(limit: int = 8) -> list[dict[str, str]]:
    """Fetch latest official announcements from Google Search Central Blog & Search Status Dashboard."""
    updates: list[dict[str, str]] = []
    per_feed = max(2, limit // len(GOOGLE_SEARCH_BLOG_FEEDS))
    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        for source_name, feed_url in GOOGLE_SEARCH_BLOG_FEEDS:
            try:
                resp = client.get(feed_url)
                if resp.status_code != 200:
                    continue
                root = ET.fromstring(resp.text)
                # RSS 2.0
                items = root.findall(".//item")
                if items:
                    for item in items[:per_feed]:
                        updates.append(
                            {
                                "source": source_name,
                                "title": (item.findtext("title") or "").strip(),
                                "link": (item.findtext("link") or "").strip(),
                                "published": (item.findtext("pubDate") or "").strip(),
                            }
                        )
                    continue
                # Atom
                ns = {"atom": "http://www.w3.org/2005/Atom"}
                entries = root.findall(".//atom:entry", ns)
                for entry in entries[:per_feed]:
                    link_el = entry.find("atom:link", ns)
                    updates.append(
                        {
                            "source": source_name,
                            "title": (entry.findtext("atom:title", default="", namespaces=ns)).strip(),
                            "link": (link_el.get("href", "") if link_el is not None else "").strip(),
                            "published": (entry.findtext("atom:updated", default="", namespaces=ns)).strip(),
                        }
                    )
            except Exception:
                continue
    return updates[:limit]


def fetch_open_pagerank(url: str, api_key: str = "") -> dict[str, Any]:
    """Fetch free domain rank from Open PageRank API if an API key is provided."""
    domain = urlparse(url).netloc.lower().removeprefix("www.")
    if not api_key.strip():
        return {"available": False, "domain": domain, "reason": "No Open PageRank API key provided (optional)."}
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                OPEN_PAGERANK_ENDPOINT,
                params={"domains[]": domain},
                headers={"API-OPR": api_key.strip()},
            )
            if resp.status_code != 200:
                return {"available": False, "domain": domain, "reason": f"HTTP {resp.status_code}"}
            payload = resp.json()
            rows = payload.get("response", [])
            if rows:
                row = rows[0]
                return {
                    "available": True,
                    "domain": domain,
                    "page_rank_integer": row.get("page_rank_integer"),
                    "page_rank_decimal": row.get("page_rank_decimal"),
                    "rank": row.get("rank"),
                    "status_code": row.get("status_code"),
                }
            return {"available": False, "domain": domain, "reason": "Empty response"}
    except Exception as exc:
        return {"available": False, "domain": domain, "reason": str(exc)}


def generate_ai_seo_advice(
    api_key: str,
    url: str,
    target_keyword: str,
    onpage: dict[str, Any],
    technical: dict[str, Any],
    offpage: dict[str, Any],
    pagespeed: dict[str, Any],
    google_updates: list[dict[str, str]],
    use_search_grounding: bool = True,
) -> dict[str, Any]:
    """Use Google Gemini (free tier) to read the page word-by-word and give reasoned SEO fixes."""
    if not api_key.strip():
        return {"error": "No Gemini API key entered. Paste your free key in the sidebar to unlock AI word-by-word advice."}

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        return {"error": f"google-genai package missing: {exc}"}

    client = genai.Client(api_key=api_key.strip())

    updates_text = "\n".join(f"- {u['title']} ({u['published']})" for u in google_updates) or "None fetched"
    page_text_excerpt = (onpage.get("visible_text") or "")[:14000]
    headings_preview = "\n".join(f"{h['level']}: {h['text']}" for h in onpage.get("headings", [])[:30])

    prompt = f"""
You are a senior Google SEO Strategist & Technical Auditor explaining things clearly to a non-coder website owner.
Analyze this live website audit and read the extracted page copy word by word.

TARGET URL: {url}
TARGET KEYWORD (optional): {target_keyword or "Not specified (infer primary topic from page text)"}

LATEST GOOGLE SEARCH CENTRAL ANNOUNCEMENTS (real-time):
{updates_text}

ON-PAGE METRICS:
- Title ({onpage.get('title_length')} chars): {onpage.get('title')}
- Meta Description ({onpage.get('meta_description_length')} chars): {onpage.get('meta_description')}
- H1 count: {onpage.get('h1_count')} | H1s: {onpage.get('h1_texts')}
- Skipped heading levels: {onpage.get('skipped_heading_levels')}
- Word count: {onpage.get('word_count')} | Readability: {onpage.get('readability_score')} ({onpage.get('readability_label')})
- Top keywords: {onpage.get('top_keywords', [])[:8]}
- Target keyword report: {onpage.get('keyword_report')}
- Images total: {onpage.get('total_images')} | Missing alt: {onpage.get('missing_alt_count')}
- Trust signals (E-E-A-T): {onpage.get('trust_signals')}

HEADING OUTLINE:
{headings_preview}

TECHNICAL METRICS:
- Status: {technical.get('status_code')} | HTTPS: {technical.get('is_https')} | Response ms: {technical.get('response_time_ms')}
- Canonical: {technical.get('canonical_url')} (matches final: {technical.get('canonical_matches_final')})
- Noindex: {technical.get('is_noindex')} | Blocked by robots.txt: {technical.get('blocked_by_robots')}
- Sitemap exists: {technical.get('sitemap_info', {}).get('exists')} ({technical.get('sitemap_info', {}).get('url_count')} URLs)
- JSON-LD Schema types: {technical.get('schema_types')}
- Broken links count: {len(technical.get('broken_links', []))}

PAGESPEED INSIGHTS:
- Mobile: {pagespeed.get('mobile')}
- Desktop: {pagespeed.get('desktop')}

OFF-PAGE / SOCIAL:
- Open Graph: {offpage.get('open_graph')}
- Open PageRank: {offpage.get('open_pagerank')}
- External domains linked: {len(offpage.get('external_domains', []))}

EXTRACTED PAGE TEXT (word-by-word reading):
\"\"\"
{page_text_excerpt}
\"\"\"

INSTRUCTIONS:
1. Give an honest **Executive Summary** of how ready this page is to rank on Google right now (including Helpful Content / E-E-A-T / Spam Policy alignment).
2. Review the **Word-by-Word Copy & Content Quality** (clarity, intent match, thin sections, missing subtopics, tone, keyword usage).
3. Provide a **Prioritized Action Plan** (High, Medium, Low priority) covering On-Page, Technical, Performance, and Off-Page SEO.
4. CRITICAL RULE: For **every single suggestion**, strictly provide:
   - **What to change**
   - **Evidence found on this page**
   - **Valid Reason & Google SEO Rule** (cite the real SEO principle or latest Google guideline)
   - **Step-by-step fix** written simply for a non-coder (include ready-to-copy improved Title / Meta Description / H1 examples if weak).
5. End with **Safe, Legal Off-Page Next Steps** (never suggest buying links or spam).
"""

    config = None
    if use_search_grounding:
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.3,
        )
    else:
        config = types.GenerateContentConfig(temperature=0.3)

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=config,
        )
        return {"text": response.text or "", "grounded": use_search_grounding}
    except Exception as exc:
        if use_search_grounding:
            # Retry once without Google Search Grounding in case the free-tier key doesn't enable grounding
            try:
                response = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.3),
                )
                return {
                    "text": response.text or "",
                    "grounded": False,
                    "note": f"Ran without Search Grounding fallback ({exc})",
                }
            except Exception as exc2:
                return {"error": str(exc2)}
        return {"error": str(exc)}
