"""
_extract_common.py — Shared utilities for extract_knowledge/implementation/must_try
==================================================================================

Goals:
1. Pass the full tweet object (handle, name, real URL, media) to the LLM
2. Hard-constrain the LLM to never invent URLs, authors, libraries, or code
3. Optionally fetch linked t.co URLs (or GitHub repos, blog posts) to enrich
4. Provide a single shared DeepSeek call wrapper

Anti-hallucination principles:
- The LLM sees the EXACT tweet text, the EXACT handle, the EXACT real URL
- The LLM is told: if you don't have proof something is true, write "unknown" or skip
- The LLM is told: every claim should be traceable to either the tweet text
  or to a fetched linked page (which the LLM is also given)
"""
import base64
import json
import os
import re
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any

ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# User state (morning questionnaire). Lazy-imported to avoid forcing the
# morning_state module to be present on every script invocation; returns ""
# if the file is missing, stale, or empty.
def user_state_block() -> str:
    """Return the USER CONTEXT block from ~/.xai_user_state.json, or "" if missing/stale.

    Used by classify/score/extract prompts to bias the LLM toward what the
    user said they care about this morning. Cost: ~50-100 extra prompt tokens
    per call, ~zero risk (the block is empty when there's no state).
    """
    try:
        from morning_state import is_fresh, load_state, to_prompt_block
        state = load_state()
        if is_fresh(state):
            return to_prompt_block(state)
    except (ImportError, Exception):
        pass
    return ""


def recent_feedback_block(limit: int = 12) -> str:
    """Last N owner outcomes across all assessed sources, as a prompt block.

    Phase 5 learning signal: injected into assess_source + prepare_task prompts so
    future verdicts weight ADOPTED projects/interventions up and SKIPPED/NOT_USEFUL
    down. Reads knowledge/_assessments.json `feedback` lists. No-op on any error.
    """
    try:
        xai_root = Path(__file__).resolve().parent.parent
        path = xai_root / "knowledge" / "_assessments.json"
        if not path.exists():
            return ""
        data = json.loads(path.read_text())
        entries = []
        for slug, rec in data.items():
            for fb in rec.get("feedback", []) or []:
                entries.append({
                    "slug": slug,
                    "outcome": fb.get("outcome", ""),
                    "project": fb.get("project", ""),
                    "note": fb.get("note", ""),
                    "at": fb.get("at", ""),
                })
        if not entries:
            return ""
        entries.sort(key=lambda e: e.get("at", ""), reverse=True)
        lines = []
        for e in entries[:limit]:
            note = f" ({e['note']})" if e.get("note") else ""
            lines.append(f"- {e['outcome'].upper()} · {e['slug']} → {e['project'] or '-'}{note}")
        return "\n".join(lines)
    except Exception:
        return ""


# Project status (knowledge/_PROJECT_STATUS.md). Compact summary injected into
# every LLM prompt so the model knows the current state of the system without
# reading 5 separate files. Returns "" if the file is missing or unreadable.
# Cost: ~200-300 tokens per call. Safe to add: the helper is a no-op on
# ImportError or any read error.
def project_status_block(max_chars: int = 800) -> str:
    """Return a compact PROJECT STATUS block from knowledge/_PROJECT_STATUS.md.

    Extracts the TL;DR + the most recent "Current State (versioned)" entry.
    Skipped silently if the doc is missing (returns "").
    """
    import re
    try:
        # Resolve relative to the xai/ vault root (3 levels up from scripts/)
        xai_root = Path(__file__).resolve().parent.parent
        status_path = xai_root / "knowledge" / "_PROJECT_STATUS.md"
        if not status_path.exists():
            return ""
        text = status_path.read_text()
        # Strip frontmatter
        if text.startswith("---"):
            end = text.find("\n---", 3)
            if end != -1:
                text = text[end + 4:].lstrip()
        # Extract TL;DR section
        tldr_match = re.search(
            r"## TL;DR for the next agent\s*\n(.*?)(?=\n## |\Z)", text, re.DOTALL
        )
        tldr = tldr_match.group(1).strip() if tldr_match else ""
        # Extract most recent Current State entry
        state_match = re.search(
            r"### (v[^\n]+)\s*\n(.*?)(?=\n### |\n## |\Z)", text, re.DOTALL
        )
        if state_match:
            state_head = state_match.group(1)
            state_body = state_match.group(2).strip()
            # Truncate the body to keep the block small
            state_body = state_body[:max_chars]
        else:
            state_head = ""
            state_body = ""
        out_parts = []
        if tldr:
            # Trim TL;DR to a compact 3-bullet form (the "what/working/pending/broken" lines)
            tldr_lines = [l for l in tldr.splitlines() if l.strip().startswith("- **")]
            tldr_compact = "\n".join(tldr_lines[:4])
            out_parts.append("PROJECT STATUS (live system state):\n" + tldr_compact)
        if state_head:
            out_parts.append(f"\nLATEST STATE — {state_head}:\n" + state_body)
        return "\n".join(out_parts).strip()
    except Exception:
        return ""


# Combined context block for any LLM call. Injects:
#  1. PROJECT STATUS (live system state) — ~300 tokens
#  2. USER CONTEXT (morning questionnaire) — ~50-100 tokens, no-op if missing
# Returns the combined block, or "" if both are empty.
def context_block() -> str:
    """Combined PROJECT STATUS + USER CONTEXT block for LLM prompts.

    Strips leading/trailing blank lines. Returns "" if both sources are empty
    (e.g. status doc missing AND no morning state).
    """
    parts = [project_status_block(), user_state_block()]
    block = "\n\n".join(p for p in parts if p).strip()
    return block


# The prefix that every extract script's system prompt MUST start with.
# Hard rules about what the LLM can and cannot do.
NO_HALLUCINATION_PREFIX = """You are a precise research synthesizer. Your output is consumed by a system that fact-checks every URL and every claim.

ABSOLUTE RULES — VIOLATING ANY OF THESE BREAKS THE PIPELINE:

1. NEVER invent URLs. Only emit URLs that appear in the input tweet text, the input "Resolved URLs" list, or the input "Fetched Page Content" section. If a URL you need is not present, write "_(unknown)_" — do not guess.

2. NEVER invent libraries, package names, or `pip install` commands. The tweet may have a real library name; if you cannot verify it from the inputs, do not fabricate one.

3. NEVER invent author names or @handles. Use the EXACT handle and name from the input. Do not write "@anthropic" if the input says "@ClaudeDevs".

4. NEVER claim a tweet says something it does not say. If the tweet is 8 words, you have 8 words of evidence — not a paragraph.

5. ALWAYS quote the actual tweet text verbatim in your reasoning, even if it's short. Mark your own additions clearly.

6. If a tweet is too thin to extract anything substantive, return a JSON object with title="(insufficient content)" and short fields. Do not pad.

7. Code examples must come from the input only. If the input does not show code, return code="" (empty string) — do not invent snippets.

8. Use grounded reasoning: every claim in `summary`, `key_ideas`, etc. must be traceable to either the tweet text, the resolved URLs, or the fetched page content.

Now produce the JSON for the following bookmark.
"""


def build_tweet_input(tweet: dict) -> dict:
    """Build the full input dict the LLM should see, with all relevant fields
    in a clean schema. Guarantees handle, name, real URL, text, media are all present.
    """
    handle = tweet.get("handle") or tweet.get("user", {}).get("screen_name") or "unknown"
    name = tweet.get("name") or tweet.get("user", {}).get("name") or handle
    text = (tweet.get("text") or "").strip()
    tweet_id = tweet.get("id") or tweet.get("id_str") or "unknown"
    tweet_url = tweet.get("url") or f"https://x.com/{handle}/status/{tweet_id}"
    media = tweet.get("media_urls") or []
    # Pull URLs from the legacy `urls` field too if present
    legacy_urls = []
    for u in (tweet.get("urls") or []):
        if isinstance(u, dict):
            eu = u.get("expanded_url") or u.get("url")
            if eu:
                legacy_urls.append(eu)
        elif isinstance(u, str):
            legacy_urls.append(u)
    # Also extract t.co URLs directly from the tweet text (X API doesn't always
    # populate the `urls` field on bookmarks)
    text_url_re = re.compile(r"https?://t\.co/\w+")
    text_urls = text_url_re.findall(tweet.get("text", "") or "")
    for u in text_urls:
        if u not in legacy_urls:
            legacy_urls.append(u)
    return {
        "handle": handle,
        "name": name,
        "tweet_id": str(tweet_id),
        "tweet_url": tweet_url,
        "text": text,
        "media_count": len(media),
        "media_urls": media,
        "legacy_urls": legacy_urls,
        "engagement": {
            "likes": tweet.get("likes", 0),
            "retweets": tweet.get("retweets", 0),
            "replies": tweet.get("replies", 0),
        },
    }


def resolve_tco_url(url: str, timeout: int = 10) -> str | None:
    """Follow a t.co redirect (without downloading the full body) to get the real URL.
    Returns the final URL, or None on failure.
    """
    if not url or "t.co" not in url:
        return url
    try:
        req = urllib.request.Request(url, method="HEAD")
        req.add_header("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)")
        # Don't auto-follow — we want the final URL after the redirect chain
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None  # don't follow, just record
        opener = urllib.request.build_opener(NoRedirect)
        try:
            opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            # 3xx with Location header = redirect — use that
            if 300 <= e.code < 400:
                loc = e.headers.get("Location")
                if loc:
                    return loc
        # Fall back: follow normally
        req2 = urllib.request.Request(url)
        req2.add_header("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)")
        with urllib.request.urlopen(req2, timeout=timeout) as resp:
            return resp.geturl()
    except Exception as e:
        return None


def fetch_page_text(url: str, timeout: int = 15, max_chars: int = 5000) -> str | None:
    """Fetch a URL and return its text content (HTML stripped to readable text).
    Used for GitHub repos, blog posts, articles linked from tweets.
    """
    try:
        req = urllib.request.Request(url)
        req.add_header("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ct = resp.headers.get("Content-Type", "")
            raw = resp.read()
            if "html" not in ct and "xml" not in ct and "text" not in ct:
                return None
            text = raw.decode("utf-8", errors="ignore")
            # Strip HTML
            text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            return text[:max_chars]
    except Exception:
        return None


def enrich_with_resolved_urls(tweet_input: dict) -> dict:
    """Resolve t.co URLs in legacy_urls. Add 'resolved_urls' field with the final URLs.
    Also detect if any URL points to a GitHub repo or blog, and try to fetch its content.
    """
    resolved = []
    fetched = []
    for url in tweet_input.get("legacy_urls", []) or []:
        if "t.co" in url:
            real = resolve_tco_url(url)
            if real and real != url:
                resolved.append({"original": url, "resolved": real})
            else:
                resolved.append({"original": url, "resolved": url})
        else:
            resolved.append({"original": url, "resolved": url})
    tweet_input["resolved_urls"] = resolved

    # For each resolved URL, if it's a GitHub repo / blog post / article, try to fetch it
    for entry in resolved[:3]:  # cap to 3 fetches to keep it fast
        u = entry["resolved"]
        # Skip obvious non-content (image/video, social)
        if any(x in u for x in ("pbs.twimg.com", "video.twimg.com", "youtube.com", "youtu.be")):
            continue
        if any(x in u for x in ("github.com", "medium.com", "substack.com", ".dev", "blog", "post")):
            content = fetch_page_text(u, max_chars=4000)
            if content:
                fetched.append({"url": u, "content_preview": content})
    tweet_input["fetched_pages"] = fetched
    return tweet_input


def format_tweet_for_prompt(t: dict) -> str:
    """Format the enriched tweet input as a clean user message for the LLM."""
    lines = []
    lines.append(f"AUTHOR: @{t['handle']} ({t['name']})")
    lines.append(f"TWEET ID: {t['tweet_id']}")
    lines.append(f"TWEET URL: {t['tweet_url']}")
    lines.append(f"ENGAGEMENT: {t['engagement']['likes']} likes / {t['engagement']['retweets']} retweets / {t['engagement']['replies']} replies")
    lines.append(f"MEDIA: {t['media_count']} attached image(s)/video(s)")
    if t.get("media_urls"):
        for m in t["media_urls"][:4]:
            lines.append(f"  - {m}")
    lines.append("")
    lines.append("TWEET TEXT (verbatim):")
    lines.append("---")
    lines.append(t["text"])
    lines.append("---")
    lines.append("")
    if t.get("resolved_urls"):
        lines.append("RESOLVED URLs (from t.co shorteners in the tweet):")
        for r in t["resolved_urls"]:
            lines.append(f"  - {r['original']}  →  {r['resolved']}")
        lines.append("")
    if t.get("fetched_pages"):
        lines.append("FETCHED PAGE CONTENT (from links in the tweet):")
        for fp in t["fetched_pages"]:
            lines.append(f"\n--- URL: {fp['url']} ---")
            lines.append(fp["content_preview"])
            lines.append("--- end ---")
        lines.append("")
    return "\n".join(lines)


def call_deepseek(
    system_prompt: str,
    user_prompt: str,
    model: str = "deepseek-chat",   # deprecated; tier controls model selection
    temperature: float = 0.2,
    max_tokens: int = 2500,
    timeout: int = 90,
) -> str | None:
    """Backward-compat shim. Routes through the new `llm_router` on the
    `balanced` tier (DeepSeek V3.1 by default). All 6 callers in
    extract_*.py / draft_*.py / scaffold_review.py still work without change.

    The `model` and `timeout` args are kept for source compatibility but
    ignored — the router picks the model from the env-overridable tier
    defaults and uses its own timeout. New code should call `llm_router.call_llm`
    directly to control the tier.

    Returns the raw content string (caller parses JSON).
    """
    # Lazy import so scripts that only use heuristic utilities don't drag in
    # the OpenRouter dependency.
    from llm_router import call_llm
    return call_llm(
        "balanced",
        system_prompt,
        user_prompt,
        max_tokens=max_tokens,
        temperature=temperature,
        timeout=timeout,
        fallback_tier="fast",  # If Opus/DeepSeek are out, fall back to M3
    )


def parse_json_response(content: str) -> dict | None:
    """Parse LLM response as JSON, handling ```json fences and stray text.

    Also strips M3 <think>...</think> reasoning blocks before parsing, since
    M3 wraps every response in a think block before the actual answer.
    """
    if not content:
        return None
    # Strip M3 <think>...</think> reasoning blocks (non-greedy, multiline)
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
    # Strip code fences
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.MULTILINE)
        content = re.sub(r"\s*```\s*$", "", content, flags=re.MULTILINE)
    # Try to find JSON object or array in the response
    # (LLMs sometimes wrap or prefix with text)
    match = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", content)
    if match:
        content = match.group(0)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Try to repair truncated JSON: close any open braces/brackets/strings.
        # This salvages responses that hit the max_tokens cap mid-sentence.
        repaired = _try_repair_truncated_json(content)
        if repaired is not None:
            return repaired
        print(f"[extract_common] JSON parse error: unparseable (truncated?)", flush=True)
        print(f"[extract_common] Content was: {content[:500]}", flush=True)
        return None
    except Exception as e:
        print(f"[extract_common] JSON parse error: {e}", flush=True)
        print(f"[extract_common] Content was: {content[:500]}", flush=True)
        return None


def _try_repair_truncated_json(content: str) -> dict | list | None:
    """Best-effort repair of JSON cut off mid-token (e.g. max_tokens cap).

    Strategy: strip any unterminated string and close the unclosed
    object/array. Returns parsed JSON on success, None otherwise.
    """
    s = content
    # Strip the last partial string (anything after the last unescaped quote
    # that opened a string but didn't close)
    last_quote = s.rfind('"')
    if last_quote >= 0:
        # Count unescaped quotes before last_quote
        prefix = s[:last_quote]
        if prefix.count('"') - prefix.count('\\"') % 2 == 1:
            # String is unterminated — strip back to the colon or comma before
            # the opening quote of that string
            s = prefix[:prefix.rfind('"')]
            s = s.rstrip().rstrip(",").rstrip()
    # Count open braces / brackets
    opens = []
    in_string = False
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            i += 2
            continue
        if c == '"':
            in_string = not in_string
        elif not in_string:
            if c in "[{":
                opens.append("}" if c == "{" else "]")
            elif c in "]}":
                if opens:
                    opens.pop()
        i += 1
    if opens:
        s = s + "".join(reversed(opens))
    try:
        return json.loads(s)
    except Exception:
        return None


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text[:60].strip("-")


# ── Dedup-on-ingest (owner-approved 2026-06-09) ──────────────────────────────
# Same source re-ingested across runs slugifies slightly differently and
# created near-duplicate orphan clusters. Before writing a NEW page, check
# (a) exact source tweet-id already on an existing page in the bucket, and
# (b) high title-token overlap with an existing page. Either → duplicate.

_DEDUP_STOP = {"with", "from", "that", "this", "your", "into", "using", "the",
               "and", "for", "you", "via", "how"}
_dedup_index_cache: dict[str, tuple[dict, dict]] = {}


def _dedup_tokens(text: str) -> frozenset:
    return frozenset(w for w in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
                     if w not in _DEDUP_STOP)


def _dedup_index(out_dir: Path) -> tuple[dict, dict]:
    """(tweet_id → slug, slug → title-token set) for a bucket dir.
    Built once per process per dir — extract runs are short-lived."""
    key = str(out_dir)
    if key in _dedup_index_cache:
        return _dedup_index_cache[key]
    by_source: dict = {}
    by_tokens: dict = {}
    for p in out_dir.glob("*.md"):
        head = p.read_text(errors="ignore")[:600]
        for tid in re.findall(r"(?:tweet:|/status/)(\d+)", head):
            by_source.setdefault(tid, p.stem)
        m = re.search(r'^title:\s*["\']?(.+?)["\']?\s*$', head, re.MULTILINE)
        by_tokens[p.stem] = _dedup_tokens((m.group(1) if m else "") + " " + p.stem)
    _dedup_index_cache[key] = (by_source, by_tokens)
    return by_source, by_tokens


def find_duplicate_existing(out_dir: Path, slug: str, title: str,
                            tweet_id: str = "", threshold: float = 0.6):
    """Return the existing slug this new page would duplicate, or None."""
    if not out_dir.exists():
        return None
    by_source, by_tokens = _dedup_index(out_dir)
    if tweet_id and tweet_id in by_source:
        return by_source[tweet_id]
    new_toks = _dedup_tokens(f"{title} {slug}")
    if not new_toks:
        return None
    best, best_j = None, 0.0
    for existing_slug, toks in by_tokens.items():
        if not toks:
            continue
        j = len(new_toks & toks) / len(new_toks | toks)
        if j > best_j:
            best, best_j = existing_slug, j
    return best if best_j >= threshold else None


def save_assets_locally(media_urls: list[str], tweet_id: str, out_dir: Path) -> list[str]:
    """Download tweet media to xai/raw/assets/<tweet_id>.<ext>.
    Returns the local relative paths actually saved.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for i, url in enumerate(media_urls[:4]):  # cap at 4
        try:
            ext = "jpg"
            if "video" in url or "amplify_video" in url:
                ext = "jpg"  # thumb
            elif "png" in url:
                ext = "png"
            elif "." in url.split("?")[0].split("/")[-1]:
                tail = url.split("?")[0].split("/")[-1]
                if "." in tail and len(tail.split(".")[-1]) <= 5:
                    ext = tail.split(".")[-1].lower()
            suffix = f"-{i+1}" if i > 0 else ""
            dest = out_dir / f"{tweet_id}{suffix}.{ext}"
            if dest.exists():
                saved.append(f"raw/assets/{dest.name}")
                continue
            req = urllib.request.Request(url)
            req.add_header("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)")
            with urllib.request.urlopen(req, timeout=15) as resp:
                dest.write_bytes(resp.read())
            saved.append(f"raw/assets/{dest.name}")
        except Exception as e:
            print(f"[extract_common] asset save failed for {url}: {e}", flush=True)
    return saved


def parse_markdown_note(path: Path) -> tuple[dict, str]:
    """Parse YAML frontmatter and body from a Markdown note."""
    import yaml
    content = path.read_text()
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            try:
                fm = yaml.safe_load(parts[1])
                return fm or {}, parts[2].strip()
            except Exception as e:
                print(f"[extract_common] YAML load failed for {path.name}: {e}", flush=True)
    return {}, content.strip()


def parse_markdown_sections(body: str) -> dict[str, str]:
    """Split markdown body by ## headers into a dictionary."""
    sections = {}
    current_header = None
    current_lines = []
    
    for line in body.splitlines():
        if line.startswith("## "):
            if current_header:
                sections[current_header] = "\n".join(current_lines).strip()
            current_header = line[3:].strip()
            current_lines = []
        elif current_header:
            current_lines.append(line)
        else:
            if line.strip():
                if "" not in sections:
                    sections[""] = ""
                sections[""] = (sections[""] + "\n" + line).strip()
            
    if current_header:
        sections[current_header] = "\n".join(current_lines).strip()
        
    return sections


def get_original_handle(body: str, default: str = "unknown") -> str:
    """Parse original handle from source attribution line in note body."""
    match = re.search(r"Source:\s*\[@([^\]]+)\]", body)
    if match:
        return match.group(1)
    return default


def merge_sources(existing_source_sec: str, new_tweet_url: str, new_linked_url: str) -> str:
    """Combine existing sources list with new ones, avoiding duplicates."""
    lines = []
    if existing_source_sec:
        for line in existing_source_sec.splitlines():
            line = line.strip()
            if line.startswith("- ") or line.startswith("* "):
                lines.append(line)
                
    new_tweet_line = f"- Tweet: <{new_tweet_url}>"
    if new_tweet_line not in lines:
        lines.append(new_tweet_line)
        
    if new_linked_url and new_linked_url != "_(none)_" and new_linked_url != "_(none)":
        # Check if the URL is already in the list
        if not any(new_linked_url in l for l in lines):
            lines.append(f"- Linked: {new_linked_url}")
            
    return "\n".join(lines)

