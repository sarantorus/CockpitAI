"""
extract_must_try.py — DeepSeek priority + reasoning → must_try/<slug>.md  (v2 — real understanding)
==================================================================================================

For each classified-must-try bookmark:
1. Builds complete input (handle, name, real URL, media, resolved t.co, fetched pages)
2. Calls DeepSeek with anti-hallucination system prompt
3. Writes a must-try page with REAL commands and CONCRETE success criteria

DEPTH REQUIREMENTS (per user feedback — must_try bucket needs "enough context to do the implementation in one shot"):
- Real install command (only if visible in tweet / fetched page)
- Real test plan with actual commands to run
- Success criteria tied to verifiable outcomes (not "it works")
- Priority reasoning: why this priority, not just a label
- Mac Fit notes: actual dependencies, RAM/disk needs
- Realistic time estimate
- Honest notes on what could go wrong

NOT auto-approved — user reviews and toggles `status: approved`.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent))
from _extract_common import (
    NO_HALLUCINATION_PREFIX,
    context_block,
    build_tweet_input,
    enrich_with_resolved_urls,
    format_tweet_for_prompt,
    call_deepseek,
    parse_json_response,
    slugify,
    find_duplicate_existing,
)


MUST_TRY_SPECIFIC_SYSTEM = NO_HALLUCINATION_PREFIX + context_block() + """

OUTPUT SCHEMA (only valid JSON, no prose outside the JSON):

{
  "title": "Short title, 5-10 words, names the action",
  "priority": "P0|P1|P2",
  "priority_reasoning": "1-2 sentences: WHY this priority, not just the label. P0 = drop everything, try this week. P1 = try this month. P2 = try when time permits.",
  "why": "1-2 paragraphs: what problem this solves, why the user should care. First sentence should be a close paraphrase of the tweet.",
  "test_plan": [
    "Step 1: setup — REAL install command (e.g. 'pip install <pkg>', 'brew install <tool>'). Empty if not in inputs.",
    "Step 2: run — REAL command to invoke the tool / model / API.",
    "Step 3: verify — concrete verification step (e.g. 'expect output contains 15 sources', 'latency under 2s')."
  ],
  "success_criteria": [
    "Criterion tied to a VERIFIABLE outcome (e.g. 'output includes 15 distinct URLs', 'inference completes in <30s', 'audio quality acceptable to my ear').",
    "Each criterion should be checkable in a single session."
  ],
  "time_estimate": "5min|30min|2h|1d",
  "mac_fit_notes": "1-2 sentences: M3 MacBook Pro 32GB specific notes — install deps, RAM/disk needs, GPU vs CPU.",
  "failure_modes": "1-2 sentences: what could go wrong, what to try if it does.",
  "wikilinks": ["related-slug"],
  "source_url": "The tweet URL or linked URL. NEVER invent."
}

CRITICAL: if the tweet only has a screenshot, the test_plan install step should reference the source URL. Do not invent commands.
"""


def render_must_try_md(tweet: dict, extracted: dict) -> str:
    today = date.today().isoformat()
    handle = tweet.get("handle") or "unknown"
    name = tweet.get("name") or handle
    tweet_id = tweet.get("id") or "unknown"
    tweet_url = tweet.get("url") or f"https://x.com/{handle}/status/{tweet_id}"
    text = tweet.get("text", "")
    title = extracted.get("title", text[:50])
    priority = extracted.get("priority", "P2")
    time_est = extracted.get("time_estimate", "30min")
    score = (tweet.get("score") or {}).get("total", 0)
    mac_fit = (tweet.get("score") or {}).get("mac_fit", 0)

    tags = ["must_try", f"priority-{priority.lower()}"]
    text_lower = (text + " " + extracted.get("why", "")).lower()
    for tag in ["ai", "llm", "agents", "rag", "eval", "tooling", "design", "claude", "voice", "local", "dictation"]:
        if tag in text_lower:
            tags.append(tag)

    test_plan = extracted.get("test_plan", [])
    test_md = "\n".join(f"- [ ] {s}" for s in test_plan) if test_plan else "_(no plan yet)_"
    success = extracted.get("success_criteria", [])
    success_md = "\n".join(f"- [ ] {c}" for c in success) if success else "_(no criteria)_"

    wikilinks = extracted.get("wikilinks", [])
    related_links = "\n".join(f"- [[{w}]]" for w in wikilinks) if wikilinks else "_(none yet)_"

    return f"""---
title: "{title.replace(chr(34), chr(39))}"
created: {today}
updated: {today}
type: experiment
bucket: must_try
tags: {tags}
sources: [tweet:{tweet_id}]
confidence: medium
score: {score}
priority: {priority}
time_estimate: {time_est}
mac_fit: {mac_fit}/100
status: backlog
---

# {title}

> Source: [@{handle}]({tweet_url}) ({name}) · {priority} · {time_est} · mac_fit {mac_fit}/100 · bookmarked {today}

## Verbatim Tweet

> {text}

## Why

{extracted.get("why", "_(no reasoning)_")}

**Priority reasoning:** {extracted.get("priority_reasoning", "_(not specified)_")}

## How (M3 MacBook Pro 32GB)

{test_md}

## Success Criteria

{success_md}

## Mac Fit Notes

{extracted.get("mac_fit_notes", "_(not specified)_")}

## Failure Modes

{extracted.get("failure_modes", "_(not specified)_")}

## Source

- Tweet: <{tweet_url}>
- Linked: {extracted.get("source_url", "_(none)_")}

## Status

- [x] Backlog (auto-created on ingest)
- [ ] Reviewed by user — toggle `status: approved` to trigger PRD drafting
- [ ] PRD drafted in `docs/prds/`
- [ ] Design drafted in `docs/designs/`
- [ ] Planning drafted in `docs/planning/`
- [ ] Executed

## Related Pages

{related_links}
"""


def extract_all(tweets: list[dict], out_dir: Path, skip_existing: bool = True) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for t in tweets:
        bucket = (t.get("classification") or {}).get("bucket")
        if bucket != "must_try":
            continue
        tweet_input = build_tweet_input(t)
        tweet_input = enrich_with_resolved_urls(tweet_input)
        user_prompt = format_tweet_for_prompt(tweet_input)

        content = call_deepseek(MUST_TRY_SPECIFIC_SYSTEM, user_prompt, temperature=0.2, max_tokens=2500)
        extracted = parse_json_response(content) if content else None
        if not extracted:
            print(f"[must_try] no extraction for {t.get('id')}", flush=True)
            continue

        # Prefer a real external URL from the resolved list (e.g. GitHub repo).
        candidate_external_url = None
        for r in tweet_input.get("resolved_urls", []):
            ru = r.get("resolved", "")
            if ru and "t.co" not in ru and "x.com" not in ru and "twitter.com" not in ru:
                candidate_external_url = ru
                break
        if candidate_external_url:
            extracted["source_url"] = candidate_external_url
        elif not extracted.get("source_url"):
            extracted["source_url"] = tweet_input["tweet_url"]

        title = extracted.get("title", t.get("text", "")[:50])
        slug = slugify(title) or f"bookmark-{t.get('id', 'unknown')}"
        path = out_dir / f"{slug}.md"
        if skip_existing and path.exists():
            print(f"[must_try] exists, skip: {slug}", flush=True)
            continue
        # Dedup-on-ingest: same tweet-id or high title overlap → skip the near-dup.
        if skip_existing and not path.exists():
            dup = find_duplicate_existing(out_dir, slug, title, str(t.get("id", "")))
            if dup:
                print(f"[must_try] near-dup of {dup}, skip: {slug}", flush=True)
                continue
        merged = {**t, "handle": tweet_input["handle"], "name": tweet_input["name"], "url": tweet_input["tweet_url"]}
        path.write_text(render_must_try_md(merged, extracted))
        written.append(path)
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="scored.json")
    ap.add_argument("--out-dir", required=True, help="xai/must_try/")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    args = ap.parse_args()

    with open(args.inp) as f:
        tweets = json.load(f)

    written = extract_all(tweets, Path(args.out_dir), skip_existing=not args.force)
    print(f"[must_try] wrote {len(written)} files", flush=True)
    for p in written[:10]:
        print(f"  {p}", flush=True)


if __name__ == "__main__":
    main()
