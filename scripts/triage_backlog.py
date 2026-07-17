"""
triage_backlog.py — cheap pass over the unassessed bookmark backlog
===================================================================
Coverage gap: ~500 scored bookmarks, only ~50 ever assessed. Deep assessment
is an agentic call (minutes each) — it can't run on everything. This is the
two-stage fix:

  Stage 1 (this script, ONE fast-tier call): rank the unassessed backlog —
  "is this worth a deep project-fit assessment?" → knowledge/_triage.json queue.
  Stage 2 (--assess N, or daily cron): pop the top N queue items and run the
  full agentic assess_source.assess() on them. Dedup-by-source inside assess
  prevents re-judging anything already covered under another slug.

Module API:  triage(limit=60) -> dict
             assess_top(n=2) -> dict
CLI:         python3 triage_backlog.py [--limit 60] [--assess N] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
SCORED = XAI / "knowledge" / "_scored_bookmarks.json"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
TRIAGE = XAI / "knowledge" / "_triage.json"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _assessed_tweet_ids() -> set[str]:
    """Tweet ids already covered by an assessment (via the slug's source page)."""
    ids: set[str] = set()
    assessments = _read_json(ASSESSMENTS, {})
    for key, rec in assessments.items():
        link = ((rec.get("verdict") or {}).get("source_link") or "")
        ids.update(re.findall(r"/status/(\d+)", link))
        for bucket in ("must_try", "knowledge", "tasks", "implementation"):
            p = XAI / bucket / f"{key}.md"
            if p.exists():
                ids.update(re.findall(r"(?:tweet:|/status/)(\d+)",
                                      p.read_text(errors="ignore")[:600]))
    return ids


def _unassessed_candidates(limit: int) -> list[dict]:
    scored = _read_json(SCORED, [])
    done = _assessed_tweet_ids()
    triage = _read_json(TRIAGE, {})
    decided = set((triage.get("decided") or {}).keys())
    out = []
    for b in scored:
        bid = str(b.get("id") or "")
        if not bid or bid in done or bid in decided:
            continue
        score = b.get("score") or {}
        out.append({
            "id": bid,
            "text": (b.get("text") or "")[:220],
            "bucket": (b.get("classification") or {}).get("bucket", "?"),
            "relevance": score.get("relevance", 0),
            "mac_fit": score.get("mac_fit", 0),
            "total": score.get("total", 0),
        })
    out.sort(key=lambda x: -(x["relevance"] or 0))
    return out[:limit]


def triage(limit: int = 60, dry_run: bool = False) -> dict:
    """One fast-tier call ranks the unassessed backlog into a deep-assess queue."""
    cands = _unassessed_candidates(limit)
    if not cands:
        return {"ok": True, "queued": 0, "note": "backlog fully triaged"}
    if dry_run:
        return {"ok": True, "dry_run": True, "candidates": len(cands),
                "sample": cands[:5]}

    from llm_router import call_llm
    system = ("You triage a research backlog for ONE question per item: is this "
              "worth an expensive project-fit assessment against the owner's real "
              "the owner's registered projects (see projects/_registry.json)? "
              "Worth it = concrete tool/technique/skill the owner could apply. "
              "Not worth it = news, opinion, hype, pure model releases that don't "
              "fit a 32GB MacBook. Output ONLY a JSON array.")
    user = f"""Candidates (id, text, scores):
{json.dumps(cands, indent=1)}

Return a JSON array of ONLY the items worth deep assessment (expect roughly the
top 10-30%), best first:
[{{"id": "...", "priority": 1-100, "reason": "one short line"}}]
"""
    raw = call_llm("fast", system_prompt=system, user_prompt=user,
                   timeout=120, fallback_tier="balanced")
    m = re.search(r"\[.*\]", raw or "", re.DOTALL)
    if not m:
        return {"ok": False, "error": "triage LLM returned no JSON array"}
    try:
        picks = json.loads(m.group(0))
    except Exception as e:
        return {"ok": False, "error": f"triage JSON parse: {e}"}

    valid = {c["id"]: c for c in cands}
    picks = [p for p in picks if isinstance(p, dict) and str(p.get("id")) in valid]
    now = datetime.now().isoformat(timespec="seconds")

    data = _read_json(TRIAGE, {"queue": [], "decided": {}})
    queued_ids = {q["id"] for q in data["queue"]}
    for p in picks:
        pid = str(p["id"])
        data["decided"][pid] = {"decision": "assess", "at": now,
                                "reason": p.get("reason", "")}
        if pid not in queued_ids:
            data["queue"].append({"id": pid, "priority": int(p.get("priority", 50)),
                                  "reason": p.get("reason", ""),
                                  "text": valid[pid]["text"],
                                  "bucket": valid[pid]["bucket"]})
    for c in cands:
        if str(c["id"]) not in {str(p.get("id")) for p in picks}:
            data["decided"][c["id"]] = {"decision": "skip", "at": now}
    data["queue"].sort(key=lambda q: -q["priority"])
    TRIAGE.write_text(json.dumps(data, indent=2) + "\n")
    return {"ok": True, "reviewed": len(cands), "queued": len(picks),
            "queue_size": len(data["queue"])}


def assess_top(n: int = 2) -> dict:
    """Deep-assess the top N queued items via the full agentic pipeline."""
    data = _read_json(TRIAGE, {"queue": [], "decided": {}})
    queue = data.get("queue") or []
    if not queue:
        return {"ok": True, "assessed": 0, "note": "queue empty — run triage first"}

    scored = {str(b.get("id")): b for b in _read_json(SCORED, [])}
    from assess_source import assess
    from _extract_common import slugify

    done, results = [], []
    for item in queue[:n]:
        b = scored.get(item["id"])
        if not b:
            done.append(item["id"])
            continue
        source = {
            "slug": slugify((b.get("text") or "")[:70]) or f"bookmark-{item['id']}",
            "title": (b.get("text") or "")[:80],
            "url": b.get("url", ""),
            "text": b.get("text", ""),
            "tags": [],
            "bucket": (b.get("classification") or {}).get("bucket", "inbox"),
            "score": (b.get("score") or {}).get("total", 0),
        }
        try:
            r = assess(source)
            results.append({"id": item["id"], "slug": source["slug"],
                            "ok": r.get("ok"), "max_fit": r.get("max_fit_score"),
                            "reused_from": r.get("reused_from")})
        except Exception as e:
            results.append({"id": item["id"], "ok": False, "error": str(e)})
        done.append(item["id"])

    data["queue"] = [q for q in queue if q["id"] not in done]
    TRIAGE.write_text(json.dumps(data, indent=2) + "\n")
    try:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with LOG.open("a") as fh:
            fh.write(f"\n## [{stamp}] triage | Backlog deep-assess: {len(results)} item(s)\n"
                     + "\n".join(f"- {r.get('slug', r['id'])}: "
                                 f"{'fit ' + str(r.get('max_fit')) if r.get('ok') else 'FAILED'}"
                                 + (f" (reused {r['reused_from']})" if r.get("reused_from") else "")
                                 for r in results) + "\n")
    except Exception:
        pass
    return {"ok": True, "assessed": len(results), "results": results,
            "queue_remaining": len(data["queue"])}


def main() -> None:
    ap = argparse.ArgumentParser(description="Triage + deep-assess the bookmark backlog")
    ap.add_argument("--limit", type=int, default=60, help="max unassessed candidates per triage call")
    ap.add_argument("--assess", type=int, metavar="N", help="deep-assess top N queued items")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.assess:
        print(json.dumps(assess_top(args.assess), indent=2))
    else:
        print(json.dumps(triage(args.limit, dry_run=args.dry_run), indent=2))


if __name__ == "__main__":
    main()
