"""
checkin.py — owner check-in questionnaire (ADR-0003 items 1 + 2)
================================================================
The cockpit asks the owner a small set of daily questions — core state
(focus / mood / blockers / shipped / avoid), a pulse per active project,
follow-ups on recent adoptions, and a stale-backlog nudge. Answers persist
on disk so history survives server restarts and new sessions.

Storage (the durable part):
  checkins/_checkins.json      — ledger keyed by ISO date; the single source
                                 of truth for all answers ever given.

Bridges (existing learning surfaces, updated on record):
  ~/.xai_user_state.json       — morning_state schema (focus/mood/avoid);
                                 daily_process.py already consumes this.
  projects/<name>/memory.md    — project-pulse answers append a ledger row
                                 (ADR-0002 memory).
  _assessments.json feedback   — adoption follow-ups route through
                                 record_feedback (useful / not_useful).

Question generation is pure local heuristics — zero LLM tokens.

Module API:
  generate_questions() -> list[dict]
  record(answers)      -> dict        # answers = [{id, question, answer, ...}]
  history(days=14)     -> list[dict]
  streak()             -> int

CLI:
  python3 checkin.py --questions
  python3 checkin.py --history [--days 14]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
CHECKINS_DIR = XAI / "checkins"
LEDGER = CHECKINS_DIR / "_checkins.json"
REGISTRY = XAI / "projects" / "_registry.json"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
TASKS_JSON = XAI / "tasks" / "_tasks.json"
MUST_TRY = XAI / "must_try"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))

MOODS = ["explore", "build", "stuck", "done"]


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _load_ledger() -> dict:
    return _read_json(LEDGER, {})


def _save_ledger(data: dict) -> None:
    _atomic_write(LEDGER, json.dumps(data, indent=2) + "\n")


def _parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    fm: dict = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


# ── Question generation (local heuristics, no LLM) ────────────────────────────

def _active_projects(limit: int = 3) -> list[dict]:
    reg = _read_json(REGISTRY, {})
    projects = (reg.get("projects") or reg or {})
    if not isinstance(projects, dict):
        return []
    items = sorted(projects.values(),
                   key=lambda p: p.get("last_active") or "", reverse=True)
    return [p for p in items if p.get("name")][:limit]


def _pending_followups(window_days: int = 14, limit: int = 2) -> list[dict]:
    """Adopted tasks from the last window with no useful/not_useful verdict yet."""
    assessments = _read_json(ASSESSMENTS, {})
    cutoff = (date.today() - timedelta(days=window_days)).isoformat()
    out = []
    for slug, rec in assessments.items():
        fb = rec.get("feedback") or []
        adopted = [f for f in fb if f.get("outcome") == "adopted"]
        rated = any(f.get("outcome") in ("useful", "not_useful") for f in fb)
        if not adopted or rated:
            continue
        last = max(adopted, key=lambda f: f.get("at", ""))
        if (last.get("at") or "")[:10] >= cutoff:
            out.append({"slug": slug,
                        "project": last.get("project") or "",
                        "adopted_at": (last.get("at") or "")[:10]})
    out.sort(key=lambda x: x["adopted_at"])
    return out[:limit]


def _stale_backlog(limit: int = 1) -> list[dict]:
    """Oldest still-backlog must_try ideas — keep or let go."""
    items = []
    if MUST_TRY.exists():
        for p in sorted(MUST_TRY.glob("*.md")):
            fm = _parse_frontmatter(p.read_text(errors="ignore"))
            if (fm.get("status") or "").lower() == "backlog":
                items.append({"slug": p.stem,
                              "title": fm.get("title", p.stem),
                              "created": fm.get("created", "")})
    items.sort(key=lambda x: x["created"])
    return items[:limit]


def generate_questions() -> list[dict]:
    """Today's question set. Each: {id, topic, kind, question, [choices],
    [project], [slug]}. kind is "text" or "choice"."""
    qs: list[dict] = [
        {"id": "core_focus", "topic": "core", "kind": "text",
         "question": "What are you pushing this week? (one line — biases scoring + must-try promotion)"},
        {"id": "core_mood", "topic": "core", "kind": "choice", "choices": MOODS,
         "question": "What mode are you in today?"},
        {"id": "core_shipped", "topic": "core", "kind": "text",
         "question": "What did you ship or make progress on since the last check-in?"},
        {"id": "core_blockers", "topic": "core", "kind": "text",
         "question": "Anything blocking you or eating time right now?"},
        {"id": "core_avoid", "topic": "core", "kind": "text",
         "question": "Topics or handles to avoid surfacing for now? (comma-separated, blank = none)"},
    ]
    for p in _active_projects():
        name = p["name"]
        qs.append({"id": f"project_{name}", "topic": "project", "kind": "text",
                   "project": name,
                   "question": f"Pulse on {name} — what's going well, what's the hurdle?"})
    for f in _pending_followups():
        target = f" into {f['project']}" if f["project"] else ""
        qs.append({"id": f"followup_{f['slug']}", "topic": "followup",
                   "kind": "choice", "choices": ["useful", "not_useful", "too_early"],
                   "slug": f["slug"], "project": f["project"],
                   "question": f"You adopted “{f['slug']}”{target} on {f['adopted_at']} — did it actually help?"})
    for b in _stale_backlog():
        qs.append({"id": f"backlog_{b['slug']}", "topic": "backlog",
                   "kind": "choice", "choices": ["keep", "skip", "unsure"],
                   "slug": b["slug"],
                   "question": f"Oldest backlog idea: “{b['title']}” ({b['created']}). Still want to try it?"})
    return qs


# ── Recording + bridges ───────────────────────────────────────────────────────

def _bridge_user_state(by_id: dict) -> bool:
    """Map core answers onto ~/.xai_user_state.json (morning_state schema)."""
    focus = (by_id.get("core_focus") or {}).get("answer", "").strip()
    mood = (by_id.get("core_mood") or {}).get("answer", "").strip().lower()
    avoid_raw = (by_id.get("core_avoid") or {}).get("answer", "").strip()
    if not (focus or mood):
        return False
    try:
        from morning_state import save_state
        avoid = [a.strip() for a in re.split(r"[,;]", avoid_raw) if a.strip()] \
            if avoid_raw and avoid_raw.lower() not in ("none", "no", "-") else []
        save_state({
            "date": date.today().isoformat(),
            "focus": focus,
            "mood": mood if mood in MOODS else "build",
            "avoid": avoid,
            "raw_reply": "cockpit-checkin",
        })
        return True
    except Exception as e:
        print(f"[checkin] user-state bridge skipped: {e}", file=sys.stderr)
        return False


def _bridge_project_memory(answers: list[dict]) -> list[str]:
    touched = []
    try:
        from project_intel import append_memory
    except Exception as e:
        print(f"[checkin] memory bridge skipped: {e}", file=sys.stderr)
        return touched
    for a in answers:
        if a.get("topic") != "project" or not a.get("project"):
            continue
        text = (a.get("answer") or "").strip()
        if not text:
            continue
        try:
            append_memory(a["project"], idea="owner-checkin", fit="-",
                          intervention="checkin", status="pulse", why=text)
            touched.append(a["project"])
        except Exception as e:
            print(f"[checkin] memory append failed for {a['project']}: {e}",
                  file=sys.stderr)
    return touched


def _bridge_followups(answers: list[dict]) -> list[str]:
    recorded = []
    try:
        from record_feedback import record as record_fb
    except Exception as e:
        print(f"[checkin] feedback bridge skipped: {e}", file=sys.stderr)
        return recorded
    for a in answers:
        if a.get("topic") != "followup" or not a.get("slug"):
            continue
        outcome = (a.get("answer") or "").strip()
        if outcome not in ("useful", "not_useful"):
            continue  # too_early / blank → ask again another day
        try:
            r = record_fb(a["slug"], outcome,
                          note="cockpit check-in follow-up",
                          project=a.get("project") or None)
            if r.get("ok"):
                recorded.append(a["slug"])
        except Exception as e:
            print(f"[checkin] feedback record failed for {a['slug']}: {e}",
                  file=sys.stderr)
    return recorded


def _append_log(answered: int, bridges: dict) -> None:
    try:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        bits = [f"- Answers recorded: {answered} → checkins/_checkins.json"]
        if bridges.get("user_state"):
            bits.append("- User state updated (~/.xai_user_state.json) — biases daily pipeline")
        if bridges.get("projects"):
            bits.append(f"- Project memory updated: {', '.join(bridges['projects'])}")
        if bridges.get("feedback"):
            bits.append(f"- Adoption outcomes recorded: {', '.join(bridges['feedback'])}")
        with LOG.open("a") as fh:
            fh.write(f"\n## [{stamp}] checkin | Owner daily check-in\n" + "\n".join(bits) + "\n")
    except Exception as e:
        print(f"[checkin] log append failed: {e}", file=sys.stderr)


def record(answers: list[dict]) -> dict:
    """Persist today's answers + run bridges. answers items need at least
    {id, question, answer}; topic/project/slug are echoed from the question."""
    if not isinstance(answers, list):
        return {"ok": False, "error": "answers must be a list"}
    answers = [a for a in answers if isinstance(a, dict) and (a.get("answer") or "").strip()]
    if not answers:
        return {"ok": False, "error": "no non-empty answers"}

    today = date.today().isoformat()
    ledger = _load_ledger()
    day: dict = ledger.get(today) or {"answers": []}
    # Re-submitting replaces same-id answers instead of duplicating.
    keep = [a for a in day["answers"] if a.get("id") not in {x.get("id") for x in answers}]
    day["answers"] = keep + [
        {k: a.get(k) for k in ("id", "topic", "kind", "project", "slug", "question", "answer")
         if a.get(k) is not None}
        for a in answers
    ]
    day["recorded_at"] = datetime.now().isoformat(timespec="seconds")
    ledger[today] = day
    _save_ledger(ledger)

    by_id = {a.get("id"): a for a in answers}
    bridges = {
        "user_state": _bridge_user_state(by_id),
        "projects": _bridge_project_memory(answers),
        "feedback": _bridge_followups(answers),
    }
    _append_log(len(answers), bridges)
    return {"ok": True, "date": today, "answered": len(day["answers"]),
            "bridges": bridges, "streak": streak()}


# ── History / streak ──────────────────────────────────────────────────────────

def history(days: int = 14) -> list[dict]:
    """Most-recent-first list of {date, recorded_at, answers}."""
    ledger = _load_ledger()
    cutoff = (date.today() - timedelta(days=days)).isoformat()
    out = [{"date": d, **rec} for d, rec in ledger.items() if d >= cutoff]
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def streak() -> int:
    """Consecutive days (ending today or yesterday) with a recorded check-in."""
    ledger = _load_ledger()
    if not ledger:
        return 0
    d = date.today()
    if d.isoformat() not in ledger:
        d = d - timedelta(days=1)
    n = 0
    while d.isoformat() in ledger:
        n += 1
        d = d - timedelta(days=1)
    return n


def latest_digest() -> str | None:
    """Relative path of the newest weekly digest, or None."""
    if not CHECKINS_DIR.exists():
        return None
    digests = sorted(CHECKINS_DIR.glob("digest-*.md"))
    return str(digests[-1].relative_to(XAI)) if digests else None


# ── CLI ───────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Owner check-in questionnaire")
    ap.add_argument("--questions", action="store_true", help="print today's questions")
    ap.add_argument("--history", action="store_true", help="print recent answers")
    ap.add_argument("--days", type=int, default=14)
    args = ap.parse_args()
    if args.questions:
        print(json.dumps(generate_questions(), indent=2))
    elif args.history:
        print(json.dumps(history(args.days), indent=2))
    else:
        print(json.dumps({"streak": streak(), "latest_digest": latest_digest()}, indent=2))


if __name__ == "__main__":
    main()
