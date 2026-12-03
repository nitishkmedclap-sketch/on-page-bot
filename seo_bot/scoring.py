from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class AuditIssue:
    severity: str  # "Critical", "Warning", "Passed"
    category: str  # "On-Page", "Technical", "Off-Page", "Performance"
    title: str
    evidence: str
    reason: str
    next_step: str


def build_rule_based_audit(
    onpage: dict[str, Any],
    technical: dict[str, Any],
    offpage: dict[str, Any],
    pagespeed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate deterministic SEO scores and reasoned recommendations."""
    issues: list[AuditIssue] = []

    def add(severity: str, category: str, title: str, evidence: str, reason: str, next_step: str) -> None:
        issues.append(AuditIssue(severity, category, title, evidence, reason, next_step))

    # --- Technical checks ---
    status = technical.get("status_code")
    if status is None or status >= 400:
        add(
            "Critical",
            "Technical",
            "Page returned an HTTP error or could not be reached",
            f"HTTP status: {status}",
            "Google cannot index pages that fail to load or return 4xx/5xx error status codes.",
            "Fix server configuration or broken URL so the page returns HTTP 200 OK.",
        )
    else:
        add(
            "Passed",
            "Technical",
            "Page returns HTTP 200 OK",
            f"HTTP {status} in {technical.get('response_time_ms')} ms",
            "Search engines require a successful 200 status code to crawl and index content.",
            "No action needed.",
        )

    if not technical.get("is_https"):
        add(
            "Critical",
            "Technical",
            "Website is not using HTTPS",
            "Protocol is HTTP instead of HTTPS",
            "HTTPS is a confirmed Google ranking signal and protects user trust in browsers.",
            "Install a free SSL certificate (e.g., Let's Encrypt / Cloudflare) and redirect HTTP to HTTPS.",
        )
    else:
        add(
            "Passed",
            "Technical",
            "HTTPS encryption enabled",
            "Page loads securely over HTTPS",
            "Google uses HTTPS as a lightweight ranking and trust signal.",
            "No action needed.",
        )

    if technical.get("is_noindex"):
        add(
            "Critical",
            "Technical",
            "Page is blocked from Google indexing (noindex)",
            f"meta robots='{technical.get('meta_robots')}' x-robots-tag='{technical.get('x_robots_tag')}'",
            "A 'noindex' directive explicitly instructs Google to drop this page from search results.",
            "Remove 'noindex' from the meta robots tag or HTTP headers if this page should rank on Google.",
        )

    if technical.get("blocked_by_robots"):
        add(
            "Critical",
            "Technical",
            "URL is disallowed in robots.txt",
            f"robots.txt blocks crawling for {technical['robots_txt'].get('url')}",
            "Googlebot cannot crawl pages disallowed in robots.txt, preventing content evaluation.",
            "Update robots.txt to allow crawling of important public pages.",
        )

    if not technical.get("has_viewport"):
        add(
            "Critical",
            "Technical",
            "Missing mobile viewport meta tag",
            "No <meta name='viewport'> found",
            "Google uses mobile-first indexing; without a viewport tag, pages render poorly on phones.",
            "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"> inside <head>.",
        )
    else:
        add(
            "Passed",
            "Technical",
            "Mobile viewport tag configured",
            "Viewport meta tag present",
            "Supports responsive layout for Google's mobile-first indexing.",
            "No action needed.",
        )

    if not technical.get("canonical_url"):
        add(
            "Warning",
            "Technical",
            "Missing canonical tag",
            "No <link rel='canonical'> tag found",
            "Canonical tags prevent duplicate-content issues when URLs have query parameters or trailing-slash variants.",
            "Add a self-referencing <link rel=\"canonical\" href=\"YOUR_PREFERRED_URL\"> in <head>.",
        )
    else:
        add(
            "Passed",
            "Technical",
            "Canonical tag present",
            f"Canonical: {technical.get('canonical_url')}",
            "Helps Google consolidate ranking signals onto your preferred URL.",
            "No action needed.",
        )

    if not technical.get("robots_txt", {}).get("exists"):
        add(
            "Warning",
            "Technical",
            "Missing robots.txt file",
            f"Checked {technical.get('robots_txt', {}).get('url')}",
            "A clean robots.txt guides crawlers efficiently and points them to your XML sitemap.",
            "Create a /robots.txt file allowing public pages and referencing your Sitemap URL.",
        )

    if not technical.get("sitemap_info", {}).get("exists"):
        add(
            "Warning",
            "Technical",
            "No XML sitemap detected",
            "Checked sitemap locations declared in robots.txt and /sitemap.xml",
            "XML sitemaps help Google discover new or updated URLs faster.",
            "Generate a sitemap.xml and submit it in Google Search Console.",
        )
    else:
        sm = technical["sitemap_info"]
        add(
            "Passed",
            "Technical",
            "XML sitemap found",
            f"{sm.get('found_url')} ({sm.get('url_count')} URLs)",
            "Helps Google discover and prioritize your site's pages.",
            "Ensure sitemap stays updated and is submitted in Google Search Console.",
        )

    if not technical.get("schema_types"):
        add(
            "Warning",
            "Technical",
            "No JSON-LD structured data (Schema) found",
            "0 valid application/ld+json blocks detected",
            "Google recommends JSON-LD structured data to understand entities and unlock Rich Results.",
            "Add relevant Schema.org JSON-LD (e.g., Organization, WebSite, Article, FAQPage, Product).",
        )
    else:
        add(
            "Passed",
            "Technical",
            "JSON-LD structured data detected",
            f"Types: {', '.join(technical['schema_types'])}",
            "Helps Google understand page context and qualify for Rich Results.",
            "Validate with Google's Rich Results Test after any template changes.",
        )

    if technical.get("invalid_schemas"):
        add(
            "Critical",
            "Technical",
            "Invalid JSON-LD structured data syntax",
            "; ".join(technical["invalid_schemas"][:3]),
            "Syntax errors prevent Google from parsing your structured data.",
            "Fix malformed JSON inside <script type=\"application/ld+json\">.",
        )

    broken_links = technical.get("broken_links", [])
    if broken_links:
        sample = ", ".join(f"{b.url} ({b.status_code or b.error})" for b in broken_links[:4])
        add(
            "Critical",
            "Technical",
            f"{len(broken_links)} broken link(s) detected on page",
            sample,
            "Broken links waste crawl budget, break user journeys, and leak link equity.",
            "Update or remove broken URLs or redirect old internal targets with 301 redirects.",
        )
    elif technical.get("total_links_found", 0) > 0:
        add(
            "Passed",
            "Technical",
            "No broken links detected in checked sample",
            f"Checked links among {technical.get('total_links_found')} links found",
            "Healthy internal/external links improve crawlability and user trust.",
            "No action needed.",
        )

    # --- On-Page checks ---
    if "error" not in onpage:
        title_len = onpage.get("title_length", 0)
        if title_len == 0:
            add(
                "Critical",
                "On-Page",
                "Missing <title> tag",
                "No <title> found",
                "The title tag is one of the strongest on-page signals for Google ranking and search snippet CTR.",
                "Write a unique, descriptive <title> (ideally 50-60 characters) with your main topic near the front.",
            )
        elif title_len < 30 or title_len > 65:
            add(
                "Warning",
                "On-Page",
                "Title tag length is outside optimal range",
                f"Length: {title_len} chars ('{onpage.get('title')}')",
                "Titles under 30 chars lack context; titles over ~60-65 chars often get truncated in Google SERPs.",
                "Adjust the title to ~50-60 characters while keeping it natural and compelling.",
            )
        else:
            add(
                "Passed",
                "On-Page",
                "Title tag length is optimal",
                f"{title_len} chars: '{onpage.get('title')}'",
                "Fits cleanly in Google search results and signals page topic clearly.",
                "No action needed.",
            )

        desc_len = onpage.get("meta_description_length", 0)
        if desc_len == 0:
            add(
                "Warning",
                "On-Page",
                "Missing meta description",
                "No <meta name='description'> found",
                "While not a direct ranking factor, a clear meta description improves click-through rate from Google search.",
                "Add a concise 120-155 character meta description summarizing the page's value.",
            )
        elif desc_len < 70 or desc_len > 165:
            add(
                "Warning",
                "On-Page",
                "Meta description length could be improved",
                f"Length: {desc_len} chars",
                "Descriptions too short under-explain; descriptions over ~160 chars get cut off on Google.",
                "Aim for 120-155 characters summarizing the user benefit.",
            )
        else:
            add(
                "Passed",
                "On-Page",
                "Meta description length is good",
                f"{desc_len} chars",
                "Likely to display cleanly in search snippets and boost CTR.",
                "No action needed.",
            )

        h1_count = onpage.get("h1_count", 0)
        if h1_count == 0:
            add(
                "Critical",
                "On-Page",
                "Missing H1 heading",
                "0 <h1> tags found",
                "The H1 defines the primary topic of the page for both users and search crawlers.",
                "Add a single, clear <h1> heading matching the user intent of the page.",
            )
        elif h1_count > 1:
            add(
                "Warning",
                "On-Page",
                f"Multiple H1 headings found ({h1_count})",
                " | ".join(onpage.get("h1_texts", [])[:3]),
                "Using one main H1 keeps semantic document hierarchy clean and focused.",
                "Keep one primary <h1> and convert secondary main headings to <h2>.",
            )
        else:
            add(
                "Passed",
                "On-Page",
                "Single clear H1 heading present",
                f"H1: '{onpage['h1_texts'][0]}'",
                "Establishes a clear primary topic for the page.",
                "No action needed.",
            )

        if onpage.get("skipped_heading_levels"):
            add(
                "Warning",
                "On-Page",
                "Skipped heading hierarchy levels",
                "; ".join(onpage["skipped_heading_levels"][:3]),
                "Sequential headings (H1 -> H2 -> H3) help Google and screen readers parse content structure.",
                "Fix skipped heading levels so subtopics nest sequentially.",
            )

        wc = onpage.get("word_count", 0)
        if wc < 250:
            add(
                "Warning",
                "On-Page",
                "Low visible word count (thin content risk)",
                f"Visible words: {wc}",
                "Google's Helpful Content guidelines reward comprehensive, original answers over thin pages.",
                "Expand helpful, original content if this page is meant to rank for informational or commercial queries.",
            )
        else:
            add(
                "Passed",
                "On-Page",
                "Healthy content depth",
                f"{wc} visible words ({onpage.get('readability_label')})",
                "Provides sufficient textual context for Google to understand relevance.",
                "No action needed.",
            )

        missing_alt = onpage.get("missing_alt_count", 0)
        if missing_alt > 0:
            add(
                "Warning",
                "On-Page",
                f"{missing_alt} image(s) missing alt attributes",
                ", ".join(onpage.get("missing_alt_images", [])[:3]),
                "Alt text helps Google Images understand visual content and is required for accessibility.",
                "Add descriptive alt=\"...\" text to all meaningful images (use alt=\"\" for purely decorative icons).",
            )
        elif onpage.get("total_images", 0) > 0:
            add(
                "Passed",
                "On-Page",
                "All images have alt attributes",
                f"{onpage.get('total_images')} images checked",
                "Supports Google Image search visibility and screen-reader accessibility.",
                "No action needed.",
            )

        kw_rep = onpage.get("keyword_report")
        if kw_rep:
            if kw_rep["density_pct"] > 3.5:
                add(
                    "Warning",
                    "On-Page",
                    "Possible keyword stuffing detected",
                    f"Keyword '{kw_rep['keyword']}' density is {kw_rep['density_pct']}%",
                    "Google's Spam Policies penalize unnatural keyword repetition.",
                    "Write naturally using synonyms and related terms instead of repeating the exact phrase.",
                )
            missing_spots = [
                spot
                for spot, flag in [
                    ("Title", kw_rep["in_title"]),
                    ("Meta Description", kw_rep["in_meta_description"]),
                    ("H1", kw_rep["in_h1"]),
                    ("First 100 words", kw_rep["in_first_100_words"]),
                ]
                if not flag
            ]
            if missing_spots:
                add(
                    "Warning",
                    "On-Page",
                    f"Target keyword missing in key areas",
                    f"'{kw_rep['keyword']}' not found in: {', '.join(missing_spots)}",
                    "Placing your main topic naturally in the title, H1, and opening text reinforces relevance.",
                    "Incorporate the keyword naturally into those missing sections where it helps readers.",
                )

    # --- Off-Page & Social checks ---
    og = offpage.get("open_graph", {})
    missing_og = [k for k in ("og:title", "og:description", "og:image") if not og.get(k)]
    if missing_og:
        add(
            "Warning",
            "Off-Page",
            "Incomplete Open Graph social tags",
            f"Missing: {', '.join(missing_og)}",
            "Open Graph tags control how links appear when shared on LinkedIn, Facebook, WhatsApp, and Slack, boosting off-page click-throughs and backlink shares.",
            "Add og:title, og:description, and og:image meta tags in <head>.",
        )
    else:
        add(
            "Passed",
            "Off-Page",
            "Core Open Graph tags configured",
            "og:title, og:description, and og:image present",
            "Improves shareability and CTR when users link to your page on social platforms.",
            "No action needed.",
        )

    # --- PageSpeed Insights checks ---
    if pagespeed and pagespeed.get("mobile") and not pagespeed["mobile"].get("error"):
        mob = pagespeed["mobile"]
        perf = mob.get("scores", {}).get("performance")
        if perf is not None and perf < 50:
            add(
                "Critical",
                "Performance",
                "Poor Mobile PageSpeed Performance",
                f"Mobile Performance Score: {perf}/100 (LCP: {mob.get('vitals', {}).get('LCP', 'N/A')})",
                "Google uses Core Web Vitals (LCP, CLS, INP) as page experience ranking signals, especially on mobile.",
                "Optimize largest images (WebP/AVIF), eliminate render-blocking JS/CSS, and enable caching/compression.",
            )
        elif perf is not None and perf < 90:
            add(
                "Warning",
                "Performance",
                "Mobile PageSpeed Performance needs optimization",
                f"Mobile Performance Score: {perf}/100",
                "Faster mobile pages improve user engagement, bounce rate, and Core Web Vitals compliance.",
                "Review the top Lighthouse opportunities in the Technical & Speed tab.",
            )
        elif perf is not None:
            add(
                "Passed",
                "Performance",
                "Strong Mobile PageSpeed Performance",
                f"Mobile Performance Score: {perf}/100",
                "Meets Google's fast-loading page experience expectations.",
                "No action needed.",
            )

    # Calculate deterministic score
    score = 100
    for item in issues:
        if item.severity == "Critical":
            score -= 12
        elif item.severity == "Warning":
            score -= 4
    score = max(0, min(100, score))

    return {
        "overall_score": score,
        "critical_count": sum(1 for i in issues if i.severity == "Critical"),
        "warning_count": sum(1 for i in issues if i.severity == "Warning"),
        "passed_count": sum(1 for i in issues if i.severity == "Passed"),
        "issues": issues,
    }
