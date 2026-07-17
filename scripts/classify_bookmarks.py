"""
classify_bookmarks.py — L1 + L2 classifier for X bookmarks
============================================================

Classifies bookmarks into 3 buckets: knowledge / implementation / must_try.
Multi-model routing for token efficiency:
- Local heuristic (URL domain) → free, fast pre-tag
- DeepSeek (deepseek-chat) → primary, ~$0.14/1M tokens
- MiniMax M3 (MINIMAX_API_KEY) → fallback, fast triage

Usage:
    python3 classify_bookmarks.py --in bookmarks.json --out classified.json
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

# Load env
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ─────────────────────────────────────────────────────────────────────
# LLM response cleanup
# ─────────────────────────────────────────────────────────────────────

def _strip_thinking_and_fences(content: str) -> str:
    """Strip <think> blocks, ```json fences, and trailing prose after JSON.

    Haiku/claude sometimes appends reasoning text after the closing fence.
    Extracts the first complete JSON object/array so trailing text doesn't
    break json.loads.
    """
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
    content = content.strip()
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
# L1: Local heuristic pre-classification
# ─────────────────────────────────────────────────────────────────────

HEURISTIC_RULES = [
    # (url_pattern, bucket, weight)
    (r"github\.com/[\w-]+/[\w.-]+", "implementation", 0.7),
    (r"arxiv\.org/abs/", "knowledge", 0.8),
    (r"arxiv\.org/pdf/", "knowledge", 0.8),
    (r"huggingface\.co/", "implementation", 0.6),
    (r"papers\.withcode\.com", "implementation", 0.6),
    (r"pypi\.org/project/", "implementation", 0.7),
    (r"npmjs\.com/package/", "implementation", 0.7),
    (r"docs\.", "knowledge", 0.4),
    (r"wikipedia\.org", "knowledge", 0.7),
    (r"\.pdf($|\?)", "knowledge", 0.7),
    (r"youtube\.com|youtu\.be", "knowledge", 0.5),
    (r"medium\.com", "knowledge", 0.4),
    (r"substack\.com", "knowledge", 0.4),
]


def _heuristic_classify(tweet: dict) -> tuple[Optional[str], float]:
    """Return (bucket, confidence) from URL patterns alone. None if no signal."""
    text = (tweet.get("text", "") + " " + " ".join(
        u.get("expanded_url", "") for u in tweet.get("urls", [])
    )).lower()

    votes = {"knowledge": 0.0, "implementation": 0.0, "must_try": 0.0}
    for pattern, bucket, weight in HEURISTIC_RULES:
        if re.search(pattern, text):
            votes[bucket] += weight

    best = max(votes, key=votes.get)
    if votes[best] >= 0.5:
        return best, min(votes[best], 1.0)
    return None, 0.0


# ─────────────────────────────────────────────────────────────────────
# L2: LLM classification
# ─────────────────────────────────────────────────────────────────────

CLASSIFY_SYSTEM = """You are a precise classifier. Given a batch of tweets, classify each into exactly one bucket:
- knowledge: pure reference material, concepts, papers, articles, explanations, theory
- implementation: code, libraries, frameworks, tools, runnable demos, GitHub repos, APIs
- must_try: high-value experiments the user should actually test on their machine

Output ONLY a JSON object (no prose, no markdown fences) with a single key "results" whose value is a list, in the same order as the input. Each list item:
{"id": "<tweet id>", "bucket": "knowledge|implementation|must_try", "confidence": 0.0-1.0, "reasoning": "<one short sentence>"}

Heuristic hint for each tweet: URL/domain analysis suggests "{{hint_bucket}}" ({{hint_conf}}).
Use the hint as a strong signal but override if the tweet text contradicts it.

Return {"results": [...]} with one entry per input tweet, in input order."""


_CLASSIFY_CHUNK = 25  # tweets per LLM call — keeps prompt small, avoids timeouts


def _classify_chunk(items: list[dict], system_with_ctx: str) -> list[dict]:
    """Classify one chunk of items via the fast tier. Returns list or None on failure."""
    from llm_router import call_llm
    content = call_llm(
        "fast",
        system_with_ctx,
        "Classify each tweet:\n" + json.dumps(items, indent=2),
        max_tokens=2000,
        temperature=0.1,
        timeout=180,
        fallback_tier="balanced",
        response_format={"type": "json_object"},
    )
    if content is None:
        return None
    content = _strip_thinking_and_fences(content)
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as e:
        print(f"[classify] parse failed on chunk: {e}", file=sys.stderr)
        return None
    if isinstance(parsed, dict):
        for v in parsed.values():
            if isinstance(v, list):
                parsed = v
                break
        else:
            return None
    if not isinstance(parsed, list):
        return None
    # Re-key by position if ids missing
    if parsed and "id" not in parsed[0]:
        for i, item in enumerate(parsed):
            if i < len(items):
                item["id"] = str(items[i].get("id", ""))
    return parsed


def _llm_classify_via_router(tweets: list[dict], hints: list[tuple]) -> list[dict]:
    """Batch classify via the fast tier, chunked at _CLASSIFY_CHUNK items/call.

    Chunking keeps each prompt small (~25 tweets) so Haiku can respond
    within the timeout and produce accurate per-bucket output.
    """
    all_items = []
    for t, (hb, hc) in zip(tweets, hints):
        all_items.append({
            "id": t.get("id"),
            "text": t.get("text", "")[:500],
            "urls": [u.get("expanded_url", "") for u in t.get("urls", [])],
            "hint_bucket": hb or "unknown",
            "hint_conf": round(hc, 2),
        })

    from _extract_common import context_block
    user_ctx = context_block()
    system_with_ctx = CLASSIFY_SYSTEM + ("\n\n" + user_ctx if user_ctx else "")

    results = []
    for start in range(0, len(all_items), _CLASSIFY_CHUNK):
        chunk = all_items[start:start + _CLASSIFY_CHUNK]
        chunk_result = _classify_chunk(chunk, system_with_ctx)
        if chunk_result is None:
            print(f"[classify] chunk {start//(_CLASSIFY_CHUNK)+1} failed, using heuristic for those {len(chunk)} items",
                  file=sys.stderr)
            # Fall back per-item for this chunk only
            for item in chunk:
                results.append({"id": item["id"],
                                 "bucket": item["hint_bucket"] or "knowledge",
                                 "confidence": item["hint_conf"],
                                 "reasoning": "heuristic fallback (chunk failed)"})
        else:
            results.extend(chunk_result)
            n_chunks = (len(all_items) + _CLASSIFY_CHUNK - 1) // _CLASSIFY_CHUNK
            print(f"[classify] chunk {start//(_CLASSIFY_CHUNK)+1}/{n_chunks} done ({len(chunk)} items)",
                  file=sys.stderr)

    return results if results else None


# ─────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────

def classify(tweets: list[dict]) -> list[dict]:
    """Return tweets with `.classification` key added."""
    hints = [_heuristic_classify(t) for t in tweets]
    high_conf_count = sum(1 for _, c in hints if c >= 0.8)
    print(f"[classify] {len(tweets)} tweets | heuristic high-conf: {high_conf_count}", file=sys.stderr)

    # Try the OpenRouter `fast` tier (M3 -> V4 Flash fallback)
    result = _llm_classify_via_router(tweets, hints)

    # Final fallback: heuristic only
    if result is None:
        print("[classify] LLM failed, using heuristic only", file=sys.stderr)
        result = []
        for t, (hb, hc) in zip(tweets, hints):
            if hb:
                result.append({"id": t.get("id"), "bucket": hb, "confidence": hc, "reasoning": "heuristic only"})
            else:
                result.append({"id": t.get("id"), "bucket": "knowledge", "confidence": 0.3, "reasoning": "default fallback"})

    # Merge results back into tweets
    by_id = {r.get("id"): r for r in result}
    for t in tweets:
        r = by_id.get(t.get("id"), {})
        t["classification"] = {
            "bucket": r.get("bucket", "knowledge"),
            "confidence": float(r.get("confidence", 0.5)),
            "reasoning": r.get("reasoning", ""),
        }
    return tweets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="bookmarks.json from catchup.py")
    ap.add_argument("--out", required=True, help="classified.json")
    args = ap.parse_args()

    with open(args.inp) as f:
        tweets = json.load(f)

    classified = classify(tweets)

    with open(args.out, "w") as f:
        json.dump(classified, f, indent=2)

    buckets = {}
    for t in classified:
        b = t["classification"]["bucket"]
        buckets[b] = buckets.get(b, 0) + 1
    print(f"[classify] Done. Distribution: {buckets}", file=sys.stderr)
    print(args.out)


if __name__ == "__main__":
    main()
