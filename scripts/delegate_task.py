#!/usr/bin/env python3
"""
delegate_task.py — hand an adopted must_try task to the hermes agent.

xai orchestrates, hermes executes: assemble a build brief from the must_try
page + assessment verdict (+ PRD if one exists), run it through
`hermes -z` (one-shot, prints only the final response), and save the
transcript to docs/tasks/<slug>-HERMES-RESULT.md so the vault keeps the
paper trail.

OWNER-TRIGGERED ONLY (SAFETY.md): this script invokes another agent and must
never run inside auto_loop.py or the daily cron. Same carve-out pattern as
scripts/launch_project.py — prep + hand off on explicit owner action.

Zero xai-LLM calls (the LLM work happens inside hermes).

Usage:
  python3 scripts/delegate_task.py --slug <must_try-slug> [--dry-run]
  python3 scripts/delegate_task.py --slug <slug> --extra "owner answers: ..."
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parent.parent
HERMES = Path.home() / ".hermes" / "hermes-agent" / "venv" / "bin" / "python"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
RESULTS_DIR = XAI / "docs" / "tasks"
TIMEOUT = 600  # hermes one-shot can run tools; give it 10 minutes


def _read(path: Path) -> str | None:
    return path.read_text(errors="ignore") if path.exists() else None


def _find_assessment(slug: str) -> dict | None:
    if not ASSESSMENTS.exists():
        return None
    data = json.loads(ASSESSMENTS.read_text())
    if slug in data:
        return data[slug]
    # must_try slugs are prettified; fall back to matching the source id
    # embedded in the page frontmatter (sources: [tweet:<id>] etc.)
    page = _read(XAI / "must_try" / f"{slug}.md") or ""
    for key in data:
        if key and key in page:
            return data[key]
    return None


def build_brief(slug: str, extra: str | None) -> str:
    page = _read(XAI / "must_try" / f"{slug}.md")
    if page is None:
        sys.exit(f"[delegate] no must_try page for slug {slug!r}")
    assessment = _find_assessment(slug)
    prd = _read(XAI / "docs" / "prds" / f"{slug}-PRD.md")

    parts = [
        "You are the hermes agent receiving a delegated build task from the "
        "owner's xai research pipeline. Build it; report concisely what you "
        "created, where it lives, and how the owner runs it.",
        f"\n## Task page (must_try/{slug}.md)\n{page.strip()[:4000]}",
    ]
    if assessment:
        v = assessment.get("verdict") or {}
        parts.append("\n## Pipeline assessment\n"
                     f"- summary: {v.get('summary', '')}\n"
                     f"- recommended: {v.get('recommended', '')}\n"
                     f"- source: {v.get('source_link', '')}")
    if prd:
        parts.append(f"\n## PRD\n{prd.strip()[:4000]}")
    if extra:
        parts.append(f"\n## Owner constraints (verbatim)\n{extra.strip()}")
    parts.append("\n## Ground rules\n"
                 "- Work under ~/projects/ or your own workspace, NOT inside "
                 "~/hermes-agent/xai (that vault is the orchestrator's).\n"
                 "- Prefer local/offline tools; the owner machine is an M3 "
                 "MacBook Pro, 32 GB RAM.\n"
                 "- End with: WHAT SHIPPED / HOW TO RUN / OPEN QUESTIONS.")
    return "\n".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Delegate an adopted must_try task to the hermes agent")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--extra", help="extra owner constraints appended verbatim")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the brief, do not invoke hermes")
    args = ap.parse_args()

    brief = build_brief(args.slug, args.extra)
    if args.dry_run:
        print(brief)
        return

    print(f"[delegate] invoking hermes one-shot ({len(brief)} chars)…",
          file=sys.stderr)
    proc = subprocess.run(
        [str(HERMES), "-m", "hermes_cli.main", "-z", brief],
        capture_output=True, text=True, timeout=TIMEOUT,
    )
    result = proc.stdout.strip()
    if proc.returncode != 0 or not result:
        print(f"[delegate] hermes failed rc={proc.returncode}\n"
              f"{proc.stderr[-800:]}", file=sys.stderr)
        sys.exit(1)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"{args.slug}-HERMES-RESULT.md"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    out.write_text(
        f"---\ntitle: \"hermes delegation result: {args.slug}\"\n"
        f"type: task-package\ntask_slug: \"{args.slug}\"\n"
        f"created: \"{stamp[:10]}\"\n---\n\n"
        f"# Hermes result — {args.slug}\n\n_Delegated {stamp} via "
        f"`scripts/delegate_task.py` (owner-triggered)._\n\n{result}\n")
    print(f"[delegate] result saved: {out.relative_to(XAI)}")
    print(result)


if __name__ == "__main__":
    main()
