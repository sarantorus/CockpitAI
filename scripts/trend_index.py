#!/usr/bin/env python3
"""
trend_index.py — Cross-source trend aggregator for the xAI knowledge base
========================================================================

Aggregates mentions of topics and keywords across:
1. X For You tweets (from catchup_archive/topics_index.json)
2. Reddit & Substack items (from catchup_archive/catchup_*.html)
3. Bookmarks (from knowledge/, must_try/, implementation/ markdown files)

Computes a recency-weighted and engagement-adjusted trend score, writes
knowledge/_trends.json, and renders the human-readable knowledge/trends.md dashboard.
"""
import argparse
import json
import math
import re
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

# Paths
WIKI = Path(__file__).resolve().parents[1]
KNOWLEDGE = WIKI / "knowledge"
IMPLEMENTATION = WIKI / "implementation"
MUST_TRY = WIKI / "must_try"
ARCHIVE = WIKI / "catchup_archive"

TOPICS_INDEX = ARCHIVE / "topics_index.json"
TRENDS_JSON = KNOWLEDGE / "_trends.json"
TRENDS_MD = KNOWLEDGE / "trends.md"

# broad category list matching SCHEMA.md / catchup.py
CATEGORIES = [
    "agents", "models", "labs", "local", "rag", "eval", 
    "training", "infra", "multimodal", "voice", "code", "safety"
]


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm_text = text[3:end]
    body = text[end + 4:].lstrip()
    fm = {}
    current_key = None
    for line in fm_text.splitlines():
        if not line.strip():
            continue
        m = re.match(r"^(\w+):\s*(.*)$", line.strip())
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1]
            if not inner.strip():
                fm[key] = []
            else:
                fm[key] = [
                    x.strip().strip('"').strip("'")
                    for x in inner.split(",")
                    if x.strip()
                ]
        else:
            fm[key] = val.strip('"').strip("'")
            current_key = key
    return fm, body


def parse_date(date_str: str) -> date | None:
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def extract_rail_stories(html: str) -> list[dict]:
    """Parse Reddit & Substack items from a rendered catchup HTML."""
    stories = []
    # Match `<article class="rail-story" data-cat="{cat}">`
    pattern = re.compile(
        r'<article class="rail-story"[^>]*data-cat="([^"]*)"[^>]*>.*?'
        r'<a class="rail-kicker"[^>]* href="([^"]*)"[^>]*>(.*?)</a>.*?'
        r'<h4 class="rail-headline"><a[^>]*>(.*?)</a></h4>(?:.*?'
        r'<p class="rail-summary">(.*?)</p>)?',
        re.DOTALL
    )
    for m in pattern.finditer(html):
        cat, url, kicker, title, summary = m.groups()
        summary = summary or ""
        # Clean tags
        title = re.sub(r"<[^>]+>", "", title).strip()
        summary = re.sub(r"<[^>]+>", "", summary).strip()
        stories.append({
            "cat": cat,
            "url": url,
            "kicker": kicker,
            "title": title,
            "summary": summary
        })
    return stories


def collect_unique_keywords(topics_idx: dict) -> set[str]:
    """Dynamically extract all 'matched_keyword' values from the X topics index."""
    keywords = set(CATEGORIES)
    for run in topics_idx.values():
        topics = run.get("topics", {})
        for kw_list in topics.values():
            for tweet in kw_list:
                kw = tweet.get("matched_keyword")
                if kw and kw.strip():
                    keywords.add(kw.strip().lower())
    return keywords


def scan_bookmarks(keywords: set[str]) -> tuple[dict, dict]:
    """Scan knowledge, implementation, must_try pages for keyword occurrences."""
    # keyword -> list of (date, file_stem)
    bookmark_mentions = defaultdict(list)
    keyword_docs = defaultdict(set)
    
    today = date.today()
    for sub in ["knowledge", "implementation", "must_try"]:
        d = WIKI / sub
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            if p.name.startswith("_"):
                continue
            try:
                fm, body = parse_frontmatter(p.read_text())
                # Use updated date, fall back to created, then filesystem mtime
                updated_str = fm.get("updated") or fm.get("created")
                updated_date = parse_date(updated_str)
                if not updated_date:
                    updated_date = datetime.fromtimestamp(p.stat().st_mtime).date()
                
                content_text = f"{p.stem} {fm.get('title', '')} {fm.get('tags', '')} {body}".lower()
                
                for kw in keywords:
                    # Match using word boundaries for precise keyword scans
                    pattern = rf"\b{re.escape(kw)}\b"
                    if re.search(pattern, content_text):
                        bookmark_mentions[kw].append({
                            "date": updated_date.isoformat(),
                            "slug": p.stem,
                            "type": sub
                        })
                        keyword_docs[kw].add(p.stem)
            except Exception:
                pass
    return bookmark_mentions, keyword_docs


def scan_rail_stories(keywords: set[str]) -> dict:
    """Scan historical daily HTML files for Reddit/Substack mentions of keywords."""
    stories_mentions = defaultdict(list)
    today = date.today()
    
    if not ARCHIVE.exists():
        return stories_mentions
        
    for p in ARCHIVE.glob("catchup_*.html"):
        m = re.match(r"catchup_(\d{4}-\d{2}-\d{2})_(\d{4})\.html", p.name)
        if not m:
            continue
        date_str = m.group(1)
        file_date = parse_date(date_str)
        if not file_date:
            continue
            
        # Limit scan to last 30 days
        if (today - file_date).days > 30:
            continue
            
        try:
            stories = extract_rail_stories(p.read_text(errors="ignore"))
            for s in stories:
                text_to_search = f"{s['kicker']} {s['title']} {s['summary']}".lower()
                for kw in keywords:
                    pattern = rf"\b{re.escape(kw)}\b"
                    if re.search(pattern, text_to_search):
                        stories_mentions[kw].append({
                            "date": date_str,
                            "title": s["title"],
                            "kicker": s["kicker"],
                            "url": s["url"],
                            "cat": s["cat"]
                        })
        except Exception:
            pass
    return stories_mentions


def compute_trends(topics_idx: dict, sim_threshold: float = 0.85) -> list[dict]:
    today = date.today()
    keywords = collect_unique_keywords(topics_idx)
    bookmark_mentions, keyword_docs = scan_bookmarks(keywords)
    stories_mentions = scan_rail_stories(keywords)
    
    # keyword -> list of tweets
    x_mentions = defaultdict(list)
    for run_label, run_data in topics_idx.items():
        run_date_str = run_data.get("date", "")
        topics = run_data.get("topics", {})
        for category, tweet_list in topics.items():
            for tweet in tweet_list:
                kw = tweet.get("matched_keyword", category).strip().lower()
                x_mentions[kw].append({
                    "date": run_date_str,
                    "handle": tweet.get("handle"),
                    "text": tweet.get("text"),
                    "url": tweet.get("url"),
                    "likes": tweet.get("likes", 0),
                    "retweets": tweet.get("retweets", 0),
                })

    trend_records = []
    for kw in sorted(keywords):
        x_list = x_mentions[kw]
        bm_list = bookmark_mentions[kw]
        rs_list = stories_mentions[kw]
        
        if not x_list and not bm_list and not rs_list:
            continue
            
        # Count mentions in recency buckets (last 7, 14, 30 days)
        m_7, m_14, m_30 = 0, 0, 0
        total_likes = 0
        total_retweets = 0
        seen_dates = set()
        context_items = []
        
        # 1. Process X tweets
        for t in x_list:
            m_date = parse_date(t["date"])
            if not m_date:
                continue
            seen_dates.add(t["date"])
            total_likes += t["likes"]
            total_retweets += t["retweets"]
            
            days_ago = (today - m_date).days
            if days_ago <= 7:
                m_7 += 1
            elif days_ago <= 14:
                m_14 += 1
            elif days_ago <= 30:
                m_30 += 1
                
            context_items.append({
                "date": t["date"],
                "source": "X",
                "label": f"@{t['handle']}",
                "text": t["text"],
                "url": t["url"]
            })
            
        # 2. Process Reddit & Substack stories
        for s in rs_list:
            m_date = parse_date(s["date"])
            if not m_date:
                continue
            seen_dates.add(s["date"])
            
            days_ago = (today - m_date).days
            if days_ago <= 7:
                m_7 += 1
            elif days_ago <= 14:
                m_14 += 1
            elif days_ago <= 30:
                m_30 += 1
                
            context_items.append({
                "date": s["date"],
                "source": "News",
                "label": s["kicker"],
                "text": s["title"],
                "url": s["url"]
            })
            
        # 3. Process Bookmarks
        for b in bm_list:
            m_date = parse_date(b["date"])
            if not m_date:
                continue
            seen_dates.add(b["date"])
            
            days_ago = (today - m_date).days
            if days_ago <= 7:
                m_7 += 1
            elif days_ago <= 14:
                m_14 += 1
            elif days_ago <= 30:
                m_30 += 1

        # Calculate Scores
        frequency_score = (m_7 * 3.0) + (m_14 * 1.5) + (m_30 * 0.5)
        engagement_score = math.log(total_likes + 2 * total_retweets + 1)
        bookmarks_bonus = len(bm_list) * 2.0
        
        trend_score = round(frequency_score + engagement_score + bookmarks_bonus, 2)
        
        # Sort context items by date descending and take top 3
        context_items.sort(key=lambda x: x["date"], reverse=True)
        top_context = context_items[:3]
        
        dates_sorted = sorted(list(seen_dates))
        
        trend_records.append({
            "keyword": kw,
            "trend_score": trend_score,
            "stats": {
                "x_mentions": len(x_list),
                "news_mentions": len(rs_list),
                "bookmark_mentions": len(bm_list),
                "total_mentions": len(x_list) + len(rs_list) + len(bm_list)
            },
            "first_seen": dates_sorted[0] if dates_sorted else None,
            "last_seen": dates_sorted[-1] if dates_sorted else None,
            "recent_days_seen": dates_sorted[-7:],
            "related_pages": sorted(list(keyword_docs[kw])),
            "context": top_context
        })
        
    trend_records.sort(key=lambda x: x["trend_score"], reverse=True)
    return trend_records


def render_trends_md(trends: list[dict]) -> str:
    today_str = date.today().isoformat()
    lines = [
        "---",
        "title: xAI Topic Trends",
        f"created: {today_str}",
        f"updated: {today_str}",
        "type: summary",
        "bucket: knowledge",
        "tags: [ai, agents, eval, tooling]",
        "sources: [index:topics_index]",
        "confidence: high",
        "---",
        "",
        "# xAI Topic Trends",
        "",
        "> Cross-source frequency, engagement, and bookmarks analysis. Generated by `scripts/trend_index.py`.",
        "",
        "## Top Active Trends",
        "",
        "| Rank | Trend / Keyword | Score | X Mentions | News Mentions | Bookmarks | Related Pages |",
        "|---:|---|---:|---:|---:|---:|---|",
    ]
    
    for idx, t in enumerate(trends[:15], 1):
        kw = t["keyword"]
        stats = t["stats"]
        
        # Format links for related pages
        related = []
        for p in t["related_pages"][:3]:
            # Determine correct bucket subfolder
            if (MUST_TRY / f"{p}.md").exists():
                related.append(f"[[must_try/{p}|{p}]]")
            elif (IMPLEMENTATION / f"{p}.md").exists():
                related.append(f"[[implementation/{p}|{p}]]")
            else:
                related.append(f"[[knowledge/{p}|{p}]]")
        related_str = ", ".join(related) if related else "-"
        if len(t["related_pages"]) > 3:
            related_str += "..."
            
        lines.append(
            f"| {idx} | **{kw}** | {t['trend_score']} | "
            f"{stats['x_mentions']} | {stats['news_mentions']} | "
            f"{stats['bookmark_mentions']} | {related_str} |"
        )
        
    lines.append("")
    lines.append("## Trend Context & Recent Mentions")
    lines.append("")
    
    for t in trends[:10]:
        kw = t["keyword"]
        lines.append(f"### {kw} (Score: {t['trend_score']})")
        lines.append("")
        if t["context"]:
            for item in t["context"]:
                src = f"[{item['source']}]"
                label = f"**{item['label']}** ({item['date']})"
                text = item["text"].replace("\n", " ").strip()
                lines.append(f"* {src} {label}: {text} [link]({item['url']})")
        else:
            lines.append("*No recent context items.*")
        lines.append("")
        
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="xAI Trend Intelligence Compiler")
    parser.add_argument("--json", action="store_true", help="Print output in JSON format")
    args = parser.parse_args()
    
    if not TOPICS_INDEX.exists():
        print(f"[trend_index] ERROR: {TOPICS_INDEX.relative_to(WIKI)} is missing. Run catchup.py first.", file=sys.stderr)
        return 1
        
    try:
        topics_idx = json.loads(TOPICS_INDEX.read_text())
    except Exception as e:
        print(f"[trend_index] ERROR: Failed to parse topics index: {e}", file=sys.stderr)
        return 1
        
    trends = compute_trends(topics_idx)
    
    # Save raw trends data
    output_data = {
        "schema_version": 1,
        "updated": datetime.now().isoformat(),
        "trends": trends
    }
    
    TRENDS_JSON.write_text(json.dumps(output_data, indent=2) + "\n")
    TRENDS_MD.write_text(render_trends_md(trends))
    
    if args.json:
        print(json.dumps(output_data, indent=2))
    else:
        print(f"trends_indexed={len(trends)}")
        print(f"trends_json={TRENDS_JSON.relative_to(WIKI)}")
        print(f"trends_md={TRENDS_MD.relative_to(WIKI)}")
        
    return 0


if __name__ == "__main__":
    sys.exit(main())
