"""
score_bookmarks.py — Weighted editorial-value scoring for X bookmarks
======================================================================

Score = engagement*0.3 + tweet_relevance*0.3 + gh_stars*0.2 + mac_fit*0.2
- engagement: 0-100, log-scaled from (likes + 2*retweets + 3*quotes + 5*bookmarks)
- tweet_relevance: 0-100, MiniMax M3 scores how actionable/novel the tweet is
- gh_stars: 0-100, log-scaled from GitHub stars if URL is a repo
- mac_fit: 0-100, MiniMax M3 scores if it's runnable on M3 MacBook Pro 32GB
- trending_boost: 0 or +30, flat bonus for items from non-X sources
                  (HN, GitHub, HF, arXiv) so they surface alongside mid-tier
                  X bookmarks without rewriting the engagement model.

Top 1 = "Editor's Pick" (hero), top 2-3 = "Also Worth Reading" (smaller hero cards),
remaining = right rail compact rows.
"""
import argparse
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

# Load env
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# Sources that get a flat +30 composite boost so they surface in the digest
# alongside mid-tier X bookmarks. Engagement is not cross-source comparable
# (HN "points" != X "likes"), so we surface them with a fixed bonus rather than
# a re-weighted engagement term.
TRENDING_SOURCES = {"hackernews", "github", "huggingface", "arxiv"}
TRENDING_BOOST = 30


# ─────────────────────────────────────────────────────────────────────
# Component 1: Engagement (0-100)
# ─────────────────────────────────────────────────────────────────────

def _engagement_score(tweet: dict) -> float:
    likes = tweet.get("favorite_count", 0) or 0
    rts = tweet.get("retweet_count", 0) or 0
    quotes = tweet.get("quote_count", 0) or 0
    bookmarks = tweet.get("bookmark_count", 0) or 0
    replies = tweet.get("reply_count", 0) or 0
    views = tweet.get("views_count", 0) or 0

    raw = likes + 2 * rts + 3 * quotes + 5 * bookmarks + 1.5 * replies
    # log scale: 10 → ~10, 100 → ~30, 1000 → ~50, 10000 → ~70, 100000+ → ~90
    if raw <= 0:
        return 0.0
    score = min(100, 20 * math.log10(max(raw, 1)) + 5)
    return round(score, 1)


# ─────────────────────────────────────────────────────────────────────
# Component 2: GitHub stars (0-100) — if any URL is a repo
# ─────────────────────────────────────────────────────────────────────

def _gh_stars_score(tweet: dict) -> tuple[float, str | None]:
    repo_url = None
    for u in tweet.get("urls", []):
        url = u.get("expanded_url", "")
        m = re.match(r"https?://github\.com/([\w-]+)/([\w.-]+)", url)
        if m:
            repo_url = f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}"
            break

    if not repo_url:
        return 0.0, None

    try:
        req = urllib.request.Request(
            repo_url,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "xai-agent"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            stars = data.get("stargazers_count", 0)
            # 100 → ~30, 1k → ~45, 10k → ~60, 50k+ → ~80, 200k+ → ~95
            if stars <= 0:
                return 0.0, data.get("html_url")
            score = min(100, 15 * math.log10(max(stars, 1)) + 15)
            return round(score, 1), data.get("html_url")
    except Exception as e:
        print(f"[gh_stars] {repo_url} failed: {e}", file=sys.stderr)
        return 0.0, None


# ─────────────────────────────────────────────────────────────────────
# Component 3: tweet_relevance + mac_fit via MiniMax M3 (batched)
# ─────────────────────────────────────────────────────────────────────

RELEVANCE_SYSTEM = """You score X bookmarks on two dimensions. Output ONLY a JSON object (no prose, no markdown fences) with a single key "results" whose value is a list, in the same order as the input.

For each tweet, output:
{"id": "<tweet_id>", "relevance": 0-100, "mac_fit": 0-100}

- relevance: how actionable, novel, and high-signal is the content for a senior software engineer interested in AI agents, LLM tooling, and self-improving systems?
- mac_fit: can this be realistically tested/built on an M3 MacBook Pro with 32GB RAM? (100 = runs locally, 50 = needs cloud, 0 = needs cluster)

Be honest. Generic motivational tweets = low relevance. Tweets that share a concrete tool/repo = high relevance.

Return {"results": [...]} with one entry per input tweet, in input order."""


_SCORE_CHUNK = 25  # tweets per LLM call


def _llm_score_minimax(tweets: list[dict]) -> dict[str, dict]:
    """Score via the OpenRouter `fast` tier, chunked at _SCORE_CHUNK items/call."""
    from _extract_common import context_block
    from llm_router import call_llm

    user_ctx = context_block()
    system_with_ctx = RELEVANCE_SYSTEM + ("\n\n" + user_ctx if user_ctx else "")

    all_items = [
        {"id": t.get("id"), "text": (t.get("text", "") or "")[:400]}
        for t in tweets
    ]

    results: dict = {}
    n_chunks = (len(all_items) + _SCORE_CHUNK - 1) // _SCORE_CHUNK

    for start in range(0, len(all_items), _SCORE_CHUNK):
        chunk = all_items[start:start + _SCORE_CHUNK]
        chunk_ids = [c["id"] for c in chunk]
        content = call_llm(
            "fast",
            system_with_ctx,
            "Score each:\n" + json.dumps(chunk, indent=2),
            max_tokens=1000,
            temperature=0.1,
            timeout=180,
            fallback_tier="balanced",
            response_format={"type": "json_object"},
        )
        if content is None:
            print(f"[minimax score] chunk {start//_SCORE_CHUNK+1}/{n_chunks} failed; 50/50 fallback",
                  file=sys.stderr)
            for cid in chunk_ids:
                results[cid] = {"relevance": 50, "mac_fit": 50}
            continue

        content = _strip_thinking_and_fences(content)
        chunk_results: dict = {}
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                if all(isinstance(v, dict) and ("relevance" in v or "mac_fit" in v) for v in parsed.values()):
                    chunk_results = {str(k): {"relevance": v.get("relevance", 50), "mac_fit": v.get("mac_fit", 50)} for k, v in parsed.items()}
                else:
                    for v in parsed.values():
                        if isinstance(v, list):
                            parsed = v
                            break
            if not chunk_results and isinstance(parsed, list):
                if parsed and not any("id" in r for r in parsed if isinstance(r, dict)):
                    for i, r in enumerate(parsed):
                        if i < len(chunk) and isinstance(r, dict):
                            r["id"] = str(chunk[i].get("id", ""))
                chunk_results = {r["id"]: {"relevance": r.get("relevance", 50), "mac_fit": r.get("mac_fit", 50)}
                                 for r in parsed if isinstance(r, dict) and "id" in r}
        except (json.JSONDecodeError, Exception):
            pass

        # fill any missing ids with fallback
        for cid in chunk_ids:
            results[cid] = chunk_results.get(cid, {"relevance": 50, "mac_fit": 50})

        print(f"[minimax score] chunk {start//_SCORE_CHUNK+1}/{n_chunks} done ({len(chunk)} items)",
              file=sys.stderr)

    if not results:
        print(f"[minimax score] all chunks failed; using 50/50 fallback", file=sys.stderr)
        return {t.get("id"): {"relevance": 50, "mac_fit": 50} for t in tweets}
    return results



def _strip_thinking_and_fences(content: str) -> str:
    """Strip M3 <think>...</think> blocks, ```json fences, and trailing prose.

    Haiku/claude sometimes appends "**Reasoning:**..." after the closing fence.
    After stripping fences we extract the first complete JSON object/array so
    trailing text doesn't break json.loads.
    """
    # Strip <think>...</think> blocks
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
    content = content.strip()
    # Strip ```json ... ``` fences
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.MULTILINE)
        content = re.sub(r"\s*```.*$", "", content, flags=re.MULTILINE)
    content = content.strip()
    # Extract first complete JSON object or array (handles trailing prose)
    for start_char, end_char in [('{', '}'), ('[', ']')]:
        idx = content.find(start_char)
        if idx >= 0:
            depth = 0
            in_str = False
            esc = False
            for i, ch in enumerate(content[idx:], idx):
                if esc:
                    esc = False
                    continue
                if ch == '\\' and in_str:
                    esc = True
                    continue
                if ch == '"':
                    in_str = not in_str
                    continue
                if in_str:
                    continue
                if ch == start_char:
                    depth += 1
                elif ch == end_char:
                    depth -= 1
                    if depth == 0:
                        return content[idx:i + 1]
    return content


# ─────────────────────────────────────────────────────────────────────
# Aggregate
# ─────────────────────────────────────────────────────────────────────

def score_tweets(tweets: list[dict]) -> list[dict]:
    """Add `.score` dict to each tweet. Returns sorted by score desc."""
    print(f"[score] scoring {len(tweets)} tweets", file=sys.stderr)

    # Engagement (local)
    for t in tweets:
        t["_engagement"] = _engagement_score(t)

    # GH stars (local + network)
    for t in tweets:
        gh, repo_url = _gh_stars_score(t)
        t["_gh_stars"] = gh
        if repo_url:
            t["_repo_url"] = repo_url

    # LLM scoring (batched)
    llm_scores = _llm_score_minimax(tweets)
    for t in tweets:
        ls = llm_scores.get(t.get("id"), {"relevance": 50, "mac_fit": 50})
        t["_relevance"] = ls["relevance"]
        t["_mac_fit"] = ls["mac_fit"]

    # Composite
    for t in tweets:
        composite = (
            t["_engagement"] * 0.3
            + t["_relevance"] * 0.3
            + t["_gh_stars"] * 0.2
            + t["_mac_fit"] * 0.2
        )
        # Trending-source boost: flat +30 for items from HN/GH/HF/arXiv so
        # they surface alongside mid-tier X bookmarks. X items have no
        # "source" key, so the get() returns None and the boost is 0.
        boost = TRENDING_BOOST if t.get("source") in TRENDING_SOURCES else 0
        t["score"] = {
            "total": round(min(100, composite + boost), 1),
            "engagement": t["_engagement"],
            "relevance": t["_relevance"],
            "gh_stars": t["_gh_stars"],
            "mac_fit": t["_mac_fit"],
            "trending_boost": boost,
        }

    # Sort desc
    tweets.sort(key=lambda t: t["score"]["total"], reverse=True)

    # Optional local cross-encoder rerank over the promotion zone (adopted
    # 2026-07-09, fit 78). Guarded no-op if the model/dep is unavailable or
    # XAI_CE_RERANK=0 — see scripts/rerank_cross_encoder.py.
    try:
        from rerank_cross_encoder import rerank
        tweets = rerank(tweets)
    except ImportError:
        pass

    # Assign ranks
    for i, t in enumerate(tweets):
        if i == 0:
            t["score"]["tier"] = "editor_pick"
        elif i < 3:
            t["score"]["tier"] = "also_worth_reading"
        else:
            t["score"]["tier"] = "compact"

    return tweets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="classified.json")
    ap.add_argument("--out", required=True, help="scored.json")
    args = ap.parse_args()

    with open(args.inp) as f:
        tweets = json.load(f)

    scored = score_tweets(tweets)

    with open(args.out, "w") as f:
        json.dump(scored, f, indent=2)

    top = scored[:3]
    print(f"[score] Done. Top 3:", file=sys.stderr)
    for t in top:
        print(f"  {t['score']['tier']:20s} {t['score']['total']:5.1f}  @{t.get('user', {}).get('screen_name', '?')}: {t.get('text', '')[:60]}", file=sys.stderr)
    print(args.out)


if __name__ == "__main__":
    main()
