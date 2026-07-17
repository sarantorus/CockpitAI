"""
extract_knowledge.py — DeepSeek research → knowledge/<slug>.md  (v2 — real understanding)
==========================================================================================

For each classified-knowledge bookmark:
1. Builds a complete input dict with handle, name, real URL, media, resolved t.co URLs
2. Fetches linked GitHub repos / blog posts when present
3. Calls DeepSeek with anti-hallucination system prompt
4. Writes a knowledge page grounded in real evidence

DEPTH REQUIREMENTS (per user feedback — knowledge bucket needs "enough info to learn"):
- Verbatim quote of tweet text in `summary` or as a callout
- 3-5 substantive key ideas (not generic platitudes)
- One-paragraph "what's actually new here" — i.e. is this novel or derivative?
- Comparison to 1-2 alternatives or prior work (if relevant)
- All URLs traceable to tweet text or fetched page content
- Wikilinks to other wiki pages only if those pages exist
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from datetime import date

# Allow imports from same directory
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


KNOWLEDGE_SPECIFIC_SYSTEM = NO_HALLUCINATION_PREFIX + context_block() + """

OUTPUT SCHEMA (only valid JSON, no prose outside the JSON):

{
  "title": "Short title, 5-10 words, captures the concept",
  "summary": "3-5 sentence distillation. First sentence must be a verbatim quote (or close paraphrase) of the tweet. Subsequent sentences expand with what we know from the resolved URLs / fetched pages.",
  "key_ideas": [
    "3-5 substantive ideas, each 1-2 sentences. Not platitudes — concrete claims.",
    "Each claim should be traceable to the tweet, the resolved URLs, or the fetched pages."
  ],
  "what_is_novel": "1-2 sentences: is this new/different from prior work, or is it incremental? If derivative, say so.",
  "comparison": [
    "Compare to alternative 1 (1 sentence). Why would someone use this instead?",
    "Compare to alternative 2 (1 sentence, if relevant)."
  ],
  "related_concepts": ["concept-a", "concept-b", "concept-c"],
  "wikilinks": ["existing-page-slug-a", "existing-page-slug-b"],
  "source_url": "The article/paper URL from the resolved URLs list, or the tweet URL if no linked content. NEVER invent."
}

If the tweet is too thin (1 sentence, no link, no depth), return:
{"title": "(insufficient content)", "summary": "Tweet too thin to extract.", "key_ideas": [], "what_is_novel": "", "comparison": [], "related_concepts": [], "wikilinks": [], "source_url": ""}
"""

KNOWLEDGE_MERGE_SYSTEM = NO_HALLUCINATION_PREFIX + context_block() + """
You are merging a new incoming tweet/page discovery into an existing knowledge note.
Your goal is to produce a single, unified, synthesized JSON structure that combines all unique, high-signal information from both sources.

OUTPUT SCHEMA (only valid JSON, no prose outside the JSON):

{
  "title": "A unified title that captures the concept (prefer the existing title unless the new source makes it obsolete/inaccurate)",
  "summary": "A 3-5 sentence synthesized distillation. Factually merge the existing summary with the new source details.",
  "key_ideas": [
    "3-5 substantive key ideas. Retain existing unique key ideas, and merge or add new key ideas from the new source."
  ],
  "what_is_novel": "1-2 sentences explaining what is novel/different about this concept, updated with the new source's perspective.",
  "comparison": [
    "Compare to alternative 1 (1 sentence).",
    "Compare to alternative 2 (1 sentence, if relevant)."
  ],
  "related_concepts": ["concept-a", "concept-b"],
  "wikilinks": ["slug-a", "slug-b"],
  "source_url": "The primary article/paper/repo URL. Prefer a real external URL if available."
}
"""


def render_merged_knowledge_md(
    title: str,
    created: str,
    updated: str,
    tags: list[str],
    sources: list[str],
    score: float,
    confidence: str,
    media: list,
    verbatim_block: str,
    summary: str,
    what_is_novel: str,
    key_ideas: list[str],
    comparison: list[str],
    related_concepts: list[str],
    source_block: str,
    related_links: str
) -> str:
    ideas_md = "\n".join(f"- {idea}" for idea in key_ideas) if key_ideas else "_(no key ideas extracted)_"
    concepts_md = ", ".join(f"[[{c}]]" for c in related_concepts) if related_concepts else "_(none)_"
    comparison_md = "\n".join(f"- {c}" for c in comparison) if comparison else "_(no comparison provided)_"
    
    fm_lines = [
        "---",
        f'title: "{title.replace(chr(34), chr(39))}"',
        f"created: {created}",
        f"updated: {updated}",
        "type: concept",
        "bucket: knowledge",
        f"tags: {tags}",
        f"sources: {sources}",
        f"confidence: {confidence}",
        f"score: {score}"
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

## Summary

{summary}

## What's New Here

{what_is_novel}

## Key Ideas

{ideas_md}

## Comparison

{comparison_md}

## Related Concepts

{concepts_md}

## Source

{source_block}

## Related Pages

{related_links}
"""


def render_knowledge_md(tweet: dict, extracted: dict) -> str:
    today = date.today().isoformat()
    handle = tweet.get("handle") or "unknown"
    name = tweet.get("name") or handle
    tweet_id = tweet.get("id") or "unknown"
    tweet_url = tweet.get("url") or f"https://x.com/{handle}/status/{tweet_id}"
    text = tweet.get("text", "")
    title = extracted.get("title", text[:50])
    score = (tweet.get("score") or {}).get("total", 0)

    tags = ["knowledge"]
    text_lower = (text + " " + extracted.get("summary", "")).lower()
    for tag in ["ai", "llm", "agents", "rag", "eval", "tooling", "design", "memory", "voice", "harness", "claude", "openai", "local"]:
        if tag in text_lower:
            tags.append(tag)

    wikilinks = extracted.get("wikilinks", [])
    related_links = "\n".join(f"- [[{w}]]" for w in wikilinks) if wikilinks else "_(none yet — this is a new concept)"

    key_ideas = extracted.get("key_ideas", [])
    ideas_md = "\n".join(f"- {idea}" for idea in key_ideas) if key_ideas else "_(no key ideas extracted)_"

    related_concepts = extracted.get("related_concepts", [])
    concepts_md = ", ".join(f"[[{c}]]" for c in related_concepts) if related_concepts else "_(none)_"

    comparison = extracted.get("comparison", [])
    comparison_md = "\n".join(f"- {c}" for c in comparison) if comparison else "_(no comparison provided)_"

    return f"""---
title: "{title.replace(chr(34), chr(39))}"
created: {today}
updated: {today}
type: concept
bucket: knowledge
tags: {tags}
sources: [tweet:{tweet_id}]
confidence: medium
score: {score}
---

# {title}

> Source: [@{handle}]({tweet_url}) ({name}) · bookmarked {today}

## Verbatim Tweet

> {text}

## Summary

{extracted.get("summary", "_(no summary)_")}

## What's New Here

{extracted.get("what_is_novel", "_(not specified)_")}

## Key Ideas

{ideas_md}

## Comparison

{comparison_md}

## Related Concepts

{concepts_md}

## Source

- Tweet: <{tweet_url}>
- Linked: {extracted.get("source_url", "_(none)_")}

## Related Pages

{related_links}
"""


def extract_all(tweets: list[dict], out_dir: Path, skip_existing: bool = True) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for t in tweets:
        bucket = (t.get("classification") or {}).get("bucket")
        if bucket != "knowledge":
            continue
        # Build full input, resolve URLs, fetch linked pages
        tweet_input = build_tweet_input(t)
        tweet_input = enrich_with_resolved_urls(tweet_input)
        user_prompt = format_tweet_for_prompt(tweet_input)

        content = call_deepseek(KNOWLEDGE_SPECIFIC_SYSTEM, user_prompt, temperature=0.2, max_tokens=2500)
        extracted = parse_json_response(content) if content else None
        if not extracted:
            print(f"[knowledge] no extraction for {t.get('id')}", flush=True)
            continue

        # Prefer a real external URL from the resolved list (e.g. GitHub repo).
        # The LLM often fills source_url with the tweet URL — override with the
        # first resolved non-twitter/non-t.co URL when one exists.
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
        if title == "(insufficient content)":
            print(f"[knowledge] skipping insufficient: {t.get('id')}", flush=True)
            continue
        slug = slugify(title) or f"bookmark-{t.get('id', 'unknown')}"
        path = out_dir / f"{slug}.md"
        # Dedup-on-ingest: a re-ingested source slugifies slightly differently
        # and used to create near-dup orphan clusters. Same tweet-id or high
        # title overlap → treat as the existing page (skip, or merge under --force).
        if not path.exists():
            dup = find_duplicate_existing(out_dir, slug, title, str(t.get("id", "")))
            if dup:
                if skip_existing:
                    print(f"[knowledge] near-dup of {dup}, skip: {slug}", flush=True)
                    continue
                print(f"[knowledge] near-dup of {dup} → merging into it", flush=True)
                slug = dup
                path = out_dir / f"{slug}.md"
        today = date.today().isoformat()
        
        # Merge the enriched input back into the tweet dict for rendering
        merged_tweet = {**t, "handle": tweet_input["handle"], "name": tweet_input["name"], "url": tweet_input["tweet_url"]}

        if path.exists():
            if skip_existing:
                print(f"[knowledge] exists, skip: {slug}", flush=True)
                continue
            
            print(f"[knowledge] exists, merging: {slug}", flush=True)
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
            content = call_deepseek(KNOWLEDGE_MERGE_SYSTEM, merge_prompt, temperature=0.2, max_tokens=2500)
            merged_extracted = parse_json_response(content) if content else None
            if not merged_extracted:
                print(f"[knowledge] merge failed for {slug}, keeping existing", flush=True)
                continue
                
            # Union tags
            existing_tags = existing_fm.get("tags", [])
            new_tags = []
            text_lower = (t.get("text", "") + " " + merged_extracted.get("summary", "")).lower()
            for tag in ["ai", "llm", "agents", "rag", "eval", "tooling", "design", "memory", "voice", "harness", "claude", "openai", "local"]:
                if tag in text_lower:
                    new_tags.append(tag)
            merged_tags = sorted(list(set(existing_tags + ["knowledge"] + new_tags)))
            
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
                render_merged_knowledge_md(
                    title=merged_extracted.get("title", title),
                    created=existing_fm.get("created", today),
                    updated=today,
                    tags=merged_tags,
                    sources=merged_sources,
                    score=merged_score,
                    confidence=existing_fm.get("confidence", "medium"),
                    media=media,
                    verbatim_block=verbatim_block,
                    summary=merged_extracted.get("summary", ""),
                    what_is_novel=merged_extracted.get("what_is_novel", ""),
                    key_ideas=merged_extracted.get("key_ideas", []),
                    comparison=merged_extracted.get("comparison", []),
                    related_concepts=merged_extracted.get("related_concepts", []),
                    source_block=source_block,
                    related_links=related_links
                )
            )
        else:
            path.write_text(render_knowledge_md(merged_tweet, extracted))
        written.append(path)
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="scored.json")
    ap.add_argument("--out-dir", required=True, help="xai/knowledge/")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    args = ap.parse_args()

    with open(args.inp) as f:
        tweets = json.load(f)

    written = extract_all(tweets, Path(args.out_dir), skip_existing=not args.force)
    print(f"[knowledge] wrote {len(written)} files", flush=True)
    for p in written[:10]:
        print(f"  {p}", flush=True)


if __name__ == "__main__":
    main()
