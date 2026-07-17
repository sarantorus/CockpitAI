#!/usr/bin/env python3
"""
adversarial_gate.py — adversarial review between drafting and scaffolding.

Adopted 2026-07-13 (fit 85, assessed twice: 2026-06-12 and 2026-07-13): before
auto_loop.py scaffolds an implementation and flips the must_try status to
in_progress, ONE reasoning-tier subagent call attacks the generated
PRD/design/plan against the source idea. If the review fails, the chain stops
for that slug and the issues are appended to the must_try page so the next
selection pass (and the owner) sees exactly why.

Failure policy: the gate FAILS OPEN on infrastructure errors (LLM down, JSON
parse failure) with a loud stderr note — a broken reviewer must not silently
freeze the whole loop — but FAILS CLOSED on a real "reject" verdict.

Standalone:
  python3 scripts/adversarial_gate.py --slug <slug> [--dry-run]
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(XAI / "scripts"))

from llm_router import call_llm  # noqa: E402

SYSTEM_PROMPT = """You are an adversarial reviewer for an autonomous research
pipeline. Your job is to REJECT weak work before it burns implementation
effort. Attack the generated PRD/design/plan against the source idea:

1. GROUNDING — does any doc claim capabilities the source never mentions?
2. ACCEPTANCE — are the acceptance criteria checkable, or vague slop?
3. EFFORT HONESTY — does the plan's scope match the claimed effort?
4. SAFETY — does anything require arbitrary shell execution or writes
   outside the sanctioned boundaries?
5. POINT — would shipping this plausibly improve the owner's research loop,
   or is it busywork?

Default to skepticism. A pass must be earned.

Reply with ONLY this JSON (no fences):
{"verdict": "pass" | "reject", "score": 0-100,
 "issues": ["<specific, actionable issue>", ...],
 "one_line": "<verdict rationale in one sentence>"}"""


def _read_trim(path: Path, cap: int = 3500) -> str:
    return path.read_text(errors="ignore")[:cap] if path.exists() else ""


def review(slug: str) -> dict:
    """Adversarially review the drafted artifacts for one slug."""
    src = _read_trim(XAI / "must_try" / f"{slug}.md")
    prd = _read_trim(XAI / "docs" / "prds" / f"{slug}-PRD.md")
    design = _read_trim(XAI / "docs" / "designs" / f"{slug}-DESIGN.md")
    plan = _read_trim(XAI / "docs" / "planning" / f"{slug}-IMPL.md")
    if not src:
        return {"verdict": "reject", "score": 0, "infra_ok": True,
                "issues": [f"must_try/{slug}.md missing — nothing to review"],
                "one_line": "no source page"}

    user = (f"## SOURCE IDEA (must_try/{slug}.md)\n{src}\n\n"
            f"## PRD\n{prd or '(missing)'}\n\n"
            f"## DESIGN\n{design or '(missing)'}\n\n"
            f"## PLAN\n{plan or '(missing)'}")
    raw = call_llm("reasoning", SYSTEM_PROMPT, user, max_tokens=800)
    if not raw:
        print("[gate] LLM unavailable — FAILING OPEN with warning", file=sys.stderr)
        return {"verdict": "pass", "score": -1, "infra_ok": False,
                "issues": ["gate LLM unavailable; unreviewed pass"],
                "one_line": "fail-open: reviewer offline"}
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        out = json.loads(m.group(0) if m else raw)
        out["infra_ok"] = True
        out.setdefault("issues", [])
        return out
    except Exception:
        print(f"[gate] unparseable verdict — FAILING OPEN: {raw[:200]}",
              file=sys.stderr)
        return {"verdict": "pass", "score": -1, "infra_ok": False,
                "issues": ["gate verdict unparseable; unreviewed pass"],
                "one_line": "fail-open: bad reviewer output"}


def record_rejection(slug: str, result: dict) -> None:
    """Append the review to the must_try page so selection + owner see it."""
    page = XAI / "must_try" / f"{slug}.md"
    if not page.exists():
        return
    stamp = datetime.now().strftime("%Y-%m-%d")
    issues = "\n".join(f"- {i}" for i in result.get("issues", [])) or "- (none listed)"
    page.write_text(page.read_text(errors="ignore").rstrip() + f"""

## Adversarial review — REJECTED {stamp}

> {result.get('one_line', '')} (score {result.get('score')})

{issues}

_Chain stopped before scaffold; fix the docs (or the idea) and rerun
`auto_loop.py --slug {slug} --force`._
""")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="adversarial doc review for one slug")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="review + print, never write the rejection section")
    args = ap.parse_args()
    res = review(args.slug)
    print(json.dumps(res, indent=2))
    if res.get("verdict") == "reject" and not args.dry_run:
        record_rejection(args.slug, res)
        print(f"[gate] rejection recorded on must_try/{args.slug}.md", file=sys.stderr)
