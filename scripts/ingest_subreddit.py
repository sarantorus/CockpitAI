"""
ingest_subreddit.py — Pull top/hot/rising posts from subscribed subreddits
===========================================================================

Reads `xai/config/subscribed_subreddits.json`, authenticates to the Reddit
API via Application-only OAuth (client_credentials grant), fetches
`top`/`hot`/`rising` listings for each enabled sub, and writes one
`subreddits/post-<id>.md` per new post (deduped against existing files)
plus a `subreddits/subreddit-<name>.md` rollup page.

Authentication requires `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` in
`~/.hermes/.env`. See `docs/planning/media-pipeline-IMPL.md` and
`OWNER_GUIDE.md` for setup steps.

Usage:
    # Ingest all enabled subs (default: 10 top + 5 hot + 5 rising per sub)
    python3 ingest_subreddit.py

    # Dry-run: fetch + parse, but don't write files
    python3 ingest_subreddit.py --dry-run

    # Single sub
    python3 ingest_subreddit.py --sub vibecoding

    # Just authenticate and print the token (debug)
    python3 ingest_subreddit.py --test-auth

Required env (in ~/.hermes/.env):
    REDDIT_CLIENT_ID     - 14-char string from reddit.com/prefs/apps
    REDDIT_CLIENT_SECRET - 27+ char string from same
    REDDIT_USER_AGENT    - "hermes-agent/1.0 by /u/<your_username>" (recommended)
"""
import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SUBREDDITS_DIR = XAI / "subreddits"
CONFIG_PATH = XAI / "config" / "subscribed_subreddits.json"

# Load env
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ─────────────────────────────────────────────────────────────────────
# OAuth (Application-only / client_credentials grant)
# ─────────────────────────────────────────────────────────────────────

def get_reddit_token() -> str:
    """Authenticate via Application-only OAuth, return bearer token.

    Per Reddit API docs (2026), Application-only OAuth uses
    grant_type=client_credentials and HTTP Basic Auth with the
    client_id:client_secret pair. Token is valid for 60 minutes;
    we re-auth once per ingest run.
    """
    client_id = os.environ.get("REDDIT_CLIENT_ID")
    client_secret = os.environ.get("REDDIT_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise SystemExit(
            "ERROR: REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET must be set in ~/.hermes/.env\n"
            "Create a Reddit script app at https://www.reddit.com/prefs/apps\n"
            "(type: 'installed app' or 'script'; redirect: http://localhost:8080)\n"
            "See OWNER_GUIDE.md for the full 30-second setup."
        )

    user_agent = os.environ.get("REDDIT_USER_AGENT", "hermes-agent/1.0 (by anonymous)")
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()

    req = urllib.request.Request(
        "https://www.reddit.com/api/v1/access_token",
        data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(),
        headers={
            "Authorization": f"Basic {credentials}",
            "User-Agent": user_agent,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    token = data.get("access_token")
    if not token:
        raise SystemExit(f"ERROR: no access_token in response: {data}")
    return token


# ─────────────────────────────────────────────────────────────────────
# Fetching
# ─────────────────────────────────────────────────────────────────────

def fetch_listing(token: str, subreddit: str, sort: str, limit: int, user_agent: str) -> list[dict]:
    """Fetch posts from r/<subreddit>/<sort>?limit=N. Returns list of post dicts."""
    # sort in {top, hot, rising, new, controversial}
    # top requires a t= window; we use t=month so the 30-day trend scrape (P6)
    # and the daily file-writer both see the last month, not just the week.
    url = f"https://oauth.reddit.com/r/{subreddit}/{sort}?limit={limit}"
    if sort == "top":
        url += "&t=month"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": user_agent,
        },
    )
    last_error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
            return [child["data"] for child in data.get("data", {}).get("children", [])]
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, Exception) as e:
            last_error = e
            if attempt < 2:
                time.sleep(1 * (2 ** attempt))
    print(f"  [reddit] fetch failed for r/{subreddit}/{sort}: {last_error}", file=sys.stderr)
    return []


# ─────────────────────────────────────────────────────────────────────
# Wiki writing
# ─────────────────────────────────────────────────────────────────────

def post_id_to_slug(post_id: str) -> str:
    """Convert a Reddit alphanumeric post id (e.g. '1abc23d') to a wiki-safe slug."""
    return re.sub(r"[^a-z0-9-]", "-", post_id.lower())


def render_post_page(post: dict, subreddit: str, listing: str) -> str:
    """Render a single post as a wiki page with frontmatter."""
    title = post.get("title", "").replace('"', "'")
    selftext = (post.get("selftext", "") or "").strip()
    url = post.get("url", "")
    permalink = "https://www.reddit.com" + post.get("permalink", "")
    score = post.get("score", 0)
    num_comments = post.get("num_comments", 0)
    author = post.get("author", "[deleted]")
    created_utc = post.get("created_utc", 0)
    created_iso = datetime.fromtimestamp(created_utc).date().isoformat() if created_utc else date.today().isoformat()
    domain = post.get("domain", "")
    is_self = post.get("is_self", False)
    thumbnail = post.get("thumbnail", "")
    preview_url = ""
    previews = (post.get("preview", {}) or {}).get("images", [])
    if previews:
        preview_url = (previews[0].get("source") or {}).get("url", "").replace("&amp;", "&")
    link_flair = (post.get("link_flair_text") or "").replace('"', "'")
    over_18 = post.get("over_18", False)
    post_id = post.get("id", "")
    slug = post_id_to_slug(post_id)

    tags = ["ai", "reddit", f"source:subreddit:{subreddit}"]
    if is_self:
        tags.append("text-post")
    if over_18:
        tags.append("nsfw")

    fm_lines = [
        "---",
        f'title: "{title}"',
        f"created: {created_iso}",
        f"updated: {date.today().isoformat()}",
        "type: reddit_post",
        "bucket: subreddits",
        f"subreddit: {subreddit}",
        f"tags: [{', '.join(tags)}]",
        f"sources: [subreddit:{subreddit}:{post_id}]",
        "confidence: medium",
        f"score: {score}",
        f"comments: {num_comments}",
        f"permalink: {permalink}",
        f"external_url: {url}",
        f"domain: {domain}",
        f"listing: {listing}",
        "---",
        "",
        f"# {title}",
        "",
        f"> r/{subreddit} · {score} pts · {num_comments} comments · by u/{author} · {created_iso}",
        "",
        f"[View on Reddit]({permalink})",
        "",
    ]
    if link_flair:
        fm_lines += [f"**Flair:** {link_flair}", ""]
    if is_self and selftext:
        fm_lines += ["## Post body", "", selftext, ""]
    elif not is_self and url and url != permalink:
        fm_lines += [f"**Link:** {url}", ""]
    if preview_url and not over_18:
        fm_lines += [f"**Preview image:** {preview_url}", ""]
    return "\n".join(fm_lines).rstrip() + "\n"


def render_rollup_page(subreddit: str, posts_by_listing: dict[str, list[dict]]) -> str:
    """Render a subreddit rollup page listing today's posts by listing."""
    today = date.today().isoformat()
    fm_lines = [
        "---",
        f"title: r/{subreddit} — Daily Rollup",
        f"created: {today}",
        f"updated: {today}",
        "type: summary",
        "bucket: subreddits",
        f"subreddit: {subreddit}",
        f"tags: [reddit, source:subreddit:{subreddit}, auto-rolled-up]",
        f"sources: [subreddit:{subreddit}]",
        "confidence: medium",
        "---",
        "",
        f"# r/{subreddit} — Daily Rollup ({today})",
        "",
        f"> Top posts from the last 24h. Mix of `top` (this week), `hot`, and `rising`.",
        "",
    ]
    for listing in ("top", "hot", "rising"):
        posts = posts_by_listing.get(listing, [])
        if not posts:
            continue
        fm_lines.append(f"## {listing.title()}")
        fm_lines.append("")
        for p in posts:
            pid = p.get("id", "")
            slug = post_id_to_slug(pid)
            score = p.get("score", 0)
            comments = p.get("num_comments", 0)
            title = p.get("title", "").replace('"', "'")[:80]
            fm_lines.append(f"- [[subreddits/{slug}|{title}]] — {score} pts, {comments} comments")
        fm_lines.append("")
    return "\n".join(fm_lines).rstrip() + "\n"


# ─────────────────────────────────────────────────────────────────────
# Pipeline
# ─────────────────────────────────────────────────────────────────────

def existing_post_slugs() -> set[str]:
    """Slugs of post-<id>.md already on disk; used for dedup."""
    if not SUBREDDITS_DIR.exists():
        return set()
    return {p.stem for p in SUBREDDITS_DIR.glob("post-*.md")}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise SystemExit(f"ERROR: config not found at {CONFIG_PATH}")
    return json.loads(CONFIG_PATH.read_text())


def ingest_one_sub(token: str, sub_cfg: dict, user_agent: str, dry_run: bool = False,
                   limit: int = 0) -> dict:
    """Ingest one subreddit. Returns {subreddit, posts_by_listing, written, skipped}."""
    name = sub_cfg["name"]
    min_score = sub_cfg.get("min_score", 0)
    daily_cap = sub_cfg.get("daily_cap", 20) if not limit else limit

    print(f"  [r/{name}] min_score={min_score}, daily_cap={daily_cap}", file=sys.stderr)

    # 10 from top, 5 from hot, 5 from rising (per D7 in the plan)
    fetched = {
        "top": fetch_listing(token, name, "top", 10, user_agent),
        "hot": fetch_listing(token, name, "hot", 5, user_agent),
        "rising": fetch_listing(token, name, "rising", 5, user_agent),
    }

    # Dedupe across listings (same post may appear in top + hot)
    seen_ids = set()
    deduped = {}
    for listing, posts in fetched.items():
        unique = []
        for p in posts:
            pid = p.get("id")
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            unique.append(p)
        deduped[listing] = unique

    # Filter by min_score, cap to daily_cap
    eligible = []
    for listing, posts in deduped.items():
        for p in posts:
            if p.get("score", 0) < min_score:
                continue
            eligible.append((listing, p))
    eligible = eligible[:daily_cap]

    if not dry_run:
        SUBREDDITS_DIR.mkdir(parents=True, exist_ok=True)

    existing = existing_post_slugs()
    posts_by_listing = {"top": [], "hot": [], "rising": []}
    written, skipped = 0, 0
    for listing, post in eligible:
        pid = post.get("id", "")
        slug = post_id_to_slug(pid)
        posts_by_listing[listing].append(post)
        if slug in existing:
            skipped += 1
            continue
        if dry_run:
            written += 1
            continue
        page_path = SUBREDDITS_DIR / f"post-{slug}.md"
        page_path.write_text(render_post_page(post, name, listing))
        written += 1

    if not dry_run:
        rollup = SUBREDDITS_DIR / f"subreddit-{name}.md"
        rollup.write_text(render_rollup_page(name, posts_by_listing))

    return {
        "subreddit": name,
        "fetched": {k: len(v) for k, v in fetched.items()},
        "eligible": len(eligible),
        "written": written,
        "skipped": skipped,
    }


# ─────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="fetch + parse, don't write")
    ap.add_argument("--sub", help="ingest a single subreddit by name")
    ap.add_argument("--limit", type=int, default=0, help="override daily_cap (debug)")
    ap.add_argument("--test-auth", action="store_true", help="just authenticate and exit")
    args = ap.parse_args()

    if args.test_auth:
        token = get_reddit_token()
        print(f"OK: got token ({len(token)} chars)")
        return 0

    config = load_config()
    subs = config.get("subs", [])
    if args.sub:
        subs = [s for s in subs if s["name"] == args.sub]
        if not subs:
            print(f"ERROR: subreddit '{args.sub}' not in config", file=sys.stderr)
            return 1

    enabled = [s for s in subs if s.get("enabled", True)]
    if not enabled:
        print("No enabled subreddits in config", file=sys.stderr)
        return 0

    print(f"[reddit] authenticating...", file=sys.stderr)
    token = get_reddit_token()
    user_agent = os.environ.get("REDDIT_USER_AGENT", "hermes-agent/1.0 (by anonymous)")
    print(f"[reddit] {len(enabled)} enabled sub(s)", file=sys.stderr)

    results = []
    for sub_cfg in enabled:
        result = ingest_one_sub(token, sub_cfg, user_agent,
                                dry_run=args.dry_run, limit=args.limit)
        results.append(result)
        print(f"  [r/{result['subreddit']}] fetched={result['fetched']} "
              f"eligible={result['eligible']} written={result['written']} "
              f"skipped={result['skipped']}", file=sys.stderr)

    # Manifest of the run
    manifest = {
        "updated": datetime.now().isoformat(),
        "dry_run": args.dry_run,
        "subs_processed": len(results),
        "results": results,
    }
    if not args.dry_run:
        manifest_path = XAI / "subreddits" / "_ingest_manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    if args.json if hasattr(args, 'json') else False:
        print(json.dumps(manifest, indent=2))
    else:
        total_written = sum(r["written"] for r in results)
        total_skipped = sum(r["skipped"] for r in results)
        print(f"\n[reddit] total: {total_written} written, {total_skipped} skipped (already on disk)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
