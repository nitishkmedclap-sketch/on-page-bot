from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from seo_bot.crawler import PageCrawlResult, SiteCrawlResult

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below",
    "between", "both", "but", "by", "can", "could", "did", "do", "does", "doing",
    "down", "during", "each", "few", "for", "from", "further", "had", "has", "have",
    "having", "he", "her", "here", "hers", "herself", "him", "himself", "his", "how",
    "i", "if", "in", "into", "is", "it", "its", "itself", "just", "me", "more",
    "most", "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once",
    "only", "or", "other", "our", "ours", "ourselves", "out", "over", "own", "same",
    "she", "should", "so", "some", "such", "than", "that", "the", "their", "theirs",
    "them", "themselves", "then", "there", "these", "they", "this", "those", "through",
    "to", "too", "under", "until", "up", "very", "was", "we", "were", "what", "when",
    "where", "which", "while", "who", "whom", "why", "will", "with", "you", "your",
    "yours", "yourself", "yourselves",
}

SOCIAL_DOMAINS = (
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "linkedin.com",
    "youtube.com",
    "github.com",
    "tiktok.com",
    "pinterest.com",
)


def _count_syllables(word: str) -> int:
    word = re.sub(r"[^a-z]", "", word.lower())
    if not word:
        return 0
    if len(word) <= 3:
        return 1
    word = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", word)
    word = re.sub(r"^y", "", word)
    vowels = re.findall(r"[aeiouy]{1,2}", word)
    return max(1, len(vowels))


def _flesch_reading_ease(words: list[str], sentence_count: int) -> tuple[float, str]:
    if not words or sentence_count <= 0:
        return 0.0, "Not enough text"
    syllables = sum(_count_syllables(w) for w in words)
    asl = len(words) / sentence_count
    asw = syllables / len(words)
    score = round(206.835 - (1.015 * asl) - (84.6 * asw), 1)
    score = max(0.0, min(100.0, score))
    if score >= 80:
        label = "Easy to read"
    elif score >= 60:
        label = "Standard / Good"
    elif score >= 40:
        label = "Moderately difficult"
    else:
        label = "Hard to read (simplify sentences)"
    return score, label


def extract_visible_text(html: str) -> str:
    """Extract clean visible text from HTML, removing scripts/styles."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def analyze_onpage(page: PageCrawlResult, target_keyword: str = "") -> dict[str, Any]:
    """Perform word-by-word and on-page SEO analysis."""
    if not page.html:
        return {"error": "No HTML content available to analyze."}

    soup = BeautifulSoup(page.html, "lxml")

    title_tag = soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag else ""

    meta_desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_description = (meta_desc_tag.get("content") or "").strip() if meta_desc_tag else ""

    # Headings H1-H6
    headings: list[dict[str, Any]] = []
    skipped_levels: list[str] = []
    prev_level = 0
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        level = int(tag.name[1])
        text = tag.get_text(" ", strip=True)
        if prev_level and level > prev_level + 1:
            skipped_levels.append(f"H{prev_level} -> H{level} ('{text[:40]}')")
        prev_level = level
        headings.append({"level": tag.name.upper(), "text": text})

    h1_list = [h["text"] for h in headings if h["level"] == "H1"]

    # Images audit
    images = soup.find_all("img")
    missing_alt = []
    empty_alt_count = 0
    missing_lazy_count = 0
    for img in images:
        src = (img.get("src") or img.get("data-src") or "").strip()
        if "alt" not in img.attrs:
            missing_alt.append(src or "[no src]")
        elif not (img.get("alt") or "").strip():
            empty_alt_count += 1
        if not img.get("loading"):
            missing_lazy_count += 1

    # Word-by-word analysis
    visible_text = extract_visible_text(page.html)
    raw_words = re.findall(r"[A-Za-z0-9']+", visible_text)
    lower_words = [w.lower() for w in raw_words if len(w) > 1]
    filtered_words = [w for w in lower_words if w not in STOPWORDS and not w.isdigit()]

    sentences = [s.strip() for s in re.split(r"[.!?]+", visible_text) if len(s.strip()) > 3]
    sentence_count = max(1, len(sentences)) if raw_words else 0
    word_count = len(raw_words)
    unique_words = len(set(lower_words))
    avg_sentence_len = round(word_count / sentence_count, 1) if sentence_count else 0.0
    readability_score, readability_label = _flesch_reading_ease(raw_words, sentence_count)

    # Top n-grams
    unigrams = Counter(filtered_words).most_common(12)
    bigrams = Counter(
        f"{filtered_words[i]} {filtered_words[i + 1]}"
        for i in range(len(filtered_words) - 1)
    ).most_common(8)

    top_keywords = [
        {
            "term": term,
            "count": count,
            "density_pct": round((count / max(1, word_count)) * 100, 2),
        }
        for term, count in unigrams
    ]
    top_phrases = [
        {"phrase": phrase, "count": count} for phrase, count in bigrams if count >= 2
    ]

    # Target keyword check
    kw = target_keyword.strip().lower()
    keyword_report: dict[str, Any] | None = None
    if kw:
        first_100 = " ".join(lower_words[:100])
        kw_count = len(re.findall(r"\b" + re.escape(kw) + r"\b", visible_text.lower()))
        kw_density = round((kw_count * max(1, len(kw.split())) / max(1, word_count)) * 100, 2)
        alt_texts = " ".join((img.get("alt") or "").lower() for img in images)
        keyword_report = {
            "keyword": target_keyword.strip(),
            "in_title": kw in title.lower(),
            "in_meta_description": kw in meta_description.lower(),
            "in_h1": any(kw in h.lower() for h in h1_list),
            "in_subheadings": any(kw in h["text"].lower() for h in headings if h["level"] != "H1"),
            "in_url": kw.replace(" ", "-") in page.final_url.lower() or kw.replace(" ", "") in page.final_url.lower(),
            "in_first_100_words": kw in first_100,
            "in_image_alt": kw in alt_texts,
            "occurrences": kw_count,
            "density_pct": kw_density,
        }

    # Trust / E-E-A-T cues
    all_links_text = " ".join(
        f"{a.get_text(' ', strip=True)} {a.get('href', '')}".lower()
        for a in soup.find_all("a", href=True)
    )
    trust_signals = {
        "has_about_link": "about" in all_links_text,
        "has_contact_link": "contact" in all_links_text,
        "has_privacy_policy": "privacy" in all_links_text,
        "has_terms_link": "terms" in all_links_text,
        "has_author_meta": bool(soup.find("meta", attrs={"name": re.compile(r"author", re.I)})),
    }

    return {
        "title": title,
        "title_length": len(title),
        "meta_description": meta_description,
        "meta_description_length": len(meta_description),
        "h1_count": len(h1_list),
        "h1_texts": h1_list,
        "headings": headings,
        "skipped_heading_levels": skipped_levels,
        "total_images": len(images),
        "missing_alt_count": len(missing_alt),
        "missing_alt_images": missing_alt[:15],
        "empty_alt_count": empty_alt_count,
        "missing_lazy_count": missing_lazy_count,
        "word_count": word_count,
        "unique_word_count": unique_words,
        "sentence_count": sentence_count,
        "avg_sentence_length": avg_sentence_len,
        "estimated_read_minutes": round(word_count / 200, 1) if word_count else 0.0,
        "readability_score": readability_score,
        "readability_label": readability_label,
        "top_keywords": top_keywords,
        "top_phrases": top_phrases,
        "keyword_report": keyword_report,
        "trust_signals": trust_signals,
        "visible_text": visible_text,
    }


def analyze_technical(crawl: SiteCrawlResult) -> dict[str, Any]:
    """Analyze technical SEO factors for the crawled page/site."""
    page = crawl.primary_page
    soup = BeautifulSoup(page.html, "lxml") if page.html else BeautifulSoup("", "lxml")

    canonical_tag = soup.find("link", attrs={"rel": lambda v: v and "canonical" in [x.lower() for x in (v if isinstance(v, list) else [v])]})
    canonical_url = (canonical_tag.get("href") or "").strip() if canonical_tag else ""

    meta_robots_tag = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
    meta_robots = (meta_robots_tag.get("content") or "").strip().lower() if meta_robots_tag else ""

    viewport_tag = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    has_viewport = bool(viewport_tag and viewport_tag.get("content"))

    html_tag = soup.find("html")
    html_lang = (html_tag.get("lang") or "").strip() if html_tag else ""

    has_charset = bool(soup.find("meta", attrs={"charset": True}) or soup.find("meta", attrs={"http-equiv": re.compile(r"content-type", re.I)}))
    has_favicon = bool(soup.find("link", attrs={"rel": lambda v: v and any("icon" in x.lower() for x in (v if isinstance(v, list) else [v]))}))

    # Structured data (JSON-LD)
    schema_types: list[str] = []
    invalid_schemas: list[str] = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"application/ld\+json", re.I)}):
        raw_json = (script.string or script.get_text() or "").strip()
        if not raw_json:
            continue
        try:
            data = json.loads(raw_json)
            items = data if isinstance(data, list) else [data]
            for item in items:
                if isinstance(item, dict):
                    if "@graph" in item and isinstance(item["@graph"], list):
                        for g in item["@graph"]:
                            if isinstance(g, dict) and "@type" in g:
                                schema_types.append(str(g["@type"]))
                    elif "@type" in item:
                        schema_types.append(str(item["@type"]))
        except Exception as exc:
            invalid_schemas.append(str(exc))

    broken_links = [lnk for lnk in page.links if lnk.is_broken]
    error_pages = [
        {"url": p.final_url, "status_code": p.status_code, "error": p.error}
        for p in crawl.crawled_pages
        if p.error or (p.status_code is not None and p.status_code >= 400)
    ]

    x_robots = page.headers.get("x-robots-tag", "").lower()
    is_noindex = "noindex" in meta_robots or "noindex" in x_robots

    return {
        "is_https": page.final_url.startswith("https://"),
        "status_code": page.status_code,
        "response_time_ms": page.response_time_ms,
        "html_size_kb": round(page.content_bytes / 1024, 1),
        "redirect_count": len(page.redirect_chain),
        "redirect_chain": page.redirect_chain,
        "canonical_url": canonical_url,
        "canonical_matches_final": bool(canonical_url and canonical_url.rstrip("/") == page.final_url.rstrip("/")),
        "meta_robots": meta_robots,
        "x_robots_tag": x_robots,
        "is_noindex": is_noindex,
        "has_viewport": has_viewport,
        "html_lang": html_lang,
        "has_charset": has_charset,
        "has_favicon": has_favicon,
        "content_encoding": page.headers.get("content-encoding", "none"),
        "cache_control": page.headers.get("cache-control", "not set"),
        "schema_types": list(dict.fromkeys(schema_types)),
        "invalid_schemas": invalid_schemas,
        "robots_txt": crawl.robots_txt,
        "sitemap_info": crawl.sitemap_info,
        "blocked_by_robots": crawl.blocked_by_robots,
        "total_links_found": len(page.links),
        "broken_links": broken_links,
        "pages_crawled": len(crawl.crawled_pages),
        "error_pages": error_pages,
    }


def analyze_offpage(page: PageCrawlResult, open_pagerank: dict[str, Any] | None = None) -> dict[str, Any]:
    """Analyze off-page readiness, social metadata, outbound links, and domain rank."""
    soup = BeautifulSoup(page.html, "lxml") if page.html else BeautifulSoup("", "lxml")

    def _meta_prop(prop: str) -> str:
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        return (tag.get("content") or "").strip() if tag else ""

    og = {
        "og:title": _meta_prop("og:title"),
        "og:description": _meta_prop("og:description"),
        "og:image": _meta_prop("og:image"),
        "og:url": _meta_prop("og:url"),
        "og:type": _meta_prop("og:type"),
    }
    twitter = {
        "twitter:card": _meta_prop("twitter:card"),
        "twitter:title": _meta_prop("twitter:title"),
        "twitter:description": _meta_prop("twitter:description"),
        "twitter:image": _meta_prop("twitter:image"),
    }

    internal_links = [lnk for lnk in page.links if lnk.link_type == "internal"]
    external_links = [lnk for lnk in page.links if lnk.link_type == "external"]
    nofollow_external = [lnk for lnk in external_links if "nofollow" in lnk.rel.lower()]
    external_domains = sorted({urlparse(lnk.url).netloc.lower() for lnk in external_links})
    social_links = [
        lnk.url
        for lnk in external_links
        if any(sd in urlparse(lnk.url).netloc.lower() for sd in SOCIAL_DOMAINS)
    ]

    return {
        "open_graph": og,
        "twitter_cards": twitter,
        "internal_link_count": len(internal_links),
        "external_link_count": len(external_links),
        "nofollow_external_count": len(nofollow_external),
        "external_domains": external_domains[:25],
        "social_profiles_found": list(dict.fromkeys(social_links)),
        "open_pagerank": open_pagerank or {"available": False},
    }
