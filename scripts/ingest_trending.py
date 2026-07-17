"""
ingest_trending.py — Fetch trending items from outside X (HN, GitHub, HF, arXiv)
================================================================================

Four flag-gated fetchers that produce items in the X-bookmark schema and append
them to `bookmarks.json` before the existing classify → score → extract chain.
Items look like:

    {
        "id":         "hn:12345",                # source-prefixed, globally unique
        "source":     "hackernews",              # one of: hackernews|github|huggingface|arxiv
        "handle":     "pg",                      # source-native author/owner
        "name":       "Paul Graham",             # display name (best-effort)
        "text":       "Title here https://...",  # title + ' ' + url (LLM has content to score)
        "url":        "https://news.ycombinator.com/item?id=12345",
        "likes":      0,                         # 0 for non-X
        "retweets":   0,
        "replies":    0,
        "media_urls": [],
        "urls":       [],                        # shape parity with X bookmarks
    }

Failure mode is fail-soft: every fetcher catches its own exceptions and returns
`[]` on failure with a single warning line on stderr. The downstream pipeline
(classify → score → extract → auto_loop) is unchanged.

Usage:
    from ingest_trending import (
        fetch_hn_trending, fetch_github_trending,
        fetch_hf_trending, fetch_arxiv_trending,
    )
    hn = fetch_hn_trending(max_results=10)

CLI is also wired for ad-hoc invocation (writes JSON to stdout):
    python3 ingest_trending.py --source hn --count 10
    python3 ingest_trending.py --source all  # all 4 sources
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path


# ─────────────────────────────────────────────────────────────────────
# Env loading (match the convention in other xai scripts)
# ─────────────────────────────────────────────────────────────────────
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for _line in ENV_PATH.read_text().splitlines():
        if "=" in _line and not _line.strip().startswith("#"):
            k, v = _line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# Per-call network timeout. With 4 fetchers, worst case is 60s.
FETCH_TIMEOUT = 15
HTTP_USER_AGENT = "xai-agent/1.0 (+trending-sources)"


# ─────────────────────────────────────────────────────────────────────
# Normalizer
# ─────────────────────────────────────────────────────────────────────

def _normalize(item: dict, source: str, native_id: str, handle: str, name: str,
               title: str, url: str) -> dict:
    """Map a source-native item to the X-bookmark schema used by classify/score/extract.

    The 4 fetchers only need to fill `id`, `source`, `handle`, `text`, `url`;
    the rest defaults to zero/empty. `text` is `<title> <url>` so the LLM
    scorer has something to read and so the heuristic classifier can pattern-
    match on domains in the URL.
    """
    return {
        "id":         f"{source}:{native_id}" if not native_id.startswith(f"{source}:") else native_id,
        "source":     source,
        "handle":     (handle or "unknown").strip(),
        "name":       (name or handle or "unknown").strip(),
        "text":       f"{(title or '').strip()} {url}".strip(),
        "url":        url,
        "likes":      0,
        "retweets":   0,
        "replies":    0,
        "media_urls": [],
        "urls":       [{"expanded_url": url, "url": url}],
    }


def dedupe_by_url(items: list[dict], existing: list[dict]) -> list[dict]:
    """Drop items whose URL is already in `existing` or earlier in `items`."""
    seen = {i.get("url") for i in existing}
    fresh: list[dict] = []
    for i in items:
        u = i.get("url")
        if not u or u in seen:
            continue
        seen.add(u)
        fresh.append(i)
    return fresh


# ─────────────────────────────────────────────────────────────────────
# Helper: HTTP GET → bytes, fail-soft
# ─────────────────────────────────────────────────────────────────────

def _http_get(url: str, headers: dict | None = None, source_label: str = "") -> bytes | None:
    """GET `url` with FETCH_TIMEOUT. Returns body bytes or None on any failure."""
    h = {"User-Agent": HTTP_USER_AGENT, "Accept": "*/*"}
    if headers:
        h.update(headers)
    # Add GITHUB_TOKEN if present and the URL is a GH API call
    if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    try:
        req = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as r:
            return r.read()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as e:
        print(f"[trending] {source_label} fetch failed: {e}", file=sys.stderr)
        return None


# ─────────────────────────────────────────────────────────────────────
# 1. Hacker News — Algolia front_page
# ─────────────────────────────────────────────────────────────────────

def fetch_hn_trending(max_results: int = 10) -> list[dict]:
    """HN front page (current) via Algolia. No auth. ~current curated stories."""
    url = (
        f"https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage={max_results}"
    )
    body = _http_get(url, source_label="hn")
    if body is None:
        return []
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        print(f"[trending] hn JSON decode failed: {e}", file=sys.stderr)
        return []

    items: list[dict] = []
    for h in data.get("hits", [])[:max_results]:
        object_id = h.get("objectID", "")
        if not object_id:
            continue
        title = (h.get("title") or "").strip()
        story_url = h.get("url") or f"https://news.ycombinator.com/item?id={object_id}"
        author = (h.get("author") or "unknown").strip()
        items.append(_normalize(
            item=h, source="hackernews",
            native_id=object_id, handle=author, name=author,
            title=title, url=story_url,
        ))
    return items


# ─────────────────────────────────────────────────────────────────────
# 2. GitHub — repos created in the last 7 days, sorted by stars, AI-flavored
# ─────────────────────────────────────────────────────────────────────

# Topic query chosen to bias toward AI tooling (LLM, agents, Claude, OpenAI, MCP servers)
# while still surfacing the occasional general hit. Created in the last 7 days,
# sorted by stars. With GITHUB_TOKEN, rate limit is 5000/hr (vs 60/hr unauth).
_GITHUB_QUERY = "llm OR agent OR claude OR openai OR mcp-server created:>{since} topic:ai"


def fetch_github_trending(max_results: int = 10) -> list[dict]:
    """Top-starred AI-flavored repos created in the last 7 days."""
    since = (date.today() - timedelta(days=7)).isoformat()
    q = _GITHUB_QUERY.format(since=since)
    url = (
        f"https://api.github.com/search/repositories"
        f"?q={urllib.parse.quote(q)}&sort=stars&order=desc&per_page={max_results}"
    )
    body = _http_get(url, headers={"Accept": "application/vnd.github+json"}, source_label="github")
    if body is None:
        return []
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        print(f"[trending] github JSON decode failed: {e}", file=sys.stderr)
        return []

    items: list[dict] = []
    for repo in data.get("items", [])[:max_results]:
        full_name = repo.get("full_name", "")
        if not full_name:
            continue
        repo_url = repo.get("html_url") or f"https://github.com/{full_name}"
        owner = (repo.get("owner") or {}).get("login", "unknown")
        # Use the repo description as title; fall back to full_name
        desc = (repo.get("description") or "").strip()
        title = desc if desc else full_name
        items.append(_normalize(
            item=repo, source="github",
            native_id=full_name, handle=owner, name=owner,
            title=title, url=repo_url,
        ))
    return items


# ─────────────────────────────────────────────────────────────────────
# 3. HuggingFace — models sorted by downloads
# ─────────────────────────────────────────────────────────────────────

def fetch_hf_trending(max_results: int = 10) -> list[dict]:
    """Top-downloaded HF models (no date filter — see plan §10 risk)."""
    url = f"https://huggingface.co/api/models?sort=downloads&limit={max_results}"
    body = _http_get(url, source_label="huggingface")
    if body is None:
        return []
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        print(f"[trending] huggingface JSON decode failed: {e}", file=sys.stderr)
        return []

    # HF returns a JSON list, not a dict (special case called out in the plan)
    if not isinstance(data, list):
        print(f"[trending] huggingface returned non-list payload: {type(data).__name__}",
              file=sys.stderr)
        return []

    items: list[dict] = []
    for m in data[:max_results]:
        model_id = m.get("modelId") or m.get("id", "")
        if not model_id:
            continue
        model_url = f"https://huggingface.co/{model_id}"
        author = (m.get("author") or "unknown").strip()
        # Use the pipeline_tag or first tag as a title hint
        title = m.get("pipeline_tag") or model_id.split("/")[-1] or model_id
        items.append(_normalize(
            item=m, source="huggingface",
            native_id=model_id, handle=author, name=author,
            title=title, url=model_url,
        ))
    return items


# ─────────────────────────────────────────────────────────────────────
# 4. arXiv — recent papers in cs.AI / cs.CL / cs.LG (Atom XML)
# ─────────────────────────────────────────────────────────────────────

# 1 req / 3 sec published limit; we make 1 request per cron run. Safe.
_ARXIV_CAT_QUERY = "cat:cs.AI OR cat:cs.CL OR cat:cs.LG"


def fetch_arxiv_trending(max_results: int = 10) -> list[dict]:
    """Most recent arXiv papers in cs.AI, cs.CL, cs.LG. Sort by submittedDate desc."""
    url = (
        f"http://export.arxiv.org/api/query?search_query="
        f"{urllib.parse.quote(_ARXIV_CAT_QUERY)}"
        f"&sortBy=submittedDate&sortOrder=descending&max_results={max_results}"
    )
    body = _http_get(url, source_label="arxiv")
    if body is None:
        return []
    try:
        # arXiv returns Atom XML (UTF-8)
        root = ET.fromstring(body)
    except ET.ParseError as e:
        print(f"[trending] arxiv XML parse failed: {e}", file=sys.stderr)
        return []

    ns = {"a": "http://www.w3.org/2005/Atom"}
    items: list[dict] = []
    for entry in root.findall("a:entry", ns):
        # id like "http://arxiv.org/abs/2501.12345v1" → strip version
        abs_url = (entry.findtext("a:id", default="", namespaces=ns) or "").strip()
        if not abs_url:
            continue
        # arXiv id is the last path segment, with optional version suffix
        m = re.search(r"arxiv\.org/abs/([^v?]+?)(?:v\d+)?$", abs_url)
        arxiv_id = m.group(1) if m else abs_url.rsplit("/", 1)[-1]

        title = " ".join(
            (entry.findtext("a:title", default="", namespaces=ns) or "").split()
        )
        # First author for the handle
        author_node = entry.find("a:author/a:name", ns)
        author = (author_node.text or "unknown").strip() if author_node is not None else "unknown"

        items.append(_normalize(
            item={"id": arxiv_id}, source="arxiv",
            native_id=arxiv_id, handle=author, name=author,
            title=title, url=abs_url,
        ))
        if len(items) >= max_results:
            break
    return items


# ─────────────────────────────────────────────────────────────────────
# CLI for ad-hoc invocation
# ─────────────────────────────────────────────────────────────────────

def _cli():
    ap = argparse.ArgumentParser(description="Fetch trending items from outside X.")
    ap.add_argument("--source", required=True,
                    choices=["hn", "github", "huggingface", "arxiv", "all"],
                    help="which fetcher to run")
    ap.add_argument("--count", type=int, default=10,
                    help="max items per fetcher (default 10)")
    args = ap.parse_args()

    sources = (["hn", "github", "huggingface", "arxiv"]
               if args.source == "all" else [args.source])
    out: list[dict] = []
    for s in sources:
        if s == "hn":
            items = fetch_hn_trending(args.count)
        elif s == "github":
            items = fetch_github_trending(args.count)
        elif s == "huggingface":
            items = fetch_hf_trending(args.count)
        elif s == "arxiv":
            items = fetch_arxiv_trending(args.count)
        else:
            continue
        print(f"[trending] {s}: {len(items)} items", file=sys.stderr)
        out.extend(items)

    json.dump(out, sys.stdout, indent=2, default=str)
    print()  # trailing newline


if __name__ == "__main__":
    _cli()
