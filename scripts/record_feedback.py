"""
record_feedback.py — Capture owner outcomes so assessments learn (Phase 5)
===========================================================================
When the owner adopts / skips / rates a task, record it onto the source's
assessment record + mirror onto the task index, then rebuild the leaderboard.
Recent outcomes get injected back into future assess_source / prepare_task
prompts (via `_extract_common.recent_feedback_block`) so verdicts learn taste.
No ML — JSON history + prompt injection only. SAFETY.md intact (no shell).

Module API:  record(slug, outcome, note=None, project=None) -> {ok, ...}
CLI:         python3 record_feedback.py --slug <s> --outcome <o> [--note ..] [--project ..]
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
TASKS_JSON = XAI / "tasks" / "_tasks.json"
TASKS_DIR = XAI / "tasks"
LOG = XAI / "log.md"

VALID = {"adopted", "skipped", "useful", "not_useful"}


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _norm_slug(slug: str) -> str:
    return slug[5:] if slug.startswith("task-") else slug


def _flip_task_status(slug: str, status: str) -> None:
    """Set tasks/task-<slug>.md frontmatter status (adopted/skipped only)."""
    page = TASKS_DIR / f"task-{slug}.md"
    if not page.exists():
        page = TASKS_DIR / f"{slug}.md"
    if not page.exists():
        return
    text = page.read_text()
    if not text.startswith("---"):
        return
    end = text.find("\n---", 4)
    if end < 0:
        return
    block, rest = text[:end], text[end:]
    if re.search(r"^status\s*:", block, re.MULTILINE):
        block = re.sub(r"^status\s*:.*$", f"status: {status}", block, count=1, flags=re.MULTILINE)
    else:
        block = block.rstrip() + f"\nstatus: {status}"
    page.write_text(block + rest)


def _mirror_task_index(slug: str, outcome: str, at: str) -> None:
    if not TASKS_JSON.exists():
        return
    try:
        data = json.loads(TASKS_JSON.read_text())
    except Exception:
        return
    key = f"task-{slug}"
    if key in data:
        data[key]["feedback_outcome"] = outcome
        data[key]["feedback_at"] = at
        _atomic_write(TASKS_JSON, json.dumps(data, indent=2) + "\n")


def _append_log(slug: str, outcome: str, project: str) -> None:
    try:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        line = f"\n## [{ts}] feedback | {slug}\n- outcome: {outcome}{' → ' + project if project else ''}\n"
        with LOG.open("a") as f:
            f.write(line)
    except Exception:
        pass


def record(slug: str, outcome: str, note: str | None = None, project: str | None = None) -> dict:
    if outcome not in VALID:
        return {"ok": False, "error": f"invalid outcome '{outcome}' (want one of {sorted(VALID)})"}
    if not ASSESSMENTS.exists():
        return {"ok": False, "error": "no _assessments.json"}
    try:
        data = json.loads(ASSESSMENTS.read_text())
    except Exception as e:
        return {"ok": False, "error": f"parse _assessments.json: {e}"}

    key = _norm_slug(slug)
    if key not in data:
        return {"ok": False, "error": f"unknown slug: {key}"}

    at = datetime.now().isoformat(timespec="seconds")
    entry = {"outcome": outcome, "note": note, "project": project, "at": at}
    data[key].setdefault("feedback", []).append(entry)
    try:
        _atomic_write(ASSESSMENTS, json.dumps(data, indent=2) + "\n")
    except Exception as e:
        return {"ok": False, "error": f"write _assessments.json: {e}"}

    # mirror + status + log (best-effort)
    _mirror_task_index(key, outcome, at)
    if outcome in ("adopted", "skipped"):
        _flip_task_status(key, outcome)
    _append_log(key, outcome, project or "")

    # Append the outcome to the project's memory ledger (ADR-0002) so future
    # assessments stop re-suggesting skipped ideas and bias toward adopted ones.
    if project:
        try:
            sys.path.insert(0, str(SCRIPTS))
            from project_intel import append_memory
            src = key[5:] if key.startswith("task-") else key
            append_memory(project, idea=src, fit="—", intervention="—",
                          status=outcome, why=(note or ""))
        except Exception:
            pass

    # rebuild leaderboard (best-effort; never lose the feedback write)
    try:
        sys.path.insert(0, str(SCRIPTS))
        import build_leaderboard
        build_leaderboard.build()
    except Exception:
        pass

    return {"ok": True, "slug": key, "outcome": outcome, "feedback": entry}


def main() -> None:
    ap = argparse.ArgumentParser(description="Record owner feedback on an assessed task")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--outcome", required=True, help="adopted|skipped|useful|not_useful")
    ap.add_argument("--note")
    ap.add_argument("--project")
    args = ap.parse_args()
    r = record(args.slug, args.outcome, args.note, args.project)
    print(json.dumps(r, indent=2))
    if not r.get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    main()
