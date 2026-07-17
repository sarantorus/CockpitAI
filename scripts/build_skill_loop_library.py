"""
build_skill_loop_library.py — Derive a reusable skills/ + loops/ library from assessments
==========================================================================================
The assessment layer already types every high-signal source. This turns the ones typed
`skill` / `workflow` into reusable manifests the project launcher can seed into a new
repo's `.claude/skills/` and `loops/`. The library compounds: every nightly assessment
that lands a skill/workflow verdict grows it.

Reads:   knowledge/_assessments.json
Writes:  skills/<slug>/SKILL.md   (one per type=skill verdict)
         loops/<slug>.md          (one per type=workflow verdict)
         skills/_index.json, loops/_index.json  (keyword index for matching)

Idempotent — re-run any time. Never deletes; refreshes manifests in place.

Usage:
    python3 build_skill_loop_library.py            # rebuild from assessments
    python3 build_skill_loop_library.py --summary  # just print counts
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
SKILLS = XAI / "skills"
LOOPS = XAI / "loops"

_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "into", "via", "your", "you",
    "are", "was", "has", "have", "any", "one", "use", "uses", "using", "can", "all",
    "new", "out", "its", "let", "lets", "letting", "run", "runs", "running", "app",
    "built", "build", "open", "source", "tool", "tools", "skill", "skills", "agent",
    "agents", "code", "coding", "claude", "based", "each", "when", "before", "after",
    "over", "under", "across", "they", "them", "their", "what", "which", "while",
}


def keywords(*parts: str, limit: int = 12) -> list[str]:
    """Topic tokens from title/subtype/summary — used for launcher matching."""
    text = " ".join(p or "" for p in parts).lower()
    toks = re.findall(r"[a-z][a-z0-9\-]{3,}", text)
    seen: list[str] = []
    for t in toks:
        if t in _STOP or t in seen:
            continue
        seen.append(t)
        if len(seen) >= limit:
            break
    return seen


def _short_name(subtype: str, slug: str) -> str:
    base = subtype or slug.replace("-", " ")
    base = re.split(r"[(:,]", base)[0].strip()
    return base[:60] or slug


def _yaml_list(items: list[str]) -> str:
    return "[" + ", ".join(items) + "]"


def render_skill(slug: str, vd: dict) -> str:
    name = _short_name(vd.get("subtype", ""), slug)
    kws = keywords(name, vd.get("subtype", ""), vd.get("summary", ""))
    fits = [f.get("project", "") for f in vd.get("fits", []) if f.get("project")]
    src = vd.get("source_link", "") or vd.get("source", {}).get("url", "")
    return f"""---
name: "{name}"
type: skill
source_slug: "{slug}"
source: "{src}"
keywords: {_yaml_list(kws)}
fits: {_yaml_list(fits)}
owner_relevance: {vd.get("owner_relevance", 0)}
generated: {date.today().isoformat()}
---
# {name}

## What it is
{vd.get("summary", "").strip()}

## When to use it
{(vd.get("recommended") or vd.get("recommended_action") or "Adopt when a project needs this capability.").strip()}

## Adopt
- Reference: {src or "(no source link)"}
- Source assessment: `knowledge/{slug}.md`
"""


def render_loop(slug: str, vd: dict) -> str:
    name = _short_name(vd.get("subtype", ""), slug)
    kws = keywords(name, vd.get("subtype", ""), vd.get("summary", ""))
    fits = [f.get("project", "") for f in vd.get("fits", []) if f.get("project")]
    src = vd.get("source_link", "") or vd.get("source", {}).get("url", "")
    return f"""---
name: "{name}"
type: loop
source_slug: "{slug}"
source: "{src}"
keywords: {_yaml_list(kws)}
fits: {_yaml_list(fits)}
owner_relevance: {vd.get("owner_relevance", 0)}
generated: {date.today().isoformat()}
---
# Loop — {name}

## Pattern
{vd.get("summary", "").strip()}

## Kickoff
{(vd.get("recommended") or vd.get("recommended_action") or "Wire this loop into the agent's run cycle.").strip()}

## Exit conditions
- Define the success signal for this loop before running it autonomously.
- Reference: {src or "(no source link)"}
- Source assessment: `knowledge/{slug}.md`
"""


def build() -> dict:
    if not ASSESSMENTS.exists():
        return {"ok": False, "error": "no _assessments.json"}
    data = json.loads(ASSESSMENTS.read_text())
    SKILLS.mkdir(exist_ok=True)
    LOOPS.mkdir(exist_ok=True)

    skill_index, loop_index = {}, {}
    n_skill = n_loop = 0
    for slug, entry in data.items():
        vd = entry.get("verdict", {})
        t = vd.get("type", "")
        if t == "skill":
            d = SKILLS / slug
            d.mkdir(exist_ok=True)
            (d / "SKILL.md").write_text(render_skill(slug, vd))
            skill_index[slug] = {
                "name": _short_name(vd.get("subtype", ""), slug),
                "keywords": keywords(vd.get("subtype", ""), vd.get("summary", "")),
                "owner_relevance": vd.get("owner_relevance", 0),
                "path": f"skills/{slug}/SKILL.md",
            }
            n_skill += 1
        elif t == "workflow":
            (LOOPS / f"{slug}.md").write_text(render_loop(slug, vd))
            loop_index[slug] = {
                "name": _short_name(vd.get("subtype", ""), slug),
                "keywords": keywords(vd.get("subtype", ""), vd.get("summary", "")),
                "owner_relevance": vd.get("owner_relevance", 0),
                "path": f"loops/{slug}.md",
            }
            n_loop += 1

    (SKILLS / "_index.json").write_text(json.dumps(skill_index, indent=2))
    (LOOPS / "_index.json").write_text(json.dumps(loop_index, indent=2))
    return {"ok": True, "skills": n_skill, "loops": n_loop}


def main() -> None:
    ap = argparse.ArgumentParser(description="Build skills/ + loops/ library from assessments")
    ap.add_argument("--summary", action="store_true", help="print counts only")
    args = ap.parse_args()
    r = build()
    if not r.get("ok"):
        print(f"✗ {r.get('error')}", file=sys.stderr)
        sys.exit(1)
    print(f"✓ library: {r['skills']} skills → skills/, {r['loops']} loops → loops/")


if __name__ == "__main__":
    main()
