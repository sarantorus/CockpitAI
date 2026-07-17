"""
reddit_to_trends.py — bridge Reddit posts into the assessment inbox (P6)
========================================================================
`ingest_subreddit.py` writes `subreddits/post-*.md` wiki pages, but NOTHING
reads them — Reddit never reached the assessor (verified: zero refs in
trend_index / daily_process / score / classify / ui). This module closes the
dead end: it pulls the last 30 days from the curated subs (the same app-only
OAuth fetch `ingest_subreddit` uses) and merges each qualifying post into
`knowledge/_trends.json` as a `trends[].context[]` item in the EXACT shape
`assess_source._inbox_items_from_trends` reads — so Reddit flows through the
SAME `_inbox_items_from_trends → assess()` loop as X bookmarks.

Source priority is enforced downstream in `assess_source._rank_inbox_items`
(X → Reddit → other), so Reddit is assessed only after the day's X bookmarks.

Pure stdlib (urllib/json via `ingest_subreddit` helpers). Zero LLM. Idempotent:
re-running dedups by permalink. Regenerates `trends.md` from the merged set so
the regression gate's "top-5 keyword appears in trends.md" invariant holds no
matter where the Reddit trends sort.

CLI:
    python3 reddit_to_trends.py            # fetch + merge
    python3 reddit_to_trends.py --dry-run  # fetch + print, write nothing
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import date, datetime
from html import unescape
from pathlib import Path

XAI = Path(__file__).resolve().parent.parent
KNOWLEDGE = XAI / "knowledge"
TRENDS_JSON = KNOWLEDGE / "_trends.json"
TRENDS_MD = KNOWLEDGE / "trends.md"

if str(XAI / "scripts") not in sys.path:
    sys.path.insert(0, str(XAI / "scripts"))

# Reuse the working app-only OAuth fetch — single source of truth for auth + HTTP.
from ingest_subreddit import get_reddit_token, fetch_listing, load_config  # noqa: E402

_30_DAYS = 30 * 86400
_DEFAULT_FLOOR = 25  # min upvotes for a post to be worth assessing


def _post_to_context(post: dict, sub: str) -> dict:
    """Render a Reddit post as a _trends.json context item.

    Shape MUST match what `_inbox_items_from_trends` reads:
    {date, source, label, text, url}. `source="reddit"` is what
    `_rank_inbox_items` keys on to rank Reddit below X.
    """
    title = unescape((post.get("title") or "").strip())
    selftext = unescape((post.get("selftext") or "").strip())
    text = (title + (" — " + selftext if selftext else ""))[:600]
    permalink = "https://www.reddit.com" + (post.get("permalink") or "")
    created = post.get("created_utc") or 0
    day = datetime.fromtimestamp(created).date().isoformat() if created else date.today().isoformat()
    return {
        "date": day,
        "source": "reddit",
        "label": f"r/{sub}",
        "text": text,
        "url": permalink,
    }


def _reddit_trend_score(max_upvotes: int, floor: int) -> float:
    """Modest log-scaled score from a sub's top post. Kept below typical hot X
    trends; downstream ranking enforces X-first regardless, so this only orders
    Reddit trends among themselves and in trends.md."""
    return round(min(70.0, 20 + 10 * math.log10(max(max_upvotes, floor, 1))), 2)


def _fetch_sub_posts(token: str, sub: str, user_agent: str, min_score: int,
                     cutoff_ts: float) -> tuple[list[dict], int]:
    """Top(month) + hot for one sub, deduped, filtered by score + 30-day window.
    Returns (context_items, max_upvotes)."""
    posts = (fetch_listing(token, sub, "top", 15, user_agent)
             + fetch_listing(token, sub, "hot", 10, user_agent))
    seen: set[str] = set()
    ctx: list[dict] = []
    max_up = 0
    for p in posts:
        pid = p.get("id")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        if int(p.get("score", 0) or 0) < min_score:
            continue
        if float(p.get("created_utc", 0) or 0) < cutoff_ts:
            continue
        ctx.append(_post_to_context(p, sub))
        max_up = max(max_up, int(p.get("score", 0) or 0))
    return ctx, max_up


def merge_into_trends(dry_run: bool = False) -> dict:
    """Fetch the curated subs (last 30 days) and merge into _trends.json.

    Fail-soft: missing creds / 401 / network errors → skip cleanly (returns
    ok=False, merged=0) instead of raising, so the daily pipeline never breaks
    on Reddit being unavailable.
    """
    try:
        cfg = load_config()
    except SystemExit as e:
        print(f"[reddit→trends] no sub config, skipping: {e}", file=sys.stderr)
        return {"ok": False, "merged": 0, "error": "config"}

    subs = [s for s in cfg.get("subs", []) if s.get("enabled", True)]
    floor = int(cfg.get("reddit_trend_floor", _DEFAULT_FLOOR))
    if not subs:
        return {"ok": True, "merged": 0, "note": "no enabled subs"}

    try:
        token = get_reddit_token()
    except SystemExit as e:
        # get_reddit_token raises SystemExit on missing creds — treat as soft skip.
        print(f"[reddit→trends] auth unavailable, skipping: {str(e)[:120]}", file=sys.stderr)
        return {"ok": False, "merged": 0, "error": "auth"}
    except Exception as e:
        print(f"[reddit→trends] auth error, skipping: {e}", file=sys.stderr)
        return {"ok": False, "merged": 0, "error": "auth"}

    user_agent = os.environ.get("REDDIT_USER_AGENT", "hermes-agent/1.0 (by anonymous)")
    cutoff_ts = time.time() - _30_DAYS

    sub_records: list[tuple[str, list[dict], int]] = []
    for s in subs:
        name = s["name"]
        min_score = max(int(s.get("min_score", 0) or 0), floor)
        try:
            ctx, max_up = _fetch_sub_posts(token, name, user_agent, min_score, cutoff_ts)
        except Exception as e:
            print(f"[reddit→trends] r/{name} fetch failed: {e}", file=sys.stderr)
            continue
        if ctx:
            sub_records.append((name, ctx, max_up))

    if not sub_records:
        print("[reddit→trends] no qualifying posts in the last 30 days", file=sys.stderr)
        return {"ok": True, "merged": 0}

    # Load + merge.
    if TRENDS_JSON.exists():
        try:
            data = json.loads(TRENDS_JSON.read_text())
        except Exception as e:
            print(f"[reddit→trends] _trends.json unreadable, aborting merge: {e}", file=sys.stderr)
            return {"ok": False, "merged": 0, "error": "trends_json"}
    else:
        data = {"schema_version": 1, "updated": "", "trends": []}

    trends = data.get("trends", [])
    by_kw = {t.get("keyword"): t for t in trends}
    today = date.today().isoformat()
    merged = 0

    for name, ctx, max_up in sub_records:
        kw = name  # synthetic trend keyword == sub name (merges into an X trend of the same name if one exists)
        tr = by_kw.get(kw)
        if tr is None:
            tr = {
                "keyword": kw,
                "trend_score": 0,
                "stats": {"x_mentions": 0, "news_mentions": 0,
                          "bookmark_mentions": 0, "reddit_mentions": 0},
                "first_seen": today,
                "last_seen": today,
                "recent_days_seen": [today],
                "related_pages": [],
                "context": [],
            }
            trends.append(tr)
            by_kw[kw] = tr
        tr.setdefault("context", [])
        tr.setdefault("stats", {}).setdefault("reddit_mentions", 0)
        existing_urls = {c.get("url") for c in tr["context"]}
        added = 0
        for c in ctx:
            if c["url"] in existing_urls:
                continue
            tr["context"].append(c)
            existing_urls.add(c["url"])
            added += 1
        merged += added
        tr["stats"]["reddit_mentions"] += added
        tr["last_seen"] = today
        tr["trend_score"] = max(float(tr.get("trend_score", 0) or 0),
                                _reddit_trend_score(max_up, floor))

    trends.sort(key=lambda t: float(t.get("trend_score", 0) or 0), reverse=True)
    data["trends"] = trends
    data["updated"] = datetime.now().isoformat()

    if dry_run:
        print(f"[reddit→trends] DRY: would merge {merged} post(s) across "
              f"{len(sub_records)} sub(s): {[r[0] for r in sub_records]}", file=sys.stderr)
        return {"ok": True, "merged": merged, "dry_run": True,
                "subs": [r[0] for r in sub_records]}

    TRENDS_JSON.write_text(json.dumps(data, indent=2) + "\n")
    # Regenerate trends.md from the merged set so the gate's top-5-keyword
    # invariant can't break regardless of where Reddit trends sort.
    try:
        from trend_index import render_trends_md
        TRENDS_MD.write_text(render_trends_md(trends))
    except Exception as e:
        print(f"[reddit→trends] trends.md regen skipped (non-fatal): {e}", file=sys.stderr)

    print(f"[reddit→trends] merged {merged} Reddit post(s) into _trends.json "
          f"from {len(sub_records)} sub(s)", file=sys.stderr)
    return {"ok": True, "merged": merged, "subs": [r[0] for r in sub_records]}


def main() -> int:
    ap = argparse.ArgumentParser(description="Bridge Reddit posts into the assessment inbox (P6)")
    ap.add_argument("--dry-run", action="store_true", help="fetch + print, write nothing")
    args = ap.parse_args()
    result = merge_into_trends(dry_run=args.dry_run)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
