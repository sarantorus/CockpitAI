"""
rerank_backlog.py — re-rank the unadopted backlog against the owner's week
==========================================================================
ADR-0003 item 3: assessments score a bookmark ONCE, but the owner's focus
moves. This re-orders the existing open/prepared tasks against the freshest
owner state (check-in answers, ~/.xai_user_state.json focus/mood/avoid) and
each project's current_needs, and emits a "top picks for you now" list.

NO page mutations — output is a pure ranking artifact:
  tasks/_rerank.json   {generated_at, focus, items:[{slug, project, score, why_now}]}

One fast-tier LLM call (cheap, see tools/model_routing.md). If the call
fails or returns garbage, falls back to a zero-LLM local score
(fit + relevance + focus-keyword overlap) so the cockpit card never breaks.

Triggered from the cockpit right after a check-in is saved (the moment the
state is freshest) or via CLI / daily cron.

Module API:  rerank(top=5) -> {ok, items, source}
CLI:         python3 rerank_backlog.py [--top 5] [--local-only]
"""
from __future__ import annotations

import argparse
import json
import re
import os
import sys
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
TASKS_JSON = XAI / "tasks" / "_tasks.json"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
REGISTRY = XAI / "projects" / "_registry.json"
LEDGER = XAI / "checkins" / "_checkins.json"
OUT = XAI / "tasks" / "_rerank.json"

sys.path.insert(0, str(SCRIPTS))


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _owner_state() -> dict:
    """Freshest owner context: user-state file + the latest check-in answers."""
    state = _read_json(Path(os.environ.get("XAI_STATE") or (Path(__file__).resolve().parents[1] / ".xai_user_state.json")), {}) or {}
    ledger = _read_json(LEDGER, {})
    latest = max(ledger.keys(), default=None)
    answers = (ledger.get(latest) or {}).get("answers", []) if latest else []
    return {
        "focus": state.get("focus", ""),
        "mood": state.get("mood", ""),
        "avoid": state.get("avoid", []),
        "checkin_date": latest,
        "checkin": [{"q": a.get("question", a.get("id")), "a": a.get("answer")}
                    for a in answers],
    }


def _candidates() -> list[dict]:
    """Open/prepared tasks enriched with their best fit from the assessment."""
    tasks = _read_json(TASKS_JSON, {})
    assessments = _read_json(ASSESSMENTS, {})
    out = []
    for key, t in tasks.items():
        if (t.get("status") or "open") not in ("open", "prepared"):
            continue
        src = t.get("source_slug") or key.removeprefix("task-")
        verdict = (assessments.get(src) or {}).get("verdict") or {}
        fits = verdict.get("fits") or []
        top = max(fits, key=lambda f: f.get("fit_score", 0)) if fits else {}
        out.append({
            "slug": key,
            "project": t.get("top_project") or top.get("project"),
            "intervention": t.get("intervention") or top.get("intervention"),
            "relevance": int(t.get("owner_relevance") or 0),
            "fit": int(top.get("fit_score") or 0),
            "summary": (verdict.get("summary") or "")[:200],
            "why": (top.get("why") or "")[:160],
        })
    return out


def _project_needs() -> dict:
    reg = _read_json(REGISTRY, {})
    projects = reg.get("projects") or reg or {}
    return {name: {"purpose": p.get("purpose", ""),
                   "current_needs": p.get("current_needs", [])}
            for name, p in projects.items() if isinstance(p, dict)}


def _local_rank(cands: list[dict], state: dict, top: int) -> list[dict]:
    """Zero-LLM fallback: fit + relevance + focus/blocker keyword overlap."""
    words = set(re.findall(r"[a-z]{4,}", (state.get("focus", "") + " " +
                " ".join(c.get("a", "") for c in state.get("checkin", []))).lower()))
    avoid = [a.lower() for a in state.get("avoid", [])]
    ranked = []
    for c in cands:
        text = f"{c['slug']} {c['summary']} {c['why']}".lower()
        if any(a and a in text for a in avoid):
            continue
        overlap = sum(1 for w in words if w in text)
        score = c["fit"] * 0.5 + c["relevance"] * 0.4 + min(overlap, 10) * 3
        ranked.append({**c, "score": round(score, 1),
                       "why_now": "keyword overlap with your stated focus" if overlap
                                  else "highest standing fit/relevance"})
    ranked.sort(key=lambda x: -x["score"])
    return ranked[:top]


def _llm_rank(cands: list[dict], state: dict, needs: dict, top: int) -> list[dict] | None:
    from llm_router import call_llm
    system = ("You re-rank a personal research backlog against the owner's CURRENT "
              "week. Output ONLY a JSON array, no prose, no markdown fence.")
    user = f"""Owner state (freshest first):
{json.dumps(state, indent=1)}

Project current needs:
{json.dumps(needs, indent=1)}

Backlog candidates (slug, target project, standing scores):
{json.dumps(cands, indent=1)}

Pick the {top} candidates that would MOST help the owner THIS week — weight his
stated focus and blockers above standing scores; drop anything matching his avoid
list. Return a JSON array of exactly:
[{{"slug": "...", "project": "...", "score": 0-100, "why_now": "one specific line tying it to his week"}}]
"""
    raw = call_llm("fast", system_prompt=system, user_prompt=user,
                   timeout=90, fallback_tier="balanced")
    if not raw:
        return None
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if not m:
        return None
    try:
        items = json.loads(m.group(0))
    except Exception:
        return None
    valid_slugs = {c["slug"] for c in cands}
    items = [i for i in items if isinstance(i, dict) and i.get("slug") in valid_slugs]
    return items[:top] or None


def rerank(top: int = 5, local_only: bool = False) -> dict:
    cands = _candidates()
    if not cands:
        return {"ok": False, "error": "no open/prepared tasks to rank"}
    state = _owner_state()
    needs = _project_needs()

    items = None
    source = "local"
    if not local_only:
        try:
            items = _llm_rank(cands, state, needs, top)
            if items:
                source = "llm"
        except Exception as e:
            print(f"[rerank] llm path failed, falling back local: {e}", file=sys.stderr)
    if not items:
        items = _local_rank(cands, state, top)
    if not items:
        return {"ok": False, "error": "ranking produced no items"}

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "focus": state.get("focus", ""),
        "checkin_date": state.get("checkin_date"),
        "source": source,
        "items": items,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n")
    return {"ok": True, **payload}


def main() -> None:
    ap = argparse.ArgumentParser(description="Re-rank the open backlog against the owner's week")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--local-only", action="store_true", help="skip the LLM, pure local scoring")
    args = ap.parse_args()
    r = rerank(top=args.top, local_only=args.local_only)
    if not r["ok"]:
        print(f"✗ {r['error']}", file=sys.stderr)
        sys.exit(1)
    print(f"✓ tasks/_rerank.json ({r['source']}) — focus: {r['focus'] or '—'}")
    for i in r["items"]:
        print(f"  {i.get('score', '?'):>5} {i['slug']} → {i.get('project', '?')}: {i.get('why_now', '')}")


if __name__ == "__main__":
    main()
