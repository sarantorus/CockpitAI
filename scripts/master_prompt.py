"""
master_prompt.py — assemble the single copy-paste prompt for Claude Code
========================================================================
After the loop has produced its artifacts (assessment verdict, adoption
package, PRD/Design/Plan, launch scaffold), the owner still has to hand the
work to a Claude Code session in the target repo. This builds that handoff:
ONE self-contained master prompt that names every generated document by
absolute path, inlines the scoped task + acceptance criteria, and states the
working rules.

Zero LLM — pure assembly of artifacts that already exist.

Modes (auto-detected):
  adopt  — slug has assessment fits → upgrade an existing project
           (docs/tasks/task-<slug>-TASK.md package is the core if present)
  launch — slug is in projects/_launches.json → greenfield build
           (the scaffold's BUILD_PROMPT.md is the core)

Output: docs/prompts/<slug>-MASTER.md (also returned as text for the UI
copy button).

Module API:  build(slug, project=None) -> {ok, mode, prompt, path, ...}
CLI:         python3 master_prompt.py --slug <slug> [--project <name>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
LAUNCHES = XAI / "projects" / "_launches.json"
REGISTRY = XAI / "projects" / "_registry.json"
PROMPTS_DIR = XAI / "docs" / "prompts"


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _norm(slug: str) -> str:
    return slug[5:] if slug.startswith("task-") else slug


def _proj_tag(project: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (project or "").lower()).strip("-")


def _artifact_paths(slug: str, project: str = "") -> dict[str, Path]:
    tag = _proj_tag(project)
    dtasks = XAI / "docs" / "tasks"
    # Project-qualified package (new); fall back to the legacy unqualified
    # name so older adoptions still resolve.
    pkg = dtasks / f"task-{slug}--{tag}-TASK.md" if tag else dtasks / f"task-{slug}-TASK.md"
    if tag and not pkg.exists():
        legacy = dtasks / f"task-{slug}-TASK.md"
        if legacy.exists():
            pkg = legacy
    return {
        "package": pkg,
        "prd": XAI / "docs" / "prds" / f"{slug}-PRD.md",
        "design": XAI / "docs" / "designs" / f"{slug}-DESIGN.md",
        "plan": XAI / "docs" / "planning" / f"{slug}-IMPL.md",
        "source_must_try": XAI / "must_try" / f"{slug}.md",
        "source_knowledge": XAI / "knowledge" / f"{slug}.md",
        "task_page": XAI / "tasks" / f"task-{slug}.md",
    }


def _section(package_text: str, heading: str) -> str:
    """Extract one '## <heading>' section body from the adoption package."""
    m = re.search(rf"## {re.escape(heading)}\s*\n(.*?)(?=\n## |\Z)", package_text, re.DOTALL)
    return m.group(1).strip() if m else ""


def _code_prompt(package_text: str) -> str:
    m = re.search(r"## Claude Code prompt\s*\n```[^\n]*\n(.*?)```", package_text, re.DOTALL)
    return m.group(1).strip() if m else ""


def _doc_list(paths: dict[str, Path], keys: list[str], labels: dict[str, str]) -> str:
    lines = []
    for k in keys:
        p = paths[k]
        if p.exists():
            lines.append(f"- {labels.get(k, k)}: `{p}`")
    return "\n".join(lines)


LABELS = {
    "package": "Adoption package (task + acceptance, read FIRST)",
    "prd": "PRD",
    "design": "Design",
    "plan": "Implementation plan",
    "source_must_try": "Source idea (vault page)",
    "source_knowledge": "Source knowledge page",
    "task_page": "Assessment summary (fits table)",
}

RULES = """## Working rules
- Work ONLY inside the working directory above. The xai vault paths are read-only context.
- Read the project's CLAUDE.md / AGENTS.md first and follow its conventions.
- Make surgical changes: smallest diff that meets the acceptance criteria, no architecture rewrites, match existing style.
- Run the project's tests / checks before declaring done; report failures honestly.
- If a referenced document is missing or contradicts the code, stop and say so instead of guessing."""


def _build_adopt(slug: str, project: str | None) -> dict:
    assessment = _read_json(ASSESSMENTS, {}).get(slug) or {}
    verdict = assessment.get("verdict") or {}
    fits = verdict.get("fits") or []
    if not fits:
        return {"ok": False, "error": f"no assessment fits for '{slug}' — assess first"}

    if project:
        fit = next((f for f in fits if (f.get("project") or "").lower() == project.lower()), None)
        if fit is None:
            # Never silently build for a different project than the one asked
            # for — the prompt embeds the working dir and fit rationale.
            return {"ok": False,
                    "error": f"no fit for project '{project}' on '{slug}' — assign it first "
                             f"(cockpit '+ Assign to project' or scripts/assign_fit.py)"}
    else:
        fit = max(fits, key=lambda f: f.get("fit_score", 0))
    target = fit.get("project", "unknown")

    registry = _read_json(REGISTRY, {})
    prof = (registry.get("projects") or registry or {}).get(target, {})
    project_path = prof.get("path", f"~/{target}")

    paths = _artifact_paths(slug, target)
    package_text = paths["package"].read_text() if paths["package"].exists() else ""
    task = _code_prompt(package_text)
    acceptance = _section(package_text, "Acceptance criteria")
    if not task:
        task = (f"Apply the source idea to {target} as a `{fit.get('intervention', 'upgrade')}`.\n"
                f"Why it fits: {fit.get('why', '')}\n"
                f"Recommended: {verdict.get('recommended', '')}")

    title = verdict.get("subtype") or slug.replace("-", " ")
    doc_keys = ["package", "prd", "design", "plan", "task_page",
                "source_must_try", "source_knowledge"]
    docs = _doc_list(paths, doc_keys, LABELS)

    prompt = f"""# Master prompt — adopt “{title}” into {target}

You are Claude Code implementing a `{fit.get("intervention", "upgrade")}` in the existing project **{target}**.

Working directory: `{project_path}`
Fit: {fit.get("fit_score", "?")}/100 · effort {fit.get("effort", "?")} · {fit.get("why", "")}

## Generated documents (read in this order)
{docs or "- (no generated docs yet — work from the task below)"}

## The task
{task}

## Acceptance criteria
{acceptance or "- Derive concrete acceptance criteria from the adoption package before coding, and confirm them in your first message."}

{RULES}

## When you finish (success OR abandonment)
Append exactly ONE row to the ledger table at the END of
`{XAI / 'projects' / target / 'memory.md'}` (this is the only write allowed
outside the working directory — it is how the research loop learns what
actually shipped):
`| <today YYYY-MM-DD> | {slug} | - | implementation | shipped|abandoned | <one line: what landed or why you stopped> |`
"""
    return {"ok": True, "mode": "adopt", "project": target,
            "project_path": str(project_path), "prompt": prompt}


def _build_launch(slug: str, launch_rec: dict) -> dict:
    project_path = Path(launch_rec.get("project_path", ""))
    build_prompt_file = project_path / "BUILD_PROMPT.md"
    core = ""
    if build_prompt_file.exists():
        m = re.search(r"```\n(.*?)```", build_prompt_file.read_text(), re.DOTALL)
        core = (m.group(1).strip() if m else build_prompt_file.read_text().strip())

    paths = _artifact_paths(slug)
    vault_docs = _doc_list(paths, ["prd", "design", "plan", "source_must_try"], LABELS)
    in_repo = [f"- `{project_path / 'CLAUDE.md'}` — build order + acceptance (read FIRST)"]
    for name in ("docs/PRD.md", "docs/DESIGN.md", "docs/PLAN.md"):
        p = project_path / name
        if p.exists():
            in_repo.append(f"- `{p}`")

    prompt = f"""# Master prompt — build “{slug}” (greenfield)

You are Claude Code building a scaffolded new project from its specs.

Working directory: `{project_path}`

## Generated documents (read in this order)
{chr(10).join(in_repo)}
{vault_docs}

## The task
{core or "Read CLAUDE.md in the working directory and execute its build order."}

{RULES}
"""
    return {"ok": True, "mode": "launch", "project": slug,
            "project_path": str(project_path), "prompt": prompt}


def build(slug: str, project: str | None = None) -> dict:
    """Assemble the master prompt for a slug. Auto-detects adopt vs launch."""
    slug = _norm(str(slug).strip())
    if not slug:
        return {"ok": False, "error": "missing slug"}

    launches = _read_json(LAUNCHES, {})
    if slug in launches:
        result = _build_launch(slug, launches[slug])
    else:
        result = _build_adopt(slug, project)
    if not result.get("ok"):
        return result

    # Path-lint the prompt against the target repo so a hallucinated layout
    # never reaches a Claude Code session unflagged.
    try:
        from lint_package import lint_text
        pl = lint_text(result["prompt"], Path(result.get("project_path", "")))
        result["path_lint"] = pl
        if pl.get("missing"):
            result["prompt"] += ("\n\n## ⚠ Path lint — NOT found in the working directory\n"
                                 + "\n".join(f"- `{m}`" for m in pl["missing"])
                                 + "\nVerify against the real layout before following the steps above.\n")
    except Exception as e:
        print(f"[master] path lint skipped: {e}", file=sys.stderr)

    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    # Adopt mode: qualify by project so adopting one idea into two projects
    # produces two distinct master prompts instead of overwriting. Launch
    # mode: slug already IS the project, leave unqualified.
    if result["mode"] == "adopt":
        out = PROMPTS_DIR / f"{slug}--{_proj_tag(result['project'])}-MASTER.md"
    else:
        out = PROMPTS_DIR / f"{slug}-MASTER.md"
    out.write_text(f"<!-- generated {date.today().isoformat()} · mode={result['mode']} "
                   f"· regenerate via /api/master-prompt or scripts/master_prompt.py -->\n\n"
                   + result["prompt"])
    result["path"] = str(out.relative_to(XAI))
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Assemble the master Claude Code prompt for a slug")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--project", help="override adopt target project")
    args = ap.parse_args()
    r = build(args.slug, args.project)
    if r["ok"]:
        print(f"✓ {r['path']}  (mode={r['mode']}, project={r['project']})\n")
        print(r["prompt"])
    else:
        print(f"✗ {r['error']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
