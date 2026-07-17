"""
draft_prd.py — Auto-draft a Product Requirements Document from a must_try item
================================================================================
Consumes:  xai/must_try/<slug>.md
Produces:  xai/docs/prds/<slug>-PRD.md

Token-efficient design:
- The must_try page already has Why/How/Success Criteria
- Heuristic extracts structured fields, no LLM call for those
- DeepSeek is called ONCE to write the "Problem" and "User Story" sections
  (the only creative synthesis needed)
- Falls back to template-only output if DeepSeek is unavailable

Usage:
    python3 draft_prd.py --slug run-2-bit-gemma-4-12b-gguf-locally-with-unsloth-studio
    python3 draft_prd.py --all        # process every approved must_try
    python3 draft_prd.py --top 3      # top N by score that have status: backlog
"""
import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
MUST_TRY = XAI / "must_try"
PRDS = XAI / "docs" / "prds"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))
from _extract_common import call_deepseek, parse_json_response
# Direct import so we can pick the tier. PRD synthesis benefits from Opus-level
# reasoning (problem framing + user-story quality matter here). Falls back to
# balanced -> fast automatically if the reasoning cap is hit or Opus is down.
from llm_router import call_llm


# ---------- Frontmatter helpers ----------

def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Split YAML frontmatter from body. Returns (fm_dict, body_str)."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    fm_text = text[4:end].strip()
    body = text[end + 4:].lstrip("\n")
    fm = {}
    for line in fm_text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, body


def section(text: str, heading: str) -> str:
    """Extract content under a markdown heading. Matches heading as prefix."""
    pattern = rf"^##\s+{re.escape(heading)}\b.*?$(.*?)(?=^##\s+|\Z)"
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""


def first_para(text: str) -> str:
    """Get the first non-empty paragraph from a block of text."""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if para and not para.startswith("-") and not para.startswith(">"):
            return para
    return ""


# ---------- Heuristic extraction (zero LLM cost) ----------

def extract_from_must_try(mt_text: str) -> dict:
    """Heuristic-pull structured fields from a must_try page."""
    fm, body = parse_frontmatter(mt_text)
    why = section(body, "Why")
    how = section(body, "How")
    success = section(body, "Success Criteria")
    mac_notes = section(body, "Mac Fit Notes")
    failure = section(body, "Failure Modes")
    title = fm.get("title", "Untitled")
    return {
        "title": title,
        "score": fm.get("score", "0"),
        "priority": fm.get("priority", "P2"),
        "time_estimate": fm.get("time_estimate", "?"),
        "mac_fit": fm.get("mac_fit", "?"),
        "tags": fm.get("tags", "[]"),
        "sources": fm.get("sources", "[]"),
        "why": why,
        "how": how,
        "success": success,
        "mac_notes": mac_notes,
        "failure": failure,
    }


# ---------- LLM synthesis (one short call) ----------

PRD_SYNTH_SYSTEM = """You are a product manager. Convert a "must try" item into a tight PRD opening: one Problem paragraph and one User Story. Do not invent details. Quote the source. Output JSON only."""


def synth_problem_user_story(extracted: dict) -> dict:
    """One DeepSeek call: Problem paragraph + User Story."""
    user = f"""Must-try item title: {extracted['title']}

WHY (from source):
{extracted['why'][:1500]}

HOW (from source):
{extracted['how'][:800]}

Produce JSON with exactly two keys:
- "problem": one paragraph (3-5 sentences) describing the user problem this addresses
- "user_story": one line in the form "As a <user>, I want to <action>, so that <outcome>."

Do not invent numbers, names, or claims. If information is missing, say so explicitly.
"""
    content = call_llm(
        "reasoning", PRD_SYNTH_SYSTEM, user,
        max_tokens=1000, temperature=0.1, timeout=60,
        fallback_tier="balanced",  # Sonnet 4.6 if Opus cap hit; V3.1 if that too
    )
    if not content:
        return {
            "problem": "_(DeepSeek synthesis unavailable — using source-only fallback.)_\n\n" + first_para(extracted["why"]),
            "user_story": "_(auto-generated from source)_",
        }
    parsed = parse_json_response(content) or {}
    return {
        "problem": parsed.get("problem", "").strip() or first_para(extracted["why"]),
        "user_story": parsed.get("user_story", "_(auto-generated)_").strip(),
    }


# ---------- PRD emission ----------

def render_prd(extracted: dict, synth: dict, slug: str) -> str:
    today = date.today().isoformat()

    def _clean_checkbox(line: str) -> str:
        """Strip leading '- [ ]' / '- [x]' / '-' from a list line."""
        s = line.strip()
        s = re.sub(r"^-\s*\[\s*[xX ]\s*\]\s*", "", s)
        s = re.sub(r"^-\s+", "", s)
        s = re.sub(r"^\[\s*[xX ]\s*\]\s*", "", s)
        return s.strip()

    def _checklist(block: str) -> str:
        return "\n".join(
            f"- [ ] {_clean_checkbox(line)}"
            for line in (block or "").splitlines()
            if line.strip().startswith(("-", "["))
        )

    # Build sections conditionally — omit a section entirely when there's no real
    # content (no "_(placeholder)_" filler).
    sections: list[str] = []
    sections.append(f"## Problem\n\n{synth['problem']}")
    sections.append(f"## User Story\n\n{synth['user_story']}")
    if extracted["why"]:
        sections.append(f"## Why (from source)\n\n{extracted['why']}")
    sections.append(
        "## Proposed Solution\n\n"
        f"A working prototype is scaffolded in `xai/implementation/{slug}/` "
        "(`install.sh`, `test.sh`, `run.sh`, `README.md`) so it can be tried with no setup."
    )
    success_checklist = _checklist(extracted["success"])
    if success_checklist:
        sections.append(f"## Acceptance Criteria\n\n{success_checklist}")
    how_checklist = _checklist(extracted["how"])
    if how_checklist:
        sections.append(f"## Implementation Steps\n\n{how_checklist}")
    if extracted["mac_notes"]:
        sections.append(f"## Mac Fit (M3 MacBook Pro 32GB)\n\n{extracted['mac_notes']}")
    if extracted["failure"]:
        sections.append(f"## Failure Modes\n\n{extracted['failure']}")
    sections.append(
        "## Out of Scope\n\n- Production hardening\n- Multi-machine orchestration\n- Cloud fallback paths"
    )

    # Related: link the must_try source page + each tag as its own wikilink.
    # Tags can arrive as a list, a string, or a list wrapping a stringified list —
    # flatten + strip brackets/quotes so we never emit "[[['a','b']]]".
    raw_tags = extracted["tags"]
    if not isinstance(raw_tags, (list, tuple)):
        raw_tags = [raw_tags]
    tags = []
    for chunk in raw_tags:
        for piece in re.split(r"[,\[\]]", str(chunk)):
            piece = piece.strip().strip("'\"")
            if piece:
                tags.append(piece)
    related = [f"- [[{slug}]] — must-try source"]
    related += [f"- [[{t}]]" for t in tags]
    sections.append("## Related\n\n" + "\n".join(related))

    body = "\n\n".join(sections)
    return f"""---
title: "PRD — {extracted['title']}"
slug: {slug}
created: {today}
updated: {today}
type: prd
status: draft
bucket: implementation
sources: {extracted['sources']}
score: {extracted['score']}
priority: {extracted['priority']}
time_estimate: {extracted['time_estimate']}
mac_fit: {extracted['mac_fit']}
confidence: medium
auto_generated: true
generator: draft_prd.py
---

# PRD — {extracted['title']}

> Source: {extracted['sources']} · priority {extracted['priority']} · score {extracted['score']} · mac_fit {extracted['mac_fit']}
> Auto-drafted on {today} by `xai/scripts/draft_prd.py`. Edit freely.

{body}
"""


# ---------- Orchestration ----------

def draft_one(slug: str, force: bool = False) -> Path | None:
    src = MUST_TRY / f"{slug}.md"
    if not src.exists():
        print(f"[draft_prd] must_try not found: {src}", file=sys.stderr)
        return None
    PRDS.mkdir(parents=True, exist_ok=True)
    dest = PRDS / f"{slug}-PRD.md"
    if dest.exists() and not force:
        print(f"[draft_prd] PRD already exists: {dest} (use --force to overwrite)", file=sys.stderr)
        return dest

    text = src.read_text()
    extracted = extract_from_must_try(text)
    if not extracted["why"]:
        print(f"[draft_prd] must_try missing 'Why' section: {src}", file=sys.stderr)
        return None

    print(f"[draft_prd] synth problem+user_story for {slug}…", file=sys.stderr)
    synth = synth_problem_user_story(extracted)

    md = render_prd(extracted, synth, slug)
    dest.write_text(md)
    print(f"[draft_prd] wrote {dest}", file=sys.stderr)
    _log_action("draft_prd", slug, [str(dest.relative_to(XAI))])
    return dest


def list_backlog(limit: int | None = None) -> list[str]:
    if not MUST_TRY.exists():
        return []
    slugs = []
    for p in sorted(MUST_TRY.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        text = p.read_text()
        if "status: backlog" in text or "status: approved" in text:
            slugs.append(p.stem)
            if limit and len(slugs) >= limit:
                break
    return slugs


def _log_action(action: str, subject: str, files: list[str]) -> None:
    from datetime import datetime
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"\n## [{ts}] {action} | {subject}\n"
    for f in files:
        entry += f"- {f}\n"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(entry)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="single must_try slug to draft PRD for")
    ap.add_argument("--all", action="store_true", help="draft PRD for all backlog must_try")
    ap.add_argument("--top", type=int, default=3, help="when --all, draft top N (default 3)")
    ap.add_argument("--force", action="store_true", help="overwrite existing PRD")
    args = ap.parse_args()

    if args.slug:
        draft_one(args.slug, force=args.force)
    elif args.all:
        slugs = list_backlog(limit=args.top)
        print(f"[draft_prd] drafting PRD for {len(slugs)} must_try items: {slugs}", file=sys.stderr)
        for s in slugs:
            draft_one(s, force=args.force)
    else:
        ap.print_help(sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
