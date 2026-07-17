"""
weekly_digest.py — synthesize the owner's check-in history into a weekly digest
===============================================================================
Reads the last 7 days of check-in answers (checkins/_checkins.json), recent
adoption/skip feedback (_assessments.json), open tasks, and must_try movement,
then makes ONE balanced-tier LLM call to produce a digest:

  - week in review (what the owner shipped / pushed)
  - project pulse + recurring hurdles (patterns across answers)
  - what the feedback says about taste (adopted vs skipped)
  - recommended focus next week — names SPECIFIC open tasks/ideas with fits

Output: checkins/digest-<YYYY>-W<WW>.md (sidecar, not a wiki page).
All LLM traffic goes through llm_router (tier: balanced). See
tools/model_routing.md.

Module API:  build(force=False) -> {ok, path | error}
CLI:         python3 weekly_digest.py [--force]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
CHECKINS_DIR = XAI / "checkins"
LEDGER = CHECKINS_DIR / "_checkins.json"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
TASKS_JSON = XAI / "tasks" / "_tasks.json"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))
from llm_router import call_llm


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _week_answers(days: int = 7) -> list[dict]:
    ledger = _read_json(LEDGER, {})
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    out = [{"date": d, "answers": rec.get("answers", [])}
           for d, rec in sorted(ledger.items()) if d >= cutoff]
    return out


def _week_feedback(days: int = 7) -> list[dict]:
    assessments = _read_json(ASSESSMENTS, {})
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    out = []
    for slug, rec in assessments.items():
        for f in rec.get("feedback") or []:
            if (f.get("at") or "")[:10] >= cutoff:
                out.append({"slug": slug, "outcome": f.get("outcome"),
                            "project": f.get("project"), "note": f.get("note"),
                            "at": (f.get("at") or "")[:10]})
    out.sort(key=lambda x: x["at"])
    return out


def _open_tasks(limit: int = 8) -> list[dict]:
    tasks = _read_json(TASKS_JSON, {})
    rows = [{"slug": k, "project": v.get("top_project"),
             "intervention": v.get("intervention"),
             "relevance": v.get("owner_relevance", 0)}
            for k, v in tasks.items()
            if (v.get("status") or "open") in ("open", "prepared")]
    rows.sort(key=lambda x: -(x["relevance"] or 0))
    return rows[:limit]


def _digest_path() -> Path:
    y, w, _ = date.today().isocalendar()
    return CHECKINS_DIR / f"digest-{y}-W{w:02d}.md"


def build(force: bool = False) -> dict:
    """Write this ISO-week's digest. Returns {ok, path} or {ok: False, error}."""
    out_path = _digest_path()
    if out_path.exists() and not force:
        return {"ok": True, "path": str(out_path.relative_to(XAI)), "cached": True}

    answers = _week_answers()
    feedback = _week_feedback()
    tasks = _open_tasks()
    if not answers and not feedback:
        return {"ok": False,
                "error": "no check-in answers or feedback in the last 7 days — nothing to digest"}

    system = (
        "You are the analyst for a personal research loop (bookmarks → assess → "
        "adopt into projects). Write the owner's weekly digest from his own "
        "check-in answers and adoption feedback. Be concrete and personal — quote "
        "his answers, name slugs and projects, surface PATTERNS (recurring "
        "blockers, mood trend, neglected projects). No generic filler, no advice "
        "that ignores the data. Output ONLY markdown, no preamble."
    )
    user = f"""Data for the week ending {date.today().isoformat()}:

## Check-in answers (chronological)
{json.dumps(answers, indent=1)}

## Adoption feedback this week
{json.dumps(feedback, indent=1)}

## Open/prepared tasks (highest owner-relevance first)
{json.dumps(tasks, indent=1)}

Write exactly these sections:

# Weekly digest — {date.today().isoformat()}

## Week in review
3-5 sentences: what he pushed, shipped, and how the mood trended.

## Project pulse & hurdles
Per project mentioned in answers: one line of state + the recurring hurdle if any.

## What your choices say
2-4 sentences from the adopted/skipped/useful feedback — what kind of ideas are
earning their keep, what kind keep getting skipped.

## Focus next week
3 bullets max. Each names a SPECIFIC open task slug (from the list) or a concrete
follow-through on a blocker he mentioned, with one line of why-now.
"""
    text = call_llm("balanced", system_prompt=system, user_prompt=user,
                    timeout=120, fallback_tier="fast")
    if not text or not text.strip():
        return {"ok": False, "error": "LLM returned empty digest"}

    CHECKINS_DIR.mkdir(parents=True, exist_ok=True)
    body = text.strip() + "\n\n---\n_Generated from " \
        f"{sum(len(a['answers']) for a in answers)} answers across {len(answers)} check-in(s), " \
        f"{len(feedback)} feedback event(s). Source: checkins/_checkins.json_\n"
    out_path.write_text(body)

    try:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with LOG.open("a") as fh:
            fh.write(f"\n## [{stamp}] digest | Weekly check-in digest generated\n"
                     f"- Path: {out_path.relative_to(XAI)}\n"
                     f"- Inputs: {len(answers)} check-in day(s), {len(feedback)} feedback event(s)\n")
    except Exception:
        pass
    return {"ok": True, "path": str(out_path.relative_to(XAI)), "cached": False}


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate the weekly check-in digest")
    ap.add_argument("--force", action="store_true", help="regenerate even if this week's digest exists")
    args = ap.parse_args()
    r = build(force=args.force)
    if r["ok"]:
        print(f"✓ {r['path']}" + (" (cached)" if r.get("cached") else ""))
    else:
        print(f"✗ {r['error']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
