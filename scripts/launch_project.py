"""
launch_project.py — Greenfield project launcher (closes the research → running-project loop)
=============================================================================================
Turns a researched must_try idea into a REAL, runnable project folder outside the
vault, seeded with synthesized docs, scoped permissions, and a one-paste Claude Code
build prompt. The owner triggers it manually (CLI or cockpit button); it NEVER runs in
the autonomous cron and NEVER executes the build itself — it preps, then hands off.

Per-slug flow:
  1. Ensure docs exist  → draft PRD / Design / Plan if missing (reuses draft_*.py)
  2. Synthesize project CLAUDE.md + README from those docs (one reasoning-tier call)
  3. Create ~/projects/<slug>/  → git init, scaffold files, copy docs in
  4. Write .claude/settings.json → scoped permissions (restrict to project, deny secrets)
  5. Write BUILD_PROMPT.md       → the Claude Code prompt to actually build it
  6. Record launch              → xai/projects/_launches.json
  7. Return {project_path, prompt, open_command}  → cockpit shows "Open in Claude"

Honors SAFETY.md: owner-triggered only, prep-only, no autonomous shell, no auto-execute.

Usage:
    python3 launch_project.py --slug loops-pre-built-agent-workflow-directory-for-claude-code
    python3 launch_project.py --slug <slug> --root ~/projects   # override root
    python3 launch_project.py --slug <slug> --dry-run           # plan, write nothing
"""
import argparse
import json
import re
import subprocess
import os
import sys
from datetime import datetime
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
MUST_TRY = XAI / "must_try"
PRDS = XAI / "docs" / "prds"
DESIGNS = XAI / "docs" / "designs"
PLANS = XAI / "docs" / "planning"
LAUNCHES = XAI / "projects" / "_launches.json"
SKILLS_LIB = XAI / "skills"
LOOPS_LIB = XAI / "loops"
DEFAULT_ROOT = Path.home() / "projects"

sys.path.insert(0, str(SCRIPTS))
from llm_router import call_llm  # noqa: E402
import draft_prd  # noqa: E402
import draft_design  # noqa: E402
import draft_planning  # noqa: E402


# ── frontmatter ──────────────────────────────────────────────────────────────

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


# ── step 1: ensure docs ──────────────────────────────────────────────────────

def ensure_docs(slug: str) -> dict:
    """Draft PRD/Design/Plan if missing. Returns paths + whether each was generated."""
    out = {"prd": PRDS / f"{slug}-PRD.md",
           "design": DESIGNS / f"{slug}-DESIGN.md",
           "plan": PLANS / f"{slug}-IMPL.md",
           "generated": []}
    if not out["prd"].exists():
        p = draft_prd.draft_one(slug)
        if p:
            out["generated"].append("PRD")
    if not out["design"].exists():
        p = draft_design.draft_one(slug)
        if p:
            out["generated"].append("Design")
    if not out["plan"].exists():
        p = draft_planning.draft_one(slug)
        if p:
            out["generated"].append("Plan")
    return out


def _read(path: Path, limit: int = 6000) -> str:
    if not path.exists():
        return ""
    return path.read_text(errors="replace")[:limit]


# ── step 2: synthesize CLAUDE.md + README ────────────────────────────────────

_CLAUDE_MARK = "===CLAUDE_MD==="
_README_MARK = "===README==="


def synth_project_files(slug: str, mt_fm: dict, prd: str, design: str,
                        plan: str, language: str) -> dict:
    """One reasoning-tier call → {claude_md, readme}.

    Uses sentinel-delimited output (NOT JSON): the docs are markdown full of code
    fences and quotes, which routinely break JSON wrapping. Splitting on a sentinel
    is robust to any content.
    """
    title = mt_fm.get("title", slug)
    system = (
        "You are a senior engineer bootstrapping a brand-new project repo. "
        "Write concrete, project-specific files — no generic boilerplate, no filler. "
        "Output the two files separated by sentinel lines exactly as instructed. "
        "No preamble, no JSON, no surrounding code fences around the whole output."
    )
    user = f"""Bootstrap files for a new project being created from this researched idea.

## Idea
- Title: {title}
- Slug: {slug}
- Primary language: {language or "unknown"}

## PRD (problem + users + scope)
{prd[:2500]}

## Design (architecture + file layout)
{design[:2500]}

## Plan (build steps)
{plan[:2000]}

---

Output EXACTLY this structure (two sentinel lines, nothing before or after):

{_CLAUDE_MARK}
<CLAUDE.md for THIS new repo — entry point for an agent building it. Sections:
## Mission (1 para, what this project IS)
## Stack ({language})
## Build order (numbered, from the Plan)
## File layout (from Design)
## Conventions (3-5 bullets)
## Done when (acceptance bullets)
Concrete to THIS idea — name real files/modules. Code fences are fine here.>
{_README_MARK}
<README.md — human-facing. Title, 2-sentence pitch, Status: scaffolded (not yet
built), Quickstart placeholder, link to docs/ for PRD+Design+Plan.>"""
    raw = call_llm("reasoning", system_prompt=system, user_prompt=user,
                   max_tokens=3000, timeout=120, fallback_tier="balanced")
    if not raw or _CLAUDE_MARK not in raw:
        return {"claude_md": "", "readme": ""}
    after = raw.split(_CLAUDE_MARK, 1)[1]
    if _README_MARK in after:
        claude_md, readme = after.split(_README_MARK, 1)
    else:
        claude_md, readme = after, ""
    return {"claude_md": claude_md.strip(), "readme": readme.strip()}


# ── scoped permissions ───────────────────────────────────────────────────────

def _scoped_settings(language: str) -> dict:
    """Conservative .claude/settings.json — confine to project, deny secrets."""
    allow = ["Read", "Edit", "Write", "Bash(git:*)", "Bash(ls:*)",
             "Bash(cat:*)", "Bash(mkdir:*)", "Bash(grep:*)", "Bash(find:*)"]
    if language in ("python", "shell"):
        allow += ["Bash(python3:*)", "Bash(pip:*)", "Bash(pytest:*)"]
    if language in ("javascript", "typescript", "node"):
        allow += ["Bash(node:*)", "Bash(npm:*)", "Bash(npx:*)"]
    return {
        "permissions": {
            "allow": allow,
            "deny": [
                "Read(~/.ssh/**)", "Read(~/.hermes/**)", "Read(~/.aws/**)",
                "Read(**/.env)", "Bash(sudo:*)", "Bash(curl:*)", "Bash(rm:-rf*)",
            ],
        },
    }


# ── seed skills + loops ──────────────────────────────────────────────────────

# Ubiquitous tokens that match almost anything — stripped before overlap so only
# distinctive keywords (parallel, browser, css, transcription…) drive seeding.
_NOISE = {
    "app", "apps", "native", "file", "files", "data", "user", "users", "project",
    "projects", "system", "systems", "support", "layer", "based", "feature",
    "features", "build", "builds", "tool", "tools", "skill", "skills", "agent",
    "agents", "code", "open", "source", "library", "collection", "pack", "five",
    "finds", "shared", "macos", "workflow", "workflows", "page", "pages", "text",
    # generic verbs/gerunds — keywords should be domain nouns, not actions
    "building", "shipping", "running", "creating", "making", "installable",
    "installing", "install", "adding", "writing", "reading", "setting", "getting",
    "working", "helps", "lets", "letting", "given", "want", "need", "needs",
    "first", "across", "before", "after", "into", "with", "this", "that",
}


def _idea_keywords(title: str, prd: str) -> set:
    text = (title + " " + prd[:800]).lower()
    toks = set(re.findall(r"[a-z][a-z0-9\-]{3,}", text))
    return toks - _NOISE


def _match(lib_index: Path, idea_kw: set, cap: int) -> list[dict]:
    """Rank library entries by distinctive keyword overlap. Returns top `cap`."""
    if not lib_index.exists():
        return []
    try:
        idx = json.loads(lib_index.read_text())
    except Exception:
        return []
    scored = []
    for slug, meta in idx.items():
        kw = set(meta.get("keywords", [])) - _NOISE
        overlap = len(kw & idea_kw)
        if overlap > 0:
            scored.append((overlap, meta.get("owner_relevance", 0), slug, meta))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [m for _, _, _, m in scored[:cap]]


def _ensure_library() -> None:
    """Lazily build skills/loops library from assessments if it doesn't exist yet."""
    if (SKILLS_LIB / "_index.json").exists():
        return
    try:
        import build_skill_loop_library
        build_skill_loop_library.build()
    except Exception:
        pass


def seed_skills_loops(project_path: Path, title: str, prd: str,
                      max_skills: int = 3, max_loops: int = 2) -> dict:
    """Copy keyword-matched skills/loops from the vault library into the new project."""
    _ensure_library()
    idea_kw = _idea_keywords(title, prd)
    seeded = {"skills": [], "loops": []}

    skills = _match(SKILLS_LIB / "_index.json", idea_kw, max_skills)
    if skills:
        dest = project_path / ".claude" / "skills"
        dest.mkdir(parents=True, exist_ok=True)
        for m in skills:
            src = XAI / m["path"]
            if src.exists():
                sd = dest / src.parent.name
                sd.mkdir(exist_ok=True)
                (sd / "SKILL.md").write_text(src.read_text())
                seeded["skills"].append(m.get("name", src.parent.name))

    loops = _match(LOOPS_LIB / "_index.json", idea_kw, max_loops)
    if loops:
        dest = project_path / "loops"
        dest.mkdir(parents=True, exist_ok=True)
        for m in loops:
            src = XAI / m["path"]
            if src.exists():
                (dest / src.name).write_text(src.read_text())
                seeded["loops"].append(m.get("name", src.stem))
    return seeded


# ── build prompt ─────────────────────────────────────────────────────────────

def _build_prompt(title: str, project_path: Path, seeded: dict | None = None) -> str:
    seeded = seeded or {"skills": [], "loops": []}
    seed_lines = ""
    if seeded["skills"]:
        seed_lines += f"- .claude/skills/ — {len(seeded['skills'])} pre-seeded skill(s): {', '.join(seeded['skills'])}\n"
    if seeded["loops"]:
        seed_lines += f"- loops/ — {len(seeded['loops'])} pre-seeded loop pattern(s): {', '.join(seeded['loops'])}\n"
    seed_step = ""
    if seed_lines:
        seed_step = ("2. Review the pre-seeded skills in .claude/skills/ and loop patterns in "
                     "loops/ — reuse them where the build order calls for that capability "
                     "instead of reinventing it.\n")
    return f"""You are building the {title} project from scratch at {project_path}.

This repo was scaffolded by the xAI launcher. It already contains:
- CLAUDE.md — mission, stack, build order, file layout, acceptance ("Done when")
- docs/PRD.md, docs/DESIGN.md, docs/PLAN.md — the full spec
- A scoped .claude/settings.json (stay within this folder)
{seed_lines}
What to do:
1. Read CLAUDE.md fully, then docs/PLAN.md.
{seed_step}{"3" if seed_step else "2"}. Implement the build order in CLAUDE.md step by step. Create real source files per the file layout in docs/DESIGN.md.
{"4" if seed_step else "3"}. After each step, run whatever check the Plan specifies. Commit with git after each working step.
{"5" if seed_step else "4"}. Stop when every "Done when" bullet in CLAUDE.md passes.

Working dir: {project_path}
Do not modify anything outside this folder."""


# ── step 3-6: create project ─────────────────────────────────────────────────

def _git_init(project_path: Path) -> bool:
    try:
        subprocess.run(["git", "init", "-q"], cwd=project_path, check=True,
                       capture_output=True, timeout=30)
        return True
    except Exception:
        return False


def _flip_must_try_status(slug: str, status: str = "launched") -> None:
    """Sync provenance: mark the must_try page as launched so its card reflects state."""
    page = MUST_TRY / f"{slug}.md"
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


def _record_launch(slug: str, project_path: Path, language: str, generated: list) -> None:
    LAUNCHES.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if LAUNCHES.exists():
        try:
            data = json.loads(LAUNCHES.read_text())
        except Exception:
            data = {}
    data[slug] = {
        "slug": slug,
        "project_path": str(project_path),
        "language": language,
        "docs_generated": generated,
        "launched": datetime.now().isoformat(timespec="seconds"),
        "status": "scaffolded",
    }
    LAUNCHES.write_text(json.dumps(data, indent=2))


# ── public API ───────────────────────────────────────────────────────────────

def launch(slug: str, root: Path = DEFAULT_ROOT, dry_run: bool = False) -> dict:
    mt_page = MUST_TRY / f"{slug}.md"
    if not mt_page.exists():
        return {"ok": False, "error": f"must_try page not found: must_try/{slug}.md"}

    mt_fm, _ = parse_frontmatter(mt_page.read_text())
    title = mt_fm.get("title", slug)
    project_path = (root / slug).expanduser()

    # Dry-run is PURE: report the plan without drafting docs (no LLM) or writing.
    if dry_run:
        have = [k for k in ("prd", "design", "plan")
                if (PRDS / f"{slug}-PRD.md", DESIGNS / f"{slug}-DESIGN.md",
                    PLANS / f"{slug}-IMPL.md")[("prd", "design", "plan").index(k)].exists()]
        would_draft = [k.upper() for k in ("prd", "design", "plan") if k not in have]
        return {
            "ok": True, "dry_run": True, "project_path": str(project_path),
            "would_draft": would_draft,
            "would_create": ["CLAUDE.md", "README.md", "AGENTS.md", ".gitignore",
                             ".claude/settings.json", "docs/PRD.md", "docs/DESIGN.md",
                             "docs/PLAN.md", "BUILD_PROMPT.md", "(git init)"],
        }

    docs = ensure_docs(slug)
    design_fm, _ = parse_frontmatter(_read(docs["design"]))
    language = design_fm.get("language", "") or "python"

    prd_body = _read(docs["prd"])
    design_body = _read(docs["design"])
    plan_body = _read(docs["plan"])

    if project_path.exists() and any(project_path.iterdir()):
        return {"ok": False, "error": f"project folder already exists and is non-empty: {project_path}"}

    files = synth_project_files(slug, mt_fm, prd_body, design_body, plan_body, language)
    claude_md = files["claude_md"] or f"# {title}\n\nScaffolded from xAI must_try idea `{slug}`. See docs/ for PRD, Design, Plan.\n"
    readme = files["readme"] or f"# {title}\n\n> Status: scaffolded (not yet built). See docs/ and CLAUDE.md.\n"

    # create tree
    project_path.mkdir(parents=True, exist_ok=True)
    (project_path / "docs").mkdir(exist_ok=True)
    (project_path / ".claude").mkdir(exist_ok=True)

    (project_path / "CLAUDE.md").write_text(claude_md)
    (project_path / "README.md").write_text(readme)
    (project_path / "AGENTS.md").write_text(
        f"# AGENTS — {title}\n\nEntry point: read CLAUDE.md. Specs live in docs/.\n"
        f"Build order and acceptance are in CLAUDE.md.\n")
    (project_path / ".gitignore").write_text(
        "__pycache__/\n*.pyc\n.env\nnode_modules/\n.DS_Store\ndist/\nbuild/\n")
    (project_path / ".claude" / "settings.json").write_text(
        json.dumps(_scoped_settings(language), indent=2))

    if prd_body:
        (project_path / "docs" / "PRD.md").write_text(prd_body)
    if design_body:
        (project_path / "docs" / "DESIGN.md").write_text(design_body)
    if plan_body:
        (project_path / "docs" / "PLAN.md").write_text(plan_body)

    # seed keyword-matched skills/loops from the vault library
    seeded = seed_skills_loops(project_path, title, prd_body)

    prompt = _build_prompt(title, project_path, seeded)
    (project_path / "BUILD_PROMPT.md").write_text(f"# Build prompt\n\n```\n{prompt}\n```\n")

    git_ok = _git_init(project_path)
    _record_launch(slug, project_path, language, docs["generated"])
    _flip_must_try_status(slug, "launched")

    return {
        "ok": True,
        "project_path": str(project_path),
        "language": language,
        "docs_generated": docs["generated"],
        "git_initialized": git_ok,
        "seeded_skills": seeded["skills"],
        "seeded_loops": seeded["loops"],
        "prompt": prompt,
        "open_command": f"cd {project_path} && claude",
    }


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Launch a greenfield project from a must_try idea")
    ap.add_argument("--slug", required=True, help="must_try slug")
    ap.add_argument("--root", default=str(DEFAULT_ROOT), help="projects root (default: ~/projects)")
    ap.add_argument("--dry-run", action="store_true", help="plan only, write nothing")
    args = ap.parse_args()

    result = launch(args.slug, Path(args.root).expanduser(), dry_run=args.dry_run)
    if not result.get("ok"):
        print(f"✗ {result.get('error')}", file=sys.stderr)
        sys.exit(1)

    if result.get("dry_run"):
        print(f"DRY RUN — would create project at: {result['project_path']}")
        print(f"  docs to draft first: {result['would_draft'] or 'none (all present)'}")
        print(f"  files: {', '.join(result['would_create'])}")
        return

    print(f"✓ Project launched: {result['project_path']}")
    print(f"  language: {result['language']}  git: {'✓' if result['git_initialized'] else '✗'}")
    if result["docs_generated"]:
        print(f"  drafted first: {', '.join(result['docs_generated'])}")
    print(f"\n── Open in Claude ──\n{result['open_command']}")
    print(f"\n── Build prompt ──\n{result['prompt']}")


if __name__ == "__main__":
    main()
