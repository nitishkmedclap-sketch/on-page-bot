from __future__ import annotations

import time
import urllib.robotparser
from collections import deque
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

USER_AGENT = "LegalSEOBot/1.0 (+https://developers.google.com/search/docs)"
DEFAULT_TIMEOUT = 15.0


@dataclass
class LinkCheckResult:
    url: str
    link_type: str  # "internal" or "external"
    anchor_text: str
    rel: str
    status_code: int | None = None
    error: str | None = None
    is_broken: bool = False


@dataclass
class PageCrawlResult:
    requested_url: str
    final_url: str
    status_code: int | None
    response_time_ms: float
    redirect_chain: list[dict[str, Any]] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    html: str = ""
    content_type: str = ""
    content_bytes: int = 0
    error: str | None = None
    links: list[LinkCheckResult] = field(default_factory=list)


@dataclass
class SiteCrawlResult:
    root_url: str
    primary_page: PageCrawlResult
    crawled_pages: list[PageCrawlResult] = field(default_factory=list)
    robots_txt: dict[str, Any] = field(default_factory=dict)
    sitemap_info: dict[str, Any] = field(default_factory=dict)
    blocked_by_robots: bool = False


def normalize_url(raw_url: str) -> str:
    """Ensure a URL has a valid http/https scheme."""
    url = raw_url.strip()
    if not url:
        raise ValueError("Please enter a website URL.")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parsed = urlparse(url)
    if not parsed.netloc:
        raise ValueError(f"Invalid URL: {raw_url}")
    return url


def _is_same_site(url_a: str, url_b: str) -> bool:
    host_a = urlparse(url_a).netloc.lower().removeprefix("www.")
    host_b = urlparse(url_b).netloc.lower().removeprefix("www.")
    return host_a == host_b


def fetch_robots_txt(client: httpx.Client, root_url: str) -> dict[str, Any]:
    """Fetch and parse robots.txt for the target site."""
    parsed = urlparse(root_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    info: dict[str, Any] = {
        "url": robots_url,
        "exists": False,
        "status_code": None,
        "content": "",
        "sitemaps": [],
        "allows_target": True,
        "error": None,
    }
    try:
        resp = client.get(robots_url, follow_redirects=True)
        info["status_code"] = resp.status_code
        if resp.status_code == 200 and "text" in resp.headers.get("content-type", "text").lower():
            info["exists"] = True
            info["content"] = resp.text[:10000]
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(resp.text.splitlines())
            info["allows_target"] = rp.can_fetch("*", root_url)
            for line in resp.text.splitlines():
                if line.lower().strip().startswith("sitemap:"):
                    sitemap_url = line.split(":", 1)[1].strip()
                    if sitemap_url:
                        info["sitemaps"].append(sitemap_url)
    except Exception as exc:
        info["error"] = str(exc)
    return info


def fetch_sitemap(client: httpx.Client, root_url: str, declared_sitemaps: list[str]) -> dict[str, Any]:
    """Fetch and inspect sitemap.xml (from robots.txt or default /sitemap.xml)."""
    parsed = urlparse(root_url)
    candidates = list(dict.fromkeys(declared_sitemaps or [f"{parsed.scheme}://{parsed.netloc}/sitemap.xml"]))
    info: dict[str, Any] = {
        "checked_urls": candidates,
        "found_url": None,
        "exists": False,
        "url_count": 0,
        "is_sitemap_index": False,
        "sample_urls": [],
        "error": None,
    }
    for sm_url in candidates[:3]:
        try:
            resp = client.get(sm_url, follow_redirects=True)
            if resp.status_code == 200 and ("xml" in resp.text[:200].lower() or "<urlset" in resp.text.lower() or "<sitemapindex" in resp.text.lower()):
                soup = BeautifulSoup(resp.text, "xml")
                locs = [loc.get_text(strip=True) for loc in soup.find_all("loc")]
                info["found_url"] = str(resp.url)
                info["exists"] = True
                info["is_sitemap_index"] = bool(soup.find("sitemapindex"))
                info["url_count"] = len(locs)
                info["sample_urls"] = locs[:15]
                return info
        except Exception as exc:
            info["error"] = str(exc)
    return info


def _fetch_single_page(client: httpx.Client, url: str) -> PageCrawlResult:
    """Fetch a single URL, capturing status, timing, redirects, headers, and HTML."""
    start = time.perf_counter()
    try:
        resp = client.get(url, follow_redirects=True)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        redirects = [
            {"url": str(r.url), "status_code": r.status_code, "location": r.headers.get("location", "")}
            for r in resp.history
        ]
        headers = {k.lower(): v for k, v in resp.headers.items()}
        content_type = headers.get("content-type", "")
        is_html = "html" in content_type.lower() or "<html" in resp.text[:500].lower()
        return PageCrawlResult(
            requested_url=url,
            final_url=str(resp.url),
            status_code=resp.status_code,
            response_time_ms=elapsed_ms,
            redirect_chain=redirects,
            headers=headers,
            html=resp.text if is_html else "",
            content_type=content_type,
            content_bytes=len(resp.content),
        )
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        return PageCrawlResult(
            requested_url=url,
            final_url=url,
            status_code=None,
            response_time_ms=elapsed_ms,
            error=str(exc),
        )


def _extract_and_check_links(
    client: httpx.Client,
    page: PageCrawlResult,
    max_links_to_check: int = 35,
) -> list[LinkCheckResult]:
    """Extract links from a page and politely verify their HTTP status codes."""
    if not page.html:
        return []
    soup = BeautifulSoup(page.html, "lxml")
    seen: dict[str, LinkCheckResult] = {}
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        abs_url = urljoin(page.final_url, href).split("#")[0]
        if not abs_url.startswith(("http://", "https://")):
            continue
        if abs_url not in seen:
            rel_val = " ".join(a_tag.get("rel", [])) if isinstance(a_tag.get("rel"), list) else str(a_tag.get("rel", ""))
            seen[abs_url] = LinkCheckResult(
                url=abs_url,
                link_type="internal" if _is_same_site(page.final_url, abs_url) else "external",
                anchor_text=a_tag.get_text(" ", strip=True)[:120],
                rel=rel_val.strip(),
            )

    results = list(seen.values())
    for item in results[:max_links_to_check]:
        try:
            resp = client.head(item.url, follow_redirects=True, timeout=8.0)
            if resp.status_code in (403, 405, 501):
                resp = client.get(item.url, follow_redirects=True, timeout=8.0)
            item.status_code = resp.status_code
            item.is_broken = resp.status_code >= 400
        except Exception as exc:
            item.error = str(exc)
            item.is_broken = True
    return results


def crawl_site(raw_url: str, max_pages: int = 1, check_links: bool = True) -> SiteCrawlResult:
    """Legally crawl the target URL (and optionally internal pages) respecting robots.txt."""
    target_url = normalize_url(raw_url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    with httpx.Client(headers=headers, timeout=DEFAULT_TIMEOUT) as client:
        robots = fetch_robots_txt(client, target_url)
        sitemap = fetch_sitemap(client, target_url, robots.get("sitemaps", []))

        primary = _fetch_single_page(client, target_url)
        if check_links and primary.html:
            primary.links = _extract_and_check_links(client, primary)

        crawled_pages = [primary]
        if max_pages > 1 and primary.html and robots.get("allows_target", True):
            visited = {primary.final_url, target_url}
            queue = deque(
                link.url
                for link in primary.links
                if link.link_type == "internal" and not link.is_broken
            )
            while queue and len(crawled_pages) < max_pages:
                next_url = queue.popleft()
                if next_url in visited:
                    continue
                visited.add(next_url)
                sub_page = _fetch_single_page(client, next_url)
                crawled_pages.append(sub_page)

    return SiteCrawlResult(
        root_url=target_url,
        primary_page=primary,
        crawled_pages=crawled_pages,
        robots_txt=robots,
        sitemap_info=sitemap,
        blocked_by_robots=not robots.get("allows_target", True),
    )
