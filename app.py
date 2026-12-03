from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv, set_key

from seo_bot.analyzers import analyze_offpage, analyze_onpage, analyze_technical
from seo_bot.crawler import crawl_site
from seo_bot.google_services import (
    fetch_latest_google_seo_updates,
    fetch_open_pagerank,
    fetch_pagespeed_insights,
    generate_ai_seo_advice,
)
from seo_bot.scoring import build_rule_based_audit

ENV_PATH = Path(__file__).parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

st.set_page_config(
    page_title="Legal Real-Time SEO Audit Bot",
    page_icon="🔍",
    layout="wide",
)


def _save_keys_to_env(gemini_key: str, pagespeed_key: str, opr_key: str) -> None:
    if not ENV_PATH.exists():
        ENV_PATH.write_text("", encoding="utf-8")
    set_key(str(ENV_PATH), "GEMINI_API_KEY", gemini_key.strip())
    set_key(str(ENV_PATH), "PAGESPEED_API_KEY", pagespeed_key.strip())
    set_key(str(ENV_PATH), "OPENPAGERANK_API_KEY", opr_key.strip())


def _build_markdown_report(
    url: str,
    audit: dict,
    onpage: dict,
    technical: dict,
    offpage: dict,
    pagespeed: dict,
    ai_advice: dict,
) -> str:
    lines = [
        f"# SEO Audit Report: {url}",
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        f"## Overall SEO Score: {audit['overall_score']}/100",
        f"- Critical Issues: {audit['critical_count']}",
        f"- Warnings: {audit['warning_count']}",
        f"- Passed Checks: {audit['passed_count']}",
        "",
        "## Issues & Recommendations (With Valid Reasons)",
    ]
    for issue in audit["issues"]:
        if issue.severity == "Passed":
            continue
        lines.extend(
            [
                f"### [{issue.severity}] {issue.title} ({issue.category})",
                f"- **Evidence:** {issue.evidence}",
                f"- **Why it matters (Reason):** {issue.reason}",
                f"- **What to do next:** {issue.next_step}",
                "",
            ]
        )

    lines.extend(
        [
            "## On-Page Snapshot",
            f"- Title ({onpage.get('title_length', 0)} chars): {onpage.get('title', '')}",
            f"- Meta Description ({onpage.get('meta_description_length', 0)} chars): {onpage.get('meta_description', '')}",
            f"- Word Count: {onpage.get('word_count', 0)}",
            f"- Readability: {onpage.get('readability_score', 0)} ({onpage.get('readability_label', '')})",
            "",
            "## Technical Snapshot",
            f"- Status Code: {technical.get('status_code')}",
            f"- HTTPS: {technical.get('is_https')}",
            f"- Canonical: {technical.get('canonical_url') or 'Missing'}",
            f"- Sitemap Found: {technical.get('sitemap_info', {}).get('exists')}",
            f"- Schema Types: {', '.join(technical.get('schema_types', [])) or 'None'}",
            "",
        ]
    )

    if pagespeed.get("mobile") and not pagespeed["mobile"].get("error"):
        mob = pagespeed["mobile"]
        lines.extend(
            [
                "## Google PageSpeed Insights (Mobile)",
                f"- Scores: {mob.get('scores')}",
                f"- Core Web Vitals: {mob.get('vitals')}",
                "",
            ]
        )

    if ai_advice and ai_advice.get("text"):
        lines.extend(["## AI SEO Strategist Advice", ai_advice["text"], ""])

    return "\n".join(lines)


st.title("🔍 Legal Real-Time SEO Audit Bot")
st.caption(
    "100% legal & official: crawls your page respectfully, reads copy word-by-word, runs Google PageSpeed Insights, "
    "fetches live Google Search Central updates, and explains every fix with a valid reason."
)

with st.sidebar:
    st.header("🔑 Free API Keys (Optional)")
    st.info(
        "The crawler & rule-based SEO audit work **even with zero keys**. "
        "Add free keys below for AI word-by-word coaching, higher PageSpeed limits, and Domain Rank."
    )
    gemini_key = st.text_input(
        "Google Gemini API Key (Free tier)",
        value=os.getenv("GEMINI_API_KEY", ""),
        type="password",
        help="Get a free key at aistudio.google.com",
    )
    pagespeed_key = st.text_input(
        "Google PageSpeed API Key (Free)",
        value=os.getenv("PAGESPEED_API_KEY", ""),
        type="password",
        help="Free key from Google Cloud Console (PageSpeed Insights API). Works without a key at lower limits.",
    )
    opr_key = st.text_input(
        "Open PageRank API Key (Free, optional)",
        value=os.getenv("OPENPAGERANK_API_KEY", ""),
        type="password",
        help="Free key at domcop.com/openpagerank for basic off-page domain rank.",
    )

    if st.button("💾 Save Keys Locally (.env)"):
        _save_keys_to_env(gemini_key, pagespeed_key, opr_key)
        st.success("Saved safely to .env on your PC!")

    st.divider()
    st.header("⚙️ Scan Options")
    max_pages = st.slider(
        "Pages to crawl for errors",
        min_value=1,
        max_value=15,
        value=1,
        help="1 = fast single-page audit. Increase up to 15 to scan internal pages for 404/500 errors.",
    )
    run_pagespeed = st.checkbox("Run Real-Time Google PageSpeed Insights", value=True)
    run_ai = st.checkbox("Run Gemini AI Word-by-Word Advisor", value=bool(gemini_key))
    use_grounding = st.checkbox(
        "Use Google Search Grounding in AI",
        value=True,
        help="Lets Gemini check live web/Google SEO rules (falls back automatically if unavailable on your key).",
    )

col1, col2 = st.columns([3, 1.5])
with col1:
    url_input = st.text_input(
        "Website URL to Audit",
        placeholder="https://example.com or example.com/my-page",
    )
with col2:
    keyword_input = st.text_input(
        "Target Keyword (Optional)",
        placeholder="e.g., best running shoes",
    )

start_btn = st.button("🚀 Run Full SEO Audit", type="primary", use_container_width=True)

if start_btn:
    if not url_input.strip():
        st.error("Please enter a website URL first.")
        st.stop()

    progress = st.progress(0, text="Starting legal website crawl...")
    try:
        crawl = crawl_site(url_input, max_pages=max_pages, check_links=True)
    except Exception as exc:
        st.error(f"Could not crawl URL: {exc}")
        st.stop()

    progress.progress(25, text="Reading page word-by-word & analyzing On-Page / Technical SEO...")
    onpage = analyze_onpage(crawl.primary_page, target_keyword=keyword_input)
    technical = analyze_technical(crawl)

    opr_data = fetch_open_pagerank(crawl.primary_page.final_url, api_key=opr_key)
    offpage = analyze_offpage(crawl.primary_page, open_pagerank=opr_data)

    pagespeed: dict = {}
    if run_pagespeed:
        progress.progress(45, text="Running real-time Google PageSpeed Insights (Mobile & Desktop)...")
        pagespeed = fetch_pagespeed_insights(crawl.primary_page.final_url, api_key=pagespeed_key)

    progress.progress(70, text="Fetching latest official Google Search Central updates...")
    google_updates = fetch_latest_google_seo_updates(limit=6)

    audit = build_rule_based_audit(onpage, technical, offpage, pagespeed)

    ai_advice: dict = {}
    if run_ai and gemini_key.strip():
        progress.progress(85, text="AI Strategist reading page word-by-word and preparing reasoned fixes...")
        ai_advice = generate_ai_seo_advice(
            api_key=gemini_key,
            url=crawl.primary_page.final_url,
            target_keyword=keyword_input,
            onpage=onpage,
            technical=technical,
            offpage=offpage,
            pagespeed=pagespeed,
            google_updates=google_updates,
            use_search_grounding=use_grounding,
        )

    progress.progress(100, text="Audit complete!")
    st.session_state["last_report"] = {
        "crawl": crawl,
        "onpage": onpage,
        "technical": technical,
        "offpage": offpage,
        "pagespeed": pagespeed,
        "google_updates": google_updates,
        "audit": audit,
        "ai_advice": ai_advice,
    }

report = st.session_state.get("last_report")
if report:
    crawl = report["crawl"]
    onpage = report["onpage"]
    technical = report["technical"]
    offpage = report["offpage"]
    pagespeed = report["pagespeed"]
    google_updates = report["google_updates"]
    audit = report["audit"]
    ai_advice = report["ai_advice"]

    st.divider()
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("SEO Health Score", f"{audit['overall_score']}/100")
    m2.metric("Critical Errors", audit["critical_count"])
    m3.metric("Warnings", audit["warning_count"])
    m4.metric("Word Count", onpage.get("word_count", 0))
    mob_perf = pagespeed.get("mobile", {}).get("scores", {}).get("performance")
    m5.metric("Mobile Speed", f"{mob_perf}/100" if mob_perf is not None else "N/A")

    md_report = _build_markdown_report(
        crawl.primary_page.final_url, audit, onpage, technical, offpage, pagespeed, ai_advice
    )
    st.download_button(
        "⬇️ Download Full SEO Report (.md)",
        data=md_report,
        file_name="seo_audit_report.md",
        mime="text/markdown",
    )

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "🚨 Overview & Errors",
            "📝 On-Page & Word-by-Word",
            "⚙️ Technical & Google Speed",
            "🌐 Off-Page & Social",
            "🤖 AI Advisor & Google Updates",
        ]
    )

    with tab1:
        st.subheader("Issues Found & What To Do Next (With Valid Reasons)")
        for sev, icon in [("Critical", "🔴"), ("Warning", "🟡"), ("Passed", "🟢")]:
            filtered = [i for i in audit["issues"] if i.severity == sev]
            if not filtered:
                continue
            with st.expander(f"{icon} {sev} ({len(filtered)})", expanded=(sev != "Passed")):
                for item in filtered:
                    st.markdown(f"**{item.title}** `[{item.category}]`")
                    st.markdown(f"- **Evidence:** {item.evidence}")
                    st.markdown(f"- **Valid Reason:** {item.reason}")
                    if sev != "Passed":
                        st.markdown(f"- **Next Step:** {item.next_step}")
                    st.markdown("---")

        if technical.get("error_pages"):
            st.error("Crawled Pages Returning Errors:")
            st.dataframe(pd.DataFrame(technical["error_pages"]), use_container_width=True)

        if technical.get("broken_links"):
            st.error("Broken Links Found on Page:")
            broken_rows = [
                {
                    "URL": b.url,
                    "Type": b.link_type,
                    "Anchor Text": b.anchor_text,
                    "Status / Error": b.status_code or b.error,
                }
                for b in technical["broken_links"]
            ]
            st.dataframe(pd.DataFrame(broken_rows), use_container_width=True)

    with tab2:
        if "error" in onpage:
            st.error(onpage["error"])
        else:
            st.subheader("Title & Meta Description")
            st.write(f"**Title ({onpage['title_length']} chars):** {onpage['title'] or 'MISSING'}")
            st.write(
                f"**Meta Description ({onpage['meta_description_length']} chars):** "
                f"{onpage['meta_description'] or 'MISSING'}"
            )

            c1, c2, c3 = st.columns(3)
            c1.metric("Total Words", onpage["word_count"])
            c2.metric("Readability (Flesch)", f"{onpage['readability_score']} ({onpage['readability_label']})")
            c3.metric("Missing Image Alt", f"{onpage['missing_alt_count']} / {onpage['total_images']}")

            if onpage.get("keyword_report"):
                st.subheader(f"Target Keyword Check: '{onpage['keyword_report']['keyword']}'")
                st.json(onpage["keyword_report"])

            col_kw, col_hd = st.columns(2)
            with col_kw:
                st.subheader("Top Words Found (Word-by-Word Analysis)")
                if onpage["top_keywords"]:
                    st.dataframe(pd.DataFrame(onpage["top_keywords"]), use_container_width=True)
                if onpage["top_phrases"]:
                    st.subheader("Repeated 2-Word Phrases")
                    st.dataframe(pd.DataFrame(onpage["top_phrases"]), use_container_width=True)

            with col_hd:
                st.subheader("Heading Structure (H1–H6)")
                if onpage["headings"]:
                    st.dataframe(pd.DataFrame(onpage["headings"]), use_container_width=True)
                else:
                    st.warning("No headings (H1-H6) found on this page.")

            st.subheader("E-E-A-T / Trust Signals")
            st.json(onpage["trust_signals"])

            with st.expander("📄 View Full Extracted Page Text (Word-by-Word Reading)"):
                st.text_area("Extracted visible text", onpage["visible_text"], height=300)

    with tab3:
        st.subheader("Real-Time Google PageSpeed Insights")
        if not pagespeed:
            st.info("PageSpeed Insights was unchecked.")
        else:
            for strat in ("mobile", "desktop"):
                data = pagespeed.get(strat, {})
                st.markdown(f"### {strat.capitalize()}")
                if data.get("error"):
                    st.warning(f"Could not fetch {strat} PageSpeed: {data['error']}")
                elif data:
                    sc = data["scores"]
                    s1, s2, s3, s4 = st.columns(4)
                    s1.metric("Performance", sc.get("performance"))
                    s2.metric("SEO", sc.get("seo"))
                    s3.metric("Accessibility", sc.get("accessibility"))
                    s4.metric("Best Practices", sc.get("best_practices"))
                    st.write("**Core Web Vitals:**", data["vitals"])
                    if data["opportunities"]:
                        st.write("**Top Speed Opportunities:**")
                        st.dataframe(pd.DataFrame(data["opportunities"]), use_container_width=True)

        st.subheader("Crawlability, Indexing & Technical Details")
        tech_summary = {
            "Final URL": crawl.primary_page.final_url,
            "HTTP Status": technical["status_code"],
            "HTTPS": technical["is_https"],
            "Response Time (ms)": technical["response_time_ms"],
            "HTML Size (KB)": technical["html_size_kb"],
            "Redirects": technical["redirect_count"],
            "Canonical URL": technical["canonical_url"] or "Missing",
            "Meta Robots": technical["meta_robots"] or "Not set (indexable)",
            "Viewport Tag": technical["has_viewport"],
            "HTML Lang": technical["html_lang"] or "Missing",
            "Compression": technical["content_encoding"],
            "robots.txt Found": technical["robots_txt"].get("exists"),
            "Sitemap Found": technical["sitemap_info"].get("exists"),
            "Sitemap URLs Count": technical["sitemap_info"].get("url_count"),
            "Schema.org Types": ", ".join(technical["schema_types"]) or "None",
        }
        st.table(pd.DataFrame(list(tech_summary.items()), columns=["Check", "Result"]))

    with tab4:
        st.subheader("Off-Page & Domain Authority Signals")
        opr = offpage.get("open_pagerank", {})
        if opr.get("available"):
            o1, o2 = st.columns(2)
            o1.metric("Open PageRank (0–10)", opr.get("page_rank_decimal"))
            o2.metric("Global Domain Rank", opr.get("rank"))
        else:
            st.info(
                "Open PageRank is optional. Add a free Open PageRank API key in the sidebar to see Domain Rank. "
                "For full backlinks on your own site, connect Google Search Console (free) at search.google.com/search-console."
            )

        st.subheader("Social Sharing Readiness (Open Graph & Twitter Cards)")
        c_og, c_tw = st.columns(2)
        with c_og:
            st.write("**Open Graph Tags**")
            st.json(offpage["open_graph"])
        with c_tw:
            st.write("**Twitter / X Card Tags**")
            st.json(offpage["twitter_cards"])

        st.subheader("Links & Social Profiles")
        st.write(
            f"Internal links: **{offpage['internal_link_count']}** | "
            f"External links: **{offpage['external_link_count']}** | "
            f"Nofollow external: **{offpage['nofollow_external_count']}**"
        )
        if offpage["social_profiles_found"]:
            st.write("**Social Links Found on Page:**", offpage["social_profiles_found"])
        if offpage["external_domains"]:
            st.write("**External Domains Linked:**", offpage["external_domains"])

    with tab5:
        st.subheader("Latest Official Google Search Central Updates (Live Feed)")
        if google_updates:
            for upd in google_updates:
                src = upd.get("source", "Google")
                st.markdown(f"- **{src}:** [{upd['title']}]({upd['link']}) — *{upd['published']}*")
        else:
            st.info("Could not reach the Google Search Central RSS feed right now.")

        st.divider()
        st.subheader("AI SEO Strategist (Word-by-Word Review & Valid Reasons)")
        if not gemini_key.strip():
            st.warning(
                "Enter your free **Google Gemini API Key** in the left sidebar and re-run the audit "
                "to get word-by-word copy suggestions and customized next steps."
            )
        elif ai_advice.get("error"):
            st.error(f"AI Advisor error: {ai_advice['error']}")
        elif ai_advice.get("text"):
            if ai_advice.get("note"):
                st.caption(ai_advice["note"])
            st.markdown(ai_advice["text"])
