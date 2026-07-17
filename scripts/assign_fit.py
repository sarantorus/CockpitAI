"""
assign_fit.py — owner pins a bookmark to a project the assessment missed
========================================================================
The assessment judges fits from project profiles, but the owner is the
ground truth. When he sees a fit the system didn't (or scored too low to
offer Adopt), this adds an owner-assigned fit entry to the stored verdict so
the ENTIRE existing chain works unchanged: Adopt button → prepare_task
--project → adoption package → master prompt, all scoped to the chosen
project.

The override is also a learning signal: it appends an "owner-assigned" row
to the project's memory ledger (ADR-0002), which is injected into every
future assessment — repeated overrides teach the system the owner's actual
taste (and flag profile NON-GOALS that are too aggressive).

Zero LLM. If the source was never assessed at all, a minimal verdict is
synthesized from the source page so docs can still be prepared.

Module API:  assign(slug, project, intervention=..., note=...) -> dict
CLI:         python3 assign_fit.py --slug <slug> --project <name>
                 [--intervention upgrade-component] [--note "..."]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
REGISTRY = XAI / "projects" / "_registry.json"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))

# Mirrors VALID_INTERVENTIONS in assess_source.py / ADOPT_INTERVENTIONS in the UI.
ADOPT_INTERVENTIONS = (
    "upgrade-component", "integrate-tool", "add-validation", "add-skill",
    "add-agent", "add-subagent", "add-orchestrator", "introduce-loop",
    "try-experiment",
)
OWNER_FIT_SCORE = 75  # above task/adopt thresholds — the owner said so


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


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


def _minimal_verdict(slug: str) -> dict:
    """Synthesize a verdict shell from the source page for never-assessed items."""
    for bucket in ("must_try", "knowledge", "inbox"):
        page = XAI / bucket / f"{slug}.md"
        if page.exists():
            fm = _parse_frontmatter(page.read_text(errors="ignore"))
            return {
                "type": fm.get("type", "technique"),
                "subtype": "",
                "summary": fm.get("title", slug),
                "owner_relevance": 60,
                "source_link": fm.get("source_url") or "",
                "fits": [],
                "recommended": "owner-assigned without prior assessment",
            }
    return {"type": "technique", "subtype": "", "summary": slug,
            "owner_relevance": 60, "fits": [],
            "recommended": "owner-assigned without prior assessment"}


def assign(slug: str, project: str, intervention: str = "upgrade-component",
           note: str = "") -> dict:
    """Add (or update) an owner-assigned fit on the stored assessment."""
    slug = slug.removeprefix("task-").strip()
    project = (project or "").strip()
    if not slug or not project:
        return {"ok": False, "error": "missing slug or project"}
    if intervention not in ADOPT_INTERVENTIONS:
        return {"ok": False,
                "error": f"invalid intervention '{intervention}' (want one of {ADOPT_INTERVENTIONS})"}

    registry = _read_json(REGISTRY, {})
    projects = registry.get("projects") or registry or {}
    if project not in projects:
        return {"ok": False, "error": f"unknown project: {project} (not in projects/_registry.json)"}

    data = _read_json(ASSESSMENTS, {})
    rec = data.get(slug)
    if rec is None:
        rec = {"assessed_at": None, "candidates": [], "model": None,
               "verdict": _minimal_verdict(slug), "feedback": []}
        data[slug] = rec
    verdict = rec.setdefault("verdict", _minimal_verdict(slug))
    fits = verdict.setdefault("fits", [])

    why = "Owner-assigned from the cockpit" + (f": {note}" if note else "")
    entry = {
        "project": project,
        "fit_score": OWNER_FIT_SCORE,
        "intervention": intervention,
        "effort": "M",
        "why": why,
        "owner_assigned": True,
        "assigned_at": datetime.now().isoformat(timespec="seconds"),
    }
    # Replace an existing fit for the same project (owner verdict wins),
    # preserving the machine's original reasoning for reference.
    existing = next((f for f in fits if f.get("project") == project), None)
    if existing is not None:
        entry["machine_fit_score"] = existing.get("fit_score")
        entry["machine_why"] = existing.get("why")
        fits[fits.index(existing)] = entry
    else:
        fits.append(entry)
    _atomic_write(ASSESSMENTS, json.dumps(data, indent=2) + "\n")

    # Learning signal: the override goes on the project's memory ledger so
    # future assessments see "owner thinks this kind of idea fits here".
    try:
        from project_intel import append_memory
        append_memory(project, idea=slug, fit=OWNER_FIT_SCORE,
                      intervention=intervention, status="owner-assigned",
                      why=note or "owner pinned this fit; machine missed or under-scored it")
    except Exception as e:
        print(f"[assign] memory append skipped: {e}", file=sys.stderr)

    try:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with LOG.open("a") as fh:
            fh.write(f"\n## [{stamp}] assign | Owner pinned {slug} → {project}\n"
                     f"- Intervention: {intervention}; fit set to {OWNER_FIT_SCORE} (owner override)\n"
                     + (f"- Note: {note}\n" if note else ""))
    except Exception:
        pass

    return {"ok": True, "slug": slug, "project": project, "fit": entry}


def main() -> None:
    ap = argparse.ArgumentParser(description="Pin a bookmark to a project (owner override)")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--intervention", default="upgrade-component",
                    help=f"one of {ADOPT_INTERVENTIONS}")
    ap.add_argument("--note", default="")
    args = ap.parse_args()
    r = assign(args.slug, args.project, args.intervention, args.note)
    if r["ok"]:
        print(f"✓ {r['slug']} → {r['project']} ({r['fit']['intervention']}, fit {r['fit']['fit_score']})")
    else:
        print(f"✗ {r['error']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
