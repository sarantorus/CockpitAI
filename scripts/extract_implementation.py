"""
extract_implementation.py — DeepSeek → implementation/<slug>.md  (v2 — real understanding)
==========================================================================================

For each classified-implementation bookmark:
1. Builds complete input (handle, name, real URL, media, resolved t.co, fetched pages)
2. Calls DeepSeek with anti-hallucination system prompt
3. Writes an implementation page with REAL install commands and REAL code from inputs

DEPTH REQUIREMENTS (per user feedback — implementation bucket needs "enough to implement"):
- Real install command (only if visible in tweet / fetched page)
- Code example (only if visible in tweet / fetched page) — empty string otherwise
- Real repo URL (from resolved t.co → final URL)
- 3-7 integration steps (concrete, not "install the library")
- Comparison to 1-2 alternatives (e.g. "vs X library, this is better for Y")
- Honest notes on whether this is production-ready or just a demo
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
    parse_markdown_note,
    parse_markdown_sections,
    get_original_handle,
    merge_sources,
)


IMPL_SPECIFIC_SYSTEM = NO_HALLUCINATION_PREFIX + context_block() + """

OUTPUT SCHEMA (only valid JSON, no prose outside the JSON):

{
  "title": "Short title, 5-10 words, names the tool/library/framework",
  "what_it_is": "1-2 paragraphs: what the tool does, who it's for, the main use case.",
  "code_example": "ACTUAL code from the tweet or fetched page. If not present, return empty string. Do not invent code.",
  "install": "ACTUAL install command from the tweet or fetched page (e.g. 'pip install X', 'npm i -g Y'). If not present, return empty string.",
  "language": "python|typescript|go|rust|javascript|swift|shell|other",
  "integration_steps": [
    "3-7 concrete steps. Each step is a single action like 'git clone <repo>', 'pip install <pkg>', 'import <module> in your code'.",
    "Use the EXACT package/repo name from the input — never invent."
  ],
  "alternatives_comparison": [
    "vs alternative 1 (1 sentence): when to use this vs the other",
    "vs alternative 2 (1 sentence, if relevant)"
  ],
  "production_readiness": "1-2 sentences: is this a real production tool, a demo, an experimental fork?",
  "wikilinks": ["existing-page-slug-a"],
  "source_url": "The repo URL from resolved URLs, or the tweet URL. NEVER invent."
}

CRITICAL: if the tweet only has a screenshot/gif and no install command, the install field MUST be empty string. Do not guess "pip install <name>".
"""

IMPL_MERGE_SYSTEM = NO_HALLUCINATION_PREFIX + context_block() + """
You are merging a new incoming tool/library discovery into an existing implementation note.
Your goal is to produce a single, unified, synthesized JSON structure that combines all unique, high-signal installation details, code examples, and integration plans from both sources.

OUTPUT SCHEMA (only valid JSON, no prose outside the JSON):

{
  "title": "A unified title that captures the tool (prefer the existing title unless the new source has a more accurate name)",
  "what_it_is": "1-2 paragraphs: synthesized description of the tool, its main features, and who it's for.",
  "code_example": "The best code example. If the new source has a better/updated code example, use it; otherwise retain the existing one.",
  "install": "The actual install command. Retain the existing or update if the new source has a better one.",
  "language": "python|typescript|go|rust|javascript|swift|shell|other",
  "integration_steps": [
    "3-7 concrete integration steps, merged and updated to reflect both sources."
  ],
  "alternatives_comparison": [
    "vs alternative 1 (1 sentence)",
    "vs alternative 2 (1 sentence, if relevant)"
  ],
  "production_readiness": "1-2 sentences evaluating production readiness, combining insights from both sources.",
  "wikilinks": ["slug-a"],
  "source_url": "The primary repo/link URL."
}
"""


def render_merged_impl_md(
    title: str,
    created: str,
    updated: str,
    tags: list[str],
    sources: list[str],
    score: float,
    confidence: str,
    language: str,
    media: list,
    verbatim_block: str,
    what_it_is: str,
    code_example: str,
    install: str,
    steps: list[str],
    alts: list[str],
    production_readiness: str,
    source_block: str,
    related_links: str
) -> str:
    code_block = f"```{language}\n{code_example}\n```" if code_example else "_(no code shown in tweet)_"
    install_block = f"```bash\n{install}\n```" if install else "_(no install command in tweet — see source URL)_"
    steps_md = "\n".join(f"- [ ] {s}" for s in steps) if steps else "_(no steps defined)_"
    alts_md = "\n".join(f"- {a}" for a in alts) if alts else "_(no comparison provided)_"
    
    fm_lines = [
        "---",
        f'title: "{title.replace(chr(34), chr(39))}"',
        f"created: {created}",
        f"updated: {updated}",
        "type: implementation",
        "bucket: implementation",
        f"tags: {tags}",
        f"sources: {sources}",
        f"confidence: {confidence}",
        f"score: {score}",
        f"language: {language}"
    ]
    if media:
        import yaml
        media_dump = yaml.safe_dump({"media": media}, default_flow_style=False).strip()
        media_lines = media_dump.splitlines()[1:]
        fm_lines.append("media:")
        for ml in media_lines:
            fm_lines.append(f"  {ml}")
            
    fm_lines.append("---")
    fm_str = "\n".join(fm_lines)
    
    return f"""{fm_str}

# {title}

{verbatim_block}

## What It Is

{what_it_is}

## Code Example

{code_block}

## Install / Setup

{install_block}

## Integration Plan

{steps_md}

## Alternatives

{alts_md}

## Production Readiness

{production_readiness}

## Source

{source_block}

## Related Pages

{related_links}
"""



def render_impl_md(tweet: dict, extracted: dict) -> str:
    today = date.today().isoformat()
    handle = tweet.get("handle") or "unknown"
    name = tweet.get("name") or handle
    tweet_id = tweet.get("id") or "unknown"
    tweet_url = tweet.get("url") or f"https://x.com/{handle}/status/{tweet_id}"
    text = tweet.get("text", "")
    title = extracted.get("title", text[:50])
    language = extracted.get("language", "other")
    score = (tweet.get("score") or {}).get("total", 0)
    gh_stars = (tweet.get("score") or {}).get("gh_stars", 0)

    tags = ["implementation", language]
    text_lower = (text + " " + extracted.get("what_it_is", "")).lower()
    for tag in ["ai", "llm", "agents", "rag", "eval", "tooling", "dev", "design", "claude", "ui", "html", "css"]:
        if tag in text_lower:
            tags.append(tag)

    code = extracted.get("code_example", "").strip()
    code_block = f"```{language}\n{code}\n```" if code else "_(no code shown in tweet)_"

    install = extracted.get("install", "").strip()
    install_block = f"```bash\n{install}\n```" if install else "_(no install command in tweet — see source URL)_"

    steps = extracted.get("integration_steps", [])
    steps_md = "\n".join(f"- [ ] {s}" for s in steps) if steps else "_(no steps defined)_"

    wikilinks = extracted.get("wikilinks", [])
    related_links = "\n".join(f"- [[{w}]]" for w in wikilinks) if wikilinks else "_(none yet)_"

    alts = extracted.get("alternatives_comparison", [])
    alts_md = "\n".join(f"- {a}" for a in alts) if alts else "_(no comparison provided)_"

    return f"""---
title: "{title.replace(chr(34), chr(39))}"
created: {today}
updated: {today}
type: implementation
bucket: implementation
tags: {tags}
sources: [tweet:{tweet_id}]
confidence: medium
score: {score}
language: {language}
---

# {title}

> Source: [@{handle}]({tweet_url}) ({name}) · {gh_stars:.0f}/100 GH signal · bookmarked {today}

## Verbatim Tweet

> {text}

## What It Is

{extracted.get("what_it_is", "_(no description)_")}

## Code Example

{code_block}

## Install / Setup

{install_block}

## Integration Plan

{steps_md}

## Alternatives

{alts_md}

## Production Readiness

{extracted.get("production_readiness", "_(not specified)_")}

## Source

- Tweet: <{tweet_url}>
- Repo/Link: {extracted.get("source_url", "_(none)_")}

## Related Pages

{related_links}
"""


def extract_all(tweets: list[dict], out_dir: Path, skip_existing: bool = True) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for t in tweets:
        bucket = (t.get("classification") or {}).get("bucket")
        if bucket != "implementation":
            continue
        tweet_input = build_tweet_input(t)
        tweet_input = enrich_with_resolved_urls(tweet_input)
        user_prompt = format_tweet_for_prompt(tweet_input)

        content = call_deepseek(IMPL_SPECIFIC_SYSTEM, user_prompt, temperature=0.2, max_tokens=2500)
        extracted = parse_json_response(content) if content else None
        if not extracted:
            print(f"[impl] no extraction for {t.get('id')}", flush=True)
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
        # Dedup-on-ingest: same tweet-id or high title overlap with an existing
        # page → treat as that page (skip, or merge under --force).
        if not path.exists():
            dup = find_duplicate_existing(out_dir, slug, title, str(t.get("id", "")))
            if dup:
                if skip_existing:
                    print(f"[impl] near-dup of {dup}, skip: {slug}", flush=True)
                    continue
                print(f"[impl] near-dup of {dup} → merging into it", flush=True)
                slug = dup
                path = out_dir / f"{slug}.md"
        today = date.today().isoformat()

        # Merge the enriched input back into the tweet dict for rendering
        merged_tweet = {**t, "handle": tweet_input["handle"], "name": tweet_input["name"], "url": tweet_input["tweet_url"]}

        if path.exists():
            if skip_existing:
                print(f"[impl] exists, skip: {slug}", flush=True)
                continue
            
            print(f"[impl] exists, merging: {slug}", flush=True)
            existing_fm, existing_body = parse_markdown_note(path)
            existing_sections = parse_markdown_sections(existing_body)
            
            merge_prompt = f"""EXISTING NOTE TITLE: {title}

EXISTING NOTE CONTENT:
---
{existing_body}
---

INCOMING NEW SOURCE DETAILS:
{user_prompt}
"""
            content = call_deepseek(IMPL_MERGE_SYSTEM, merge_prompt, temperature=0.2, max_tokens=2500)
            merged_extracted = parse_json_response(content) if content else None
            if not merged_extracted:
                print(f"[impl] merge failed for {slug}, keeping existing", flush=True)
                continue
                
            # Union tags
            existing_tags = existing_fm.get("tags", [])
            language = merged_extracted.get("language", "other")
            new_tags = [language]
            text_lower = (t.get("text", "") + " " + merged_extracted.get("what_it_is", "")).lower()
            for tag in ["ai", "llm", "agents", "rag", "eval", "tooling", "dev", "design", "claude", "ui", "html", "css"]:
                if tag in text_lower:
                    new_tags.append(tag)
            merged_tags = sorted(list(set(existing_tags + ["implementation"] + new_tags)))
            
            # Union sources list
            existing_sources = existing_fm.get("sources", [])
            new_source = f"tweet:{t.get('id')}"
            if new_source not in existing_sources:
                merged_sources = existing_sources + [new_source]
            else:
                merged_sources = existing_sources
                
            # Max score
            score = (t.get("score") or {}).get("total", 0)
            merged_score = max(existing_fm.get("score", 0), score)
            
            # Media
            media = existing_fm.get("media", [])
            
            # verbatim block
            existing_verbatim = existing_sections.get("Verbatim Tweet", "")
            orig_handle = get_original_handle(existing_body)
            new_verbatim_text = t.get("text", "")
            new_handle = tweet_input["handle"]
            
            if "From @" in existing_verbatim:
                verbatim_block = f"## Verbatim Tweet\n\n{existing_verbatim}\n\nFrom @{new_handle}:\n> {new_verbatim_text}"
            else:
                verbatim_block = f"## Verbatim Tweet\n\nFrom @{orig_handle}:\n{existing_verbatim}\n\nFrom @{new_handle}:\n> {new_verbatim_text}"
                
            # source block
            existing_source_sec = existing_sections.get("Source", "")
            new_tweet_url = tweet_input["tweet_url"]
            new_linked_url = merged_extracted.get("source_url", "")
            source_block = merge_sources(existing_source_sec, new_tweet_url, new_linked_url)
            
            # related links
            existing_related_sec = existing_sections.get("Related Pages", "")
            new_related_list = merged_extracted.get("wikilinks", [])
            existing_links = []
            if existing_related_sec:
                for line in existing_related_sec.splitlines():
                    match = re.search(r"\[\[([^\]]+)\]\]", line)
                    if match:
                        existing_links.append(match.group(1).strip())
            merged_links = sorted(list(set(existing_links + new_related_list)))
            related_links = "\n".join(f"- [[{w}]]" for w in merged_links) if merged_links else "_(none yet)_"
            
            path.write_text(
                render_merged_impl_md(
                    title=merged_extracted.get("title", title),
                    created=existing_fm.get("created", today),
                    updated=today,
                    tags=merged_tags,
                    sources=merged_sources,
                    score=merged_score,
                    confidence=existing_fm.get("confidence", "medium"),
                    language=language,
                    media=media,
                    verbatim_block=verbatim_block,
                    what_it_is=merged_extracted.get("what_it_is", ""),
                    code_example=merged_extracted.get("code_example", ""),
                    install=merged_extracted.get("install", ""),
                    steps=merged_extracted.get("integration_steps", []),
                    alts=merged_extracted.get("alternatives_comparison", []),
                    production_readiness=merged_extracted.get("production_readiness", ""),
                    source_block=source_block,
                    related_links=related_links
                )
            )
        else:
            path.write_text(render_impl_md(merged_tweet, extracted))
        written.append(path)
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="scored.json")
    ap.add_argument("--out-dir", required=True, help="xai/implementation/")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    args = ap.parse_args()

    with open(args.inp) as f:
        tweets = json.load(f)

    written = extract_all(tweets, Path(args.out_dir), skip_existing=not args.force)
    print(f"[impl] wrote {len(written)} files", flush=True)
    for p in written[:10]:
        print(f"  {p}", flush=True)


if __name__ == "__main__":
    main()
