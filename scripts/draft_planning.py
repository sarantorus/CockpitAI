"""
draft_planning.py — Auto-draft an Implementation Plan from a Design doc
========================================================================
Consumes:  xai/docs/designs/<slug>-DESIGN.md
Produces:  xai/docs/planning/<slug>-IMPL.md

The Plan is the bridge between Design and executable code. It enumerates
every shell command, file edit, and verification step in dependency order.
Token-efficient: pulls commands from the Design, no LLM call required.
"""
import argparse
import re
import os
import sys
from datetime import date
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
DESIGNS = XAI / "docs" / "designs"
PLANNING = XAI / "docs" / "planning"

sys.path.insert(0, str(SCRIPTS))


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    fm = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, text[end + 4:].lstrip("\n")


def section(text: str, heading: str) -> str:
    """Extract content under a markdown heading. Matches heading as prefix."""
    pattern = rf"^##\s+{re.escape(heading)}\b.*?$(.*?)(?=^##\s+|\Z)"
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""


def extract_numbered(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^\d+\.\s+(.+)$", line.strip())
        if m:
            out.append(m.group(1).strip())
    return out


def extract_checkboxes(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^-\s*\[\s*[xX ]\s*\]\s*(.+)$", line.strip())
        if m:
            out.append(m.group(1).strip())
    return out


def infer_runtime(arch_block: str, file_layout: str, language: str) -> dict:
    """Best-guess runtime requirements from the design."""
    blob = (arch_block + " " + file_layout).lower()
    rt = {
        "language": language or "shell",
        "needs_python": "python" in blob or language == "python",
        "needs_node": "node" in blob or language == "node" or "npm" in blob,
        "needs_docker": "docker" in blob,
        "needs_gpu": "mlx" in blob or "cuda" in blob or "ollama" in blob or "gguf" in blob,
        "needs_api_key": "anthropic" in blob or "openai" in blob or "claude" in blob or "gpt" in blob,
    }
    return rt


def render_plan(slug: str, design_fm: dict, design_body: str) -> str:
    today = date.today().isoformat()
    arch = section(design_body, "Architecture")
    components = section(design_body, "Components")
    steps = extract_numbered(section(design_body, "Implementation Steps"))
    success = extract_checkboxes(section(design_body, "Acceptance Criteria"))
    failure = section(design_body, "Failure Modes")
    language = design_fm.get("language", "shell")

    # Strip parent prefixes to avoid title nesting
    title_raw = design_fm.get('title', slug)
    for prefix in ("Design — ", "Design -- ", "PRD — ", "PRD -- ",
                   "Plan — ", "Plan -- "):
        if title_raw.startswith(prefix):
            title_raw = title_raw[len(prefix):]
            break

    rt = infer_runtime(arch, components, language)

    # Build the task dependency DAG (simple linear order)
    tasks = []
    for i, s in enumerate(steps or ["(no steps in design)"]):
        tasks.append({
            "id": f"T{i+1:02d}",
            "name": s,
            "deps": [f"T{i:02d}"] if i > 0 else [],
            "parallel": False,
        })

    # Add scaffolding tasks
    scaffold_tasks = [
        {"id": "S01", "name": "Create xai/implementation/<slug>/ directory", "deps": [], "parallel": True},
        {"id": "S02", "name": "Write install.sh with detected dependencies", "deps": ["S01"], "parallel": True},
        {"id": "S03", "name": "Write test.sh with acceptance criteria as checks", "deps": ["S01"], "parallel": True},
        {"id": "S04", "name": "Write run.sh wrapper", "deps": ["S02", "S03"], "parallel": True},
        {"id": "S05", "name": "Write README.md with usage + status", "deps": ["S04"], "parallel": True},
        {"id": "S06", "name": "Write meta.json with score, source, status=pending", "deps": ["S01"], "parallel": True},
    ]

    # Verification tasks
    verify_tasks = []
    for i, c in enumerate(success or ["(no criteria)"]):
        verify_tasks.append({
            "id": f"V{i+1:02d}",
            "name": f"Verify: {c}",
            "deps": ["S05"],
            "parallel": True,
        })

    all_tasks = scaffold_tasks + tasks + verify_tasks

    def fmt_task(t):
        deps = ", ".join(t["deps"]) if t["deps"] else "—"
        par = " (parallel)" if t["parallel"] and t["deps"] else ""
        return f"| {t['id']} | {t['name']} | {deps}{par} |"

    task_table = "\n".join(fmt_task(t) for t in all_tasks)

    # Rollout
    phase_a = "**Phase A — Scaffold (parallel):**\n" + \
              "\n".join(f"- [ ] {t['name']}" for t in scaffold_tasks if t["parallel"])
    def _clean_checkbox(s: str) -> str:
        s2 = re.sub(r"^\[\s*[xX ]\s*\]\s*", "", s.strip())
        s2 = re.sub(r"^Step\s+\d+:?\s*", "", s2, flags=re.IGNORECASE)
        return s2.strip()

    phase_b = "**Phase B — Implementation (sequential):**\n" + \
              "\n".join(f"- [ ] {_clean_checkbox(s)}" for s in steps) if steps else "_(no implementation steps)_"
    phase_c = "**Phase C — Verification (parallel):**\n" + \
              "\n".join(f"- [ ] {_clean_checkbox(c)}" for c in success) if success else "_(no criteria)_"

    # Runtime matrix
    rt_lines = [
        f"- Language: {rt['language']}",
        f"- Python: {'yes' if rt['needs_python'] else 'no'}",
        f"- Node: {'yes' if rt['needs_node'] else 'no'}",
        f"- Docker: {'yes' if rt['needs_docker'] else 'no'}",
        f"- Local GPU (M3 Metal / MLX): {'yes' if rt['needs_gpu'] else 'no'}",
        f"- API key: {'yes' if rt['needs_api_key'] else 'no'}",
    ]

    return f"""---
title: "Plan — {title_raw}"
slug: {slug}
created: {today}
updated: {today}
type: planning
status: draft
bucket: implementation
sources: {design_fm.get('sources', '[]')}
priority: {design_fm.get('priority', 'P2')}
language: {language}
auto_generated: true
generator: draft_planning.py
---

# Plan — {title_raw}

> Auto-drafted on {today} by `xai/scripts/draft_planning.py`. Edit freely.

## Objective

Produce a working prototype for `{slug}` in `xai/implementation/{slug}/` that satisfies every acceptance criterion in the Design.

## Runtime Requirements

{chr(10).join(rt_lines)}

## Task Graph

| ID | Task | Depends on |
|---|---|---|
{task_table}

## Rollout

{phase_a}

{phase_b}

{phase_c}

## Failure Handling

{failure or '_(none documented — fail loud, log to result.log, continue to next task)_'}

## Done Definition

All Phase A, B, C checkboxes are ticked AND `xai/implementation/{slug}/result.log` shows exit code 0 for the verification suite.

## Next Step

```bash
python3 xai/scripts/implement.py --slug {slug}
```

That will:
1. Create `xai/implementation/{slug}/` with all scaffold files
2. Attempt to run `install.sh` (best-effort, logs to result.log)
3. Update the must_try page status to `status: in_progress`
4. Append to `xai/log.md`

You can then `cd xai/implementation/{slug} && ./run.sh` to try it manually.
"""


def draft_one(slug: str, force: bool = False) -> Path | None:
    src = DESIGNS / f"{slug}-DESIGN.md"
    if not src.exists():
        print(f"[draft_planning] Design not found: {src}", file=sys.stderr)
        return None
    PLANNING.mkdir(parents=True, exist_ok=True)
    dest = PLANNING / f"{slug}-IMPL.md"
    if dest.exists() and not force:
        print(f"[draft_planning] Plan already exists: {dest}", file=sys.stderr)
        return dest

    text = src.read_text()
    fm, body = parse_frontmatter(text)
    md = render_plan(slug, fm, body)
    dest.write_text(md)
    print(f"[draft_planning] wrote {dest}", file=sys.stderr)
    return dest


def list_designs() -> list[str]:
    if not DESIGNS.exists():
        return []
    return sorted(p.stem.replace("-DESIGN", "") for p in DESIGNS.glob("*-DESIGN.md"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="draft plan for one Design")
    ap.add_argument("--all", action="store_true", help="draft plan for all Designs")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if args.slug:
        draft_one(args.slug, force=args.force)
    elif args.all:
        for s in list_designs():
            draft_one(s, force=args.force)
    else:
        ap.print_help(sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
