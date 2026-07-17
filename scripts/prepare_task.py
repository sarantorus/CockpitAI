"""
prepare_task.py — Generate adoption/experiment package for an assessed task
=============================================================================
Consumes:  tasks/<slug>.md  +  knowledge/_assessments.json  +  projects/_registry.json
Produces:  docs/tasks/<slug>-TASK.md  (adoption package with scoped Claude Code prompt)
Updates:   tasks/_tasks.json  (prepared: true, package, target_project)
           tasks/<slug>.md frontmatter  (status: prepared)

Usage:
    python3 prepare_task.py --slug task-claude-code-builds-custom-harnesses-dynamically
    python3 prepare_task.py --slug task-2062541505521455490 --project TBMM
"""
from __future__ import annotations

import argparse
import json
import re
import os
import sys
from datetime import date
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
TASKS = XAI / "tasks"
DOCS_TASKS = XAI / "docs" / "tasks"
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
REGISTRY = XAI / "projects" / "_registry.json"

sys.path.insert(0, str(SCRIPTS))
from llm_router import call_llm


# ── frontmatter helpers ──────────────────────────────────────────────────────

def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    fm_text = text[4:end].strip()
    body = text[end + 4:].lstrip("\n")
    fm: dict = {}
    for line in fm_text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, body


def _update_frontmatter_field(text: str, key: str, value: str) -> str:
    if not text.startswith("---"):
        return text
    end = text.find("\n---", 4)
    if end < 0:
        return text
    fm_block = text[4:end]
    pattern = rf"^({re.escape(key)}\s*:).*$"
    replacement = rf"\1 {value}"
    if re.search(pattern, fm_block, re.MULTILINE):
        new_fm = re.sub(pattern, replacement, fm_block, flags=re.MULTILINE)
    else:
        new_fm = fm_block.rstrip() + f"\n{key}: {value}"
    # fm_block was sliced from offset 4 (past "---\n"), so the newline after
    # the opening fence must be restored or the frontmatter becomes "---title:".
    return "---\n" + new_fm.lstrip("\n") + text[end:]


# ── core logic ───────────────────────────────────────────────────────────────

def _load_assessment(source_slug: str) -> dict:
    if not ASSESSMENTS.exists():
        return {}
    data = json.loads(ASSESSMENTS.read_text())
    return data.get(source_slug, {})


def _load_registry() -> dict:
    if not REGISTRY.exists():
        return {}
    data = json.loads(REGISTRY.read_text())
    return data.get("projects", data)


def _choose_project(fits: list, override) -> dict | None:
    """Pick the fit for an explicit override, or the highest-scoring fit.
    Returns None when an override names a project with NO fit — silently
    falling back to another project would generate a package scoped to the
    wrong repo. The owner can add the missing fit via assign_fit.py."""
    if override:
        for f in fits:
            if f.get("project", "").lower() == override.lower():
                return f
        return None
    return max(fits, key=lambda f: int(f.get("fit_score", 0))) if fits else {}


def _generate_package(task_fm: dict, task_body: str, verdict: dict,
                       chosen_fit: dict, project_profile: dict) -> str:
    """Call reasoning-tier LLM to write the adoption package."""
    project_name = chosen_fit.get("project", "unknown")
    project_path = project_profile.get("path", f"~/{project_name}")
    intervention = chosen_fit.get("intervention", "unknown")
    effort = chosen_fit.get("effort", "M")
    why = chosen_fit.get("why", "")
    fit_score = chosen_fit.get("fit_score", 0)

    system = (
        "You are a senior engineer writing a concrete adoption brief. "
        "Be specific — name real files, real gaps, real acceptance criteria. "
        "No generic boilerplate. Output ONLY the markdown document, no preamble."
    )

    try:
        sys.path.insert(0, str(SCRIPTS))
        from _extract_common import recent_feedback_block
        _fb = recent_feedback_block()
    except Exception:
        _fb = ""
    fb_section = (f"\n## Owner feedback history (reference prior adoptions where relevant)\n{_fb}\n"
                  if _fb else "")

    # Full profile digest (incl. the real file Layout) so the package names
    # REAL paths — without it the model invents conventional layouts
    # (e.g. frontend/src/ for a repo whose UI lives in static/design/).
    try:
        from project_intel import read_profile
        _prof_md = read_profile(project_name) or ""
    except Exception:
        _prof_md = ""
    prof_section = (f"\n## Project profile (authoritative — use ONLY these real paths)\n{_prof_md}\n"
                    if _prof_md else "")

    # P3: facts the assessor observed about the REAL artifact (repo tree, entry
    # files, install surface). The integration sketch must build from these, not
    # the tweet blurb — so a must-try doc names what the source actually ships.
    _facts = verdict.get("source_facts") or []
    facts_section = ("\n## Source artifact (observed facts — build the integration from THESE, not the blurb)\n"
                     + "\n".join(f"- {f}" for f in _facts) + "\n") if _facts else ""

    user = f"""Write an adoption package for this task.
{fb_section}{prof_section}{facts_section}
## Task info
- Title: {task_fm.get("title", task_fm.get("slug", ""))}
- Type: {verdict.get("type", "?")} / {verdict.get("subtype", "")}
- Summary: {verdict.get("summary", "")}
- Owner relevance: {verdict.get("owner_relevance", 0)}/100

## Target project
- Name: {project_name}
- Path: {project_path}
- Purpose: {project_profile.get("purpose", "")}
- Stack: {", ".join(project_profile.get("stack", []))}
- Agentic shape: agents={project_profile.get("has_agents")}, skills={project_profile.get("has_skills")}, loops={project_profile.get("has_loops")}, tests={project_profile.get("has_tests")}, orchestrator={project_profile.get("has_orchestrator")}
- Current needs: {", ".join(project_profile.get("current_needs", []))}

## Fit
- Intervention: {intervention} (fit score: {fit_score}/100, effort: {effort})
- Why it fits: {why}

## Recommended action
{verdict.get("recommended", "")}

---

Write this markdown document with exactly these sections:

# <title>

## What it is
2-3 sentences describing the source (the actual artifact — skill, tool, workflow, etc.).

## Why it matters to {project_name}
3-5 sentences. Tie the owner_relevance and the project's SPECIFIC gaps (name real files/dirs from the why above). Why NOW?

## Intervention: {intervention}
Exactly how this applies to {project_name}. Name the specific files/patterns that would change. Concrete, not vague.

## Acceptance criteria
- [ ] criterion 1
- [ ] criterion 2
- [ ] criterion 3
- [ ] criterion 4
(3-5 checkboxes, specific and testable)

## Claude Code prompt
```
You are implementing a {intervention} in the {project_name} project at {project_path}.

Context: [explain the source idea in 2 sentences]

What to do:
1. [specific step naming real file(s)]
2. [specific step]
3. [specific step]

Acceptance:
- [criterion 1]
- [criterion 2]
- [criterion 3]

Working dir: {project_path}
Read CLAUDE.md or AGENTS.md first if present.
```
"""

    result = call_llm(
        "reasoning",
        system_prompt=system,
        user_prompt=user,
        timeout=120,
        fallback_tier="balanced",
    )
    return result.strip() if result else ""


def _add_frontmatter_to_package(slug: str, task_fm: dict, project: str, content: str) -> str:
    fm = f"""---
title: "{task_fm.get("title", slug)}"
type: task-package
task_slug: "{slug}"
source_type: "{task_fm.get("type", "")}"
intervention: "{task_fm.get("top_intervention", "")}"
target_project: "{project}"
created: "{date.today().isoformat()}"
---

"""
    return fm + content


def _extract_prompt_block(package_text: str) -> str:
    """Pull the fenced block under '## Claude Code prompt'."""
    m = re.search(r"## Claude Code prompt\s*\n```[^\n]*\n(.*?)```", package_text, re.DOTALL)
    return m.group(1).strip() if m else ""


def _update_task_json(slug: str, package_rel: str, project: str) -> None:
    tasks_json = TASKS / "_tasks.json"
    if not tasks_json.exists():
        return
    data = json.loads(tasks_json.read_text())
    if slug in data:
        data[slug]["prepared"] = True
        data[slug]["package"] = package_rel
        data[slug]["target_project"] = project
        # Per-project packages: an idea adopted into N projects keeps all N,
        # not just the last one written.
        pkgs = data[slug].get("packages")
        if not isinstance(pkgs, dict):
            pkgs = {}
        pkgs[project] = package_rel
        data[slug]["packages"] = pkgs
        data[slug]["status"] = "prepared"
    tasks_json.write_text(json.dumps(data, indent=2))


def _update_task_page_status(slug: str) -> None:
    page = TASKS / f"{slug}.md"
    if not page.exists():
        return
    text = page.read_text()
    text = _update_frontmatter_field(text, "status", "prepared")
    page.write_text(text)


# ── public API ───────────────────────────────────────────────────────────────

def _synthesize_task_page(source_slug: str, assessment: dict):
    """Build tasks/task-<slug>.md on demand from a stored assessment verdict.

    Assessments below the task_threshold have fits in _assessments.json but no
    task page, which made Adopt error out. Reuse assess_source's writer so the
    synthesized page matches the format assess produces.
    """
    verdict = assessment.get("verdict", {})
    fits = verdict.get("fits") or []
    if not fits:
        return None

    import assess_source

    source = {"slug": source_slug, "url": verdict.get("source_link", ""), "bucket": "inbox"}
    for bucket in ("knowledge", "must_try", "inbox"):
        page = XAI / bucket / f"{source_slug}.md"
        if page.exists():
            fm, _ = parse_frontmatter(page.read_text())
            source = {
                "slug": source_slug,
                "title": fm.get("title", ""),
                "url": fm.get("source_url") or fm.get("url") or verdict.get("source_link", ""),
                "bucket": fm.get("bucket") or bucket,
            }
            break

    task_path = assess_source._write_task_page(source_slug, source, verdict)

    top_fit = max(fits, key=lambda f: f.get("fit_score", 0))
    tasks_data = assess_source._load_tasks_json()
    tasks_data[f"task-{source_slug}"] = {
        "source_slug": source_slug,
        "type": verdict.get("type"),
        "top_project": top_fit.get("project"),
        "intervention": top_fit.get("intervention"),
        "owner_relevance": verdict.get("owner_relevance"),
        "status": "open",
        "created": date.today().isoformat(),
    }
    assess_source._save_tasks_json(tasks_data)
    return task_path


def prepare(slug: str, project=None) -> dict:
    """
    Generate adoption package for task slug.
    Returns {ok, package_path, prompt, project} or {ok: False, error}.
    """
    # Accept either the task slug ("task-<x>") or the bare source slug ("<x>").
    candidates = [slug, f"task-{slug}"] if not slug.startswith("task-") else [slug, slug.removeprefix("task-")]
    task_page = next((TASKS / f"{s}.md" for s in candidates if (TASKS / f"{s}.md").exists()), TASKS / f"{slug}.md")
    if not task_page.exists():
        bare = slug.removeprefix("task-")
        assessment = _load_assessment(bare)
        synthesized = _synthesize_task_page(bare, assessment) if assessment else None
        if synthesized is not None and synthesized.exists():
            task_page = synthesized
        else:
            tried = ", ".join(f"tasks/{s}.md" for s in candidates)
            return {"ok": False, "error": f"task page not found (tried {tried}; no assessment fits to synthesize from)"}
    slug = task_page.stem

    task_fm, task_body = parse_frontmatter(task_page.read_text())
    source_slug = task_fm.get("source_slug") or slug.removeprefix("task-")

    assessment = _load_assessment(source_slug)
    if not assessment:
        return {"ok": False, "error": f"no assessment found for source slug: {source_slug}"}

    verdict = assessment.get("verdict", {})
    fits = verdict.get("fits", [])
    if not fits:
        return {"ok": False, "error": "assessment has no fits — cannot prepare task"}

    registry = _load_registry()
    chosen_fit = _choose_project(fits, project)
    if chosen_fit is None:
        return {"ok": False,
                "error": f"no fit for project '{project}' on this assessment — "
                         f"assign it first (cockpit '+ Assign to project' or "
                         f"scripts/assign_fit.py --slug {source_slug} --project {project})"}
    target_project = chosen_fit.get("project", project or "unknown")
    project_profile = registry.get(target_project, {})

    package_text = _generate_package(task_fm, task_body, verdict, chosen_fit, project_profile)
    if not package_text:
        return {"ok": False, "error": "LLM returned empty package"}

    package_text = _add_frontmatter_to_package(slug, task_fm, target_project, package_text)
    prompt = _extract_prompt_block(package_text)

    DOCS_TASKS.mkdir(parents=True, exist_ok=True)
    # Project-qualified filename: the same idea can be adopted into multiple
    # projects, and concurrent Adopt clicks must not overwrite each other.
    proj_tag = re.sub(r"[^a-z0-9]+", "-", target_project.lower()).strip("-")
    package_path = DOCS_TASKS / f"{slug}--{proj_tag}-TASK.md"
    package_path.write_text(package_text)
    package_rel = f"docs/tasks/{slug}--{proj_tag}-TASK.md"

    # Path-lint the package against the real target repo: every referenced
    # repo-relative path must exist. Missing paths get a visible warning
    # section so a hallucinated layout can never ship silently.
    path_lint = None
    try:
        from lint_package import lint_text
        proj_root = Path(str(project_profile.get("path", ""))).expanduser()
        path_lint = lint_text(package_text, proj_root)
        if path_lint.get("missing"):
            warn = ("\n\n## ⚠ Path lint — referenced paths NOT found in "
                    f"{proj_root}\n"
                    + "\n".join(f"- `{m}`" for m in path_lint["missing"])
                    + "\nVerify against the real layout before using this package.\n")
            package_text += warn
            package_path.write_text(package_text)
    except Exception as e:
        print(f"[prepare] path lint skipped: {e}", file=sys.stderr)

    _update_task_json(slug, package_rel, target_project)
    _update_task_page_status(slug)

    return {
        "ok": True,
        "package_path": package_rel,
        "prompt": prompt,
        "project": target_project,
        "path_lint": path_lint,
    }


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Prepare adoption package for an assessed task")
    ap.add_argument("--slug", required=True, help="task slug (e.g. task-claude-code-builds-...)")
    ap.add_argument("--project", help="override target project (default: top fit)")
    args = ap.parse_args()

    result = prepare(args.slug, args.project)
    if result["ok"]:
        print(f"✓ Package written: {result['package_path']}")
        print(f"  Project: {result['project']}")
        print(f"\n── Claude Code prompt ──\n{result['prompt']}")
    else:
        print(f"✗ {result['error']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
