"""
extract_quiz.py — 3-stage auto-research agent that generates quizzes for wiki pages
==================================================================================

The "Quiz me" feature needs to produce a 25-question adaptive quiz (5 levels x
5 questions) for any article in the xAI vault. A quiz synthesized only from
the source article can be thin or redundant (especially for must_try pages
that are mostly step-by-step recipes). To enrich the quiz, this script
implements a 3-stage auto-research agent:

  Stage 1 — Concept extraction
    Fast tier (M3 / DeepSeek V4 Flash). Extracts 5-8 key concepts from the
    article. Concepts are noun phrases that are searchable on HN, GitHub,
    Hugging Face, and arXiv.

  Stage 2 — External sourcing (the "auto-research" piece)
    Cheap parallel fetches via the existing `ingest_trending.py` module. We
    query each concept as a free-text search across all 4 sources. Result is
    deduped (by URL) and capped at 10 items so the Stage 3 prompt stays
    inside Opus's sweet spot.

  Stage 3 — Quiz synthesis
    Reasoning tier (Claude Opus 4.x with Sonnet 4.6 fallback). Combines the
    article text + the external research + the concept graph and emits a
    5-level x 5-question JSON quiz per QUIZ_JSON_SCHEMA in quiz_prompt.py.

The result is cached at `knowledge/_quizzes/<slug>.json` so the cockpit UI
fetches a pre-built quiz instantly without re-running the agent.

CLI usage:
    python3 extract_quiz.py --page knowledge/trees-open-source-...md
    python3 extract_quiz.py --page knowledge/...md --force        # regenerate
    python3 extract_quiz.py --retroactive                         # all pages
    python3 extract_quiz.py --retroactive --limit 5               # cap for testing
    python3 extract_quiz.py --validate knowledge/_quizzes/foo.json  # schema check

The grader is a separate public function (`grade_free_text`) so the
cockpit's `/api/quiz/grade` endpoint can call it without going through
the full pipeline.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

# Env loading (same pattern as the rest of xai/)
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

# Make sibling scripts importable
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import quiz_prompt
from llm_router import call_llm
from _extract_common import parse_json_response

XAI = HERE.parent
QUIZ_DIR = XAI / "knowledge" / "_quizzes"


# ─────────────────────────────────────────────────────────────────────
# Stage 1 — Concept extraction
# ─────────────────────────────────────────────────────────────────────

def extract_concepts(article_text: str, page_title: str) -> list[dict]:
    """Pull 5-8 searchable concepts from the article via the fast tier.

    Returns a list of {"id": "c1", "name": "...", "description": "..."}.
    Returns [] on LLM failure (caller should fall back to a heuristic).
    """
    user_prompt = (
        f"ARTICLE TITLE: {page_title}\n\n"
        f"ARTICLE TEXT (truncated to 8k chars):\n---\n"
        f"{article_text[:8000]}\n---\n\n"
        f"Extract 5-8 key concepts. Output JSON only."
    )
    content = call_llm(
        "fast",
        quiz_prompt.CONCEPT_EXTRACTION_SYSTEM,
        user_prompt,
        max_tokens=1500,
        temperature=0.2,
        timeout=60,
        fallback_tier="balanced",
        response_format={"type": "json_object"},
    )
    if content is None:
        return []
    data = parse_json_response(content) or {}
    concepts = data.get("concepts") or []
    # Re-key ids to be 1-indexed ("c1", "c2", ...) and ensure each is a dict
    out = []
    for i, c in enumerate(concepts[:8], 1):
        if isinstance(c, str):
            out.append({"id": f"c{i}", "name": c, "description": ""})
        elif isinstance(c, dict):
            out.append({
                "id": c.get("id") or f"c{i}",
                "name": c.get("name") or c.get("concept") or str(c),
                "description": c.get("description", ""),
            })
    return out


def _fallback_concepts_from_text(article_text: str) -> list[dict]:
    """Heuristic fallback when Stage 1 LLM is unavailable.

    Pick capitalized noun phrases from the first ~3k chars. Ugly but safe —
    Stage 2 will fail silently if the concepts are bad, and Stage 3 will
    still produce a quiz from the article alone.
    """
    seen = set()
    out: list[dict] = []
    # Match Title Case tokens 1-4 words
    pat = re.compile(r"\b([A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+){0,3})\b")
    for m in pat.finditer(article_text[:3000]):
        phrase = m.group(1).strip()
        if phrase in seen or len(phrase) < 4:
            continue
        seen.add(phrase)
        out.append({"id": f"c{len(out)+1}", "name": phrase, "description": "heuristic"})
        if len(out) >= 6:
            break
    return out


# ─────────────────────────────────────────────────────────────────────
# Stage 2 — External sourcing
# ─────────────────────────────────────────────────────────────────────

def _search_one_source(
    fetcher_name: str,
    fetcher_fn,
    query: str,
    max_per_query: int = 3,
) -> list[dict]:
    """Run a single fetcher with a query string. Returns 0+ items.

    The trending fetchers are designed to fetch the front page of each source,
    not search by query. So this is a "best-effort" search: we wrap the
    fetcher's output through a simple substring filter, which is good enough
    for HN titles and arXiv abstracts. For more rigorous search we'd need
    the source-specific search APIs (HN Algolia, GitHub REST, etc.) — that's
    out of scope for v1.
    """
    try:
        items = fetcher_fn(max_results=20)
    except Exception as e:
        print(f"  [quiz stage2] {fetcher_name} failed: {e}", file=sys.stderr)
        return []
    if not items:
        return []
    query_lower = query.lower()
    hits: list[dict] = []
    for it in items:
        text = (it.get("text") or "").lower()
        # The text is "<title> <url>"; URL noise (http, t.co, etc.) is fine to
        # match against because query words rarely appear there.
        if query_lower in text or any(w in text for w in query_lower.split() if len(w) > 3):
            hits.append(it)
        if len(hits) >= max_per_query:
            break
    return hits


def fetch_external_for_concepts(concepts: list[dict]) -> list[dict]:
    """For each concept, run cheap parallel-ish searches across HN/GH/HF/arXiv.

    Returns a deduped list of dicts, each with:
      - title
      - url
      - source_type (one of the trending sources)
      - summary (best-effort: the fetcher's `text` minus the URL noise)
      - concept_id (the c1/c2/... it matched)
    """
    if not concepts:
        return []
    # Lazy import: keeps the cost off the import path
    try:
        from ingest_trending import (
            fetch_hn_trending, fetch_github_trending,
            fetch_hf_trending, fetch_arxiv_trending,
        )
        fetchers = [
            ("hackernews",  fetch_hn_trending),
            ("github",      fetch_github_trending),
            ("huggingface", fetch_hf_trending),
            ("arxiv",       fetch_arxiv_trending),
        ]
    except Exception as e:
        print(f"  [quiz stage2] ingest_trending import failed: {e}", file=sys.stderr)
        return []

    out: list[dict] = []
    seen_urls: set[str] = set()
    # Cap at 3 concepts to keep the total Stage 3 prompt under 20k chars.
    for concept in concepts[:3]:
        query = concept["name"]
        for source_name, fetcher in fetchers:
            hits = _search_one_source(source_name, fetcher, query, max_per_query=2)
            for h in hits:
                url = h.get("url") or ""
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                # Reconstruct a clean title from the normalized `text` field
                # (which is "<title> <url>")
                raw_text = (h.get("text") or "").strip()
                title = raw_text.rsplit(url, 1)[0].strip() or h.get("handle", "untitled")
                out.append({
                    "title":       title,
                    "url":         url,
                    "source_type": source_name,
                    "summary":     h.get("text", ""),
                    "concept_id":  concept.get("id"),
                })
    return out[:10]  # hard cap so Stage 3 prompt stays small


# ─────────────────────────────────────────────────────────────────────
# Stage 3 — Quiz synthesis
# ─────────────────────────────────────────────────────────────────────

def generate_quiz(
    page_path: Path,
    *,
    force: bool = False,
    max_concepts: int = 3,
    max_external: int = 10,
) -> dict | None:
    """Top-level entry point. Loads the page, runs the 3 stages, caches the result.

    Returns the quiz dict on success, or None on hard failure. Writes to
    `knowledge/_quizzes/<stem>.json` and writes a `.FAILED` marker if any
    stage errored so the user gets a clear signal in the UI.
    """
    QUIZ_DIR.mkdir(parents=True, exist_ok=True)
    stem = page_path.stem
    out_path = QUIZ_DIR / f"{stem}.json"
    fail_marker = QUIZ_DIR / f"{stem}.FAILED"

    if out_path.exists() and not force:
        return json.loads(out_path.read_text())

    # Load the page (frontmatter + body)
    try:
        from _extract_common import parse_markdown_note
        fm, body = parse_markdown_note(page_path)
    except Exception as e:
        print(f"  [quiz] parse failed for {page_path.name}: {e}", file=sys.stderr)
        return None

    title = fm.get("title") or stem.replace("-", " ").title()
    article_text = body

    # Stage 1: concepts
    print(f"  [quiz 1/3] extracting concepts from {stem}…", file=sys.stderr)
    concepts = extract_concepts(article_text, title)
    if not concepts:
        print("  [quiz 1/3] LLM extraction failed; falling back to heuristic", file=sys.stderr)
        concepts = _fallback_concepts_from_text(article_text)
    if not concepts:
        concepts = [{"id": "c1", "name": title, "description": "article subject"}]

    # Stage 2: external research
    print(f"  [quiz 2/3] sourcing external research for {len(concepts[:max_concepts])} concept(s)…", file=sys.stderr)
    external = fetch_external_for_concepts(concepts[:max_concepts])
    if external:
        # Trim per the caller's cap
        external = external[:max_external]
    print(f"    → {len(external)} external items", file=sys.stderr)

    # Stage 3: synthesize
    print(f"  [quiz 3/3] synthesizing quiz (reasoning tier)…", file=sys.stderr)
    user_prompt = quiz_prompt.build_quiz_user_prompt(
        article_text=article_text,
        external_research=external,
        page_title=title,
        page_url=None,
    )
    content = call_llm(
        "reasoning",
        quiz_prompt.QUIZ_SYSTEM_PROMPT,
        user_prompt,
        max_tokens=8000,
        temperature=0.4,
        timeout=180,
        fallback_tier="balanced",  # if reasoning cap hit or Opus down, use V3.1
        response_format={"type": "json_object"},
    )
    if content is None:
        # Mark failure so the UI shows a clear "couldn't generate" state
        fail_marker.write_text("stage3 LLM call failed\n")
        print(f"  [quiz 3/3] FAILED — see {fail_marker.relative_to(XAI)}", file=sys.stderr)
        return None

    quiz = parse_json_response(content)
    if quiz is None:
        fail_marker.write_text("stage3 JSON parse failed\n")
        print(f"  [quiz 3/3] FAILED — see {fail_marker.relative_to(XAI)}", file=sys.stderr)
        return None

    # Stamp the meta fields the cockpit UI depends on
    quiz["_meta"] = {
        "slug":              stem,
        "title":             title,
        "generated_at":      time.strftime("%Y-%m-%dT%H:%M:%S"),
        "prompt_version":    quiz_prompt.QUIZ_PROMPT_VERSION,
        "concept_count":     len(concepts),
        "external_count":    len(external),
        "total_questions":   sum(len(lvl.get("questions", [])) for lvl in quiz.get("levels", [])),
    }
    quiz.setdefault("concept_graph", concepts)
    quiz.setdefault("external_sources", [
        {"title": e["title"], "url": e["url"], "source_type": e["source_type"],
         "used_for": f"enriches concept {e.get('concept_id', '?')}"}
        for e in external
    ])

    # Validate before persisting
    errors = validate_quiz(quiz)
    if errors:
        print(f"  [quiz 3/3] validation issues: {errors}", file=sys.stderr)
        # Persist anyway — the UI can still render a partial quiz, and the
        # errors are useful debugging. Don't fail the whole run.

    out_path.write_text(json.dumps(quiz, indent=2) + "\n")
    if fail_marker.exists():
        fail_marker.unlink()
    print(f"  [quiz] wrote {out_path.relative_to(XAI)} "
          f"({quiz['_meta']['total_questions']} questions)", file=sys.stderr)
    return quiz


# ─────────────────────────────────────────────────────────────────────
# Validation
# ─────────────────────────────────────────────────────────────────────

def validate_quiz(quiz: dict) -> list[str]:
    """Return a list of human-readable issues with the quiz structure.

    Used by `extract_quiz.py --validate` and by `generate_quiz` itself.
    Tolerates missing fields (logs the issue) but doesn't raise.
    """
    issues: list[str] = []
    if not isinstance(quiz.get("levels"), list) or not quiz["levels"]:
        issues.append("no levels")
        return issues
    for lvl in quiz["levels"]:
        label = lvl.get("label", "?")
        qs = lvl.get("questions", [])
        if not qs:
            issues.append(f"level {label}: no questions")
            continue
        mc_count = sum(1 for q in qs if q.get("type") == "multiple_choice_single")
        ft_count = sum(1 for q in qs if q.get("type") == "free_text")
        if mc_count + ft_count != len(qs):
            issues.append(f"level {label}: {len(qs) - mc_count - ft_count} unknown-type questions")
        for q in qs:
            if q.get("type") == "multiple_choice_single":
                if not isinstance(q.get("options"), list) or len(q["options"]) < 2:
                    issues.append(f"{q.get('id', '?')}: MC needs >=2 options")
                if not isinstance(q.get("correct"), int) or not (0 <= q["correct"] < len(q.get("options", []))):
                    issues.append(f"{q.get('id', '?')}: MC correct index out of range")
            elif q.get("type") == "free_text":
                if not q.get("model_answer"):
                    issues.append(f"{q.get('id', '?')}: free_text missing model_answer")
    return issues


# ─────────────────────────────────────────────────────────────────────
# Grader (called by ui/app.py's /api/quiz/grade endpoint)
# ─────────────────────────────────────────────────────────────────────

def grade_free_text(
    question: str,
    rubric: str,
    model_answer: str,
    learner_answer: str,
) -> dict | None:
    """Grade a free-text submission. Returns {verdict, score, feedback} or None.

    Uses the fast tier (M3) — free, and good enough for short-answer grading.
    Falls back to balanced on hard failure.
    """
    user_prompt = (
        f"QUESTION:\n{question}\n\n"
        f"RUBRIC:\n{rubric}\n\n"
        f"MODEL ANSWER:\n{model_answer}\n\n"
        f"LEARNER ANSWER:\n{learner_answer}"
    )
    content = call_llm(
        "fast",
        quiz_prompt.QUIZ_GRADER_SYSTEM,
        user_prompt,
        max_tokens=400,
        temperature=0.2,
        timeout=30,
        fallback_tier="balanced",
        response_format={"type": "json_object"},
    )
    if content is None:
        return None
    data = parse_json_response(content) or {}
    verdict = data.get("verdict", "incorrect")
    if verdict not in ("correct", "partial", "incorrect"):
        verdict = "incorrect"
    try:
        score = float(data.get("score", 0.0))
    except (TypeError, ValueError):
        score = 0.0
    return {
        "verdict":  verdict,
        "score":    max(0.0, min(1.0, score)),
        "feedback": str(data.get("feedback", "")),
    }


# ─────────────────────────────────────────────────────────────────────
# Wiki page discovery
# ─────────────────────────────────────────────────────────────────────

def collect_wiki_pages(sub: str | None = None) -> list[Path]:
    """All knowledge / must_try / implementation pages, or a single sub."""
    pages: list[Path] = []
    subs = [sub] if sub else ["knowledge", "must_try", "implementation"]
    for s in subs:
        d = XAI / s
        if d.exists():
            pages.extend(sorted(d.glob("*.md")))
    return pages


# ─────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description="Generate or validate quizzes for wiki pages.")
    ap.add_argument("--page", help="path to a single .md page (relative to xai/)")
    ap.add_argument("--force", action="store_true", help="regenerate even if cached")
    ap.add_argument("--retroactive", action="store_true", help="process all wiki pages")
    ap.add_argument("--limit", type=int, default=0, help="cap on pages processed (0 = no cap)")
    ap.add_argument("--validate", help="validate a quiz JSON file and exit")
    ap.add_argument("--max-concepts", type=int, default=3, help="concepts to use for external search")
    ap.add_argument("--max-external", type=int, default=10, help="cap on external items")
    args = ap.parse_args()

    if args.validate:
        path = Path(args.validate)
        if not path.exists():
            print(f"[quiz] no such file: {path}", file=sys.stderr)
            return 1
        quiz = json.loads(path.read_text())
        issues = validate_quiz(quiz)
        if issues:
            print(f"[quiz] ISSUES in {path.name}:")
            for i in issues:
                print(f"  - {i}")
            return 1
        print(f"[quiz] {path.name} is valid (questions: {sum(len(l.get('questions', [])) for l in quiz.get('levels', []))})")
        return 0

    if not args.page and not args.retroactive:
        ap.error("must pass --page or --retroactive")

    if args.page:
        path = XAI / args.page
        if not path.exists():
            print(f"[quiz] no such page: {path}", file=sys.stderr)
            return 1
        result = generate_quiz(
            path, force=args.force,
            max_concepts=args.max_concepts, max_external=args.max_external,
        )
        if result is None:
            return 1
        meta = result.get("_meta", {})
        print(f"[quiz] {path.name}: {meta.get('total_questions', '?')} questions, "
              f"{meta.get('external_count', 0)} external sources")
        return 0

    # Retroactive
    pages = collect_wiki_pages()
    if args.limit:
        pages = pages[:args.limit]
    print(f"[quiz] processing {len(pages)} page(s)…", file=sys.stderr)
    n_ok = 0
    n_skip = 0
    n_fail = 0
    for i, p in enumerate(pages, 1):
        stem = p.stem
        out = QUIZ_DIR / f"{stem}.json"
        if out.exists() and not args.force:
            n_skip += 1
            continue
        print(f"[{i}/{len(pages)}] {p.name}…", file=sys.stderr)
        try:
            r = generate_quiz(
                p, force=args.force,
                max_concepts=args.max_concepts, max_external=args.max_external,
            )
            if r is not None:
                n_ok += 1
            else:
                n_fail += 1
        except Exception as e:
            n_fail += 1
            print(f"  [quiz] exception: {e}", file=sys.stderr)
    print(f"[quiz] done. ok={n_ok} skipped={n_skip} failed={n_fail}", file=sys.stderr)
    return 0 if n_fail == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
