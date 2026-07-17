#!/usr/bin/env python3.11
"""scan_projects.py — Light project registry for the xAI vault.

Scans the paths listed in projects/_roots.txt, builds a thin profile of each
sub-project (git root or direct root), and writes projects/_registry.json.

Used by:
  - ui/app.py: GET /api/projects, POST /api/projects/update
  - Phase 2 assessment layer: prefilter_projects(keywords) → matched project names

CLI
---
  python3 scan_projects.py            # scan all roots, skip already-registered
  python3 scan_projects.py --refresh  # re-scan all, even already-registered
  python3 scan_projects.py --refresh NAME  # re-scan a specific project by name
  python3 scan_projects.py --discover # print candidate repos found under ~, don't add
  python3 scan_projects.py --list     # print registered projects (name + purpose)

Module API
----------
  from scan_projects import load_registry, scan, discover_candidates, prefilter_projects

Design notes
------------
- Pure-Python introspection: languages, agentic-shape flags, readme, agent_docs.
- Thin LLM profile (balanced tier) for purpose/stack/domains/keywords/current_needs.
- owner_edited=True projects are protected from re-scan unless targeted by --refresh NAME.
- Keeps the xai/projects/ sidecar pattern (underscore prefix = ignored by lint/index).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
XAI = Path(__file__).resolve().parents[1]
PROJECTS_DIR = XAI / "projects"
REGISTRY_PATH = PROJECTS_DIR / "_registry.json"
ROOTS_PATH = PROJECTS_DIR / "_roots.txt"

# Ensure xai/scripts is on sys.path so we can import the LLM router.
_scripts = str(XAI / "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

# Load .env the same way every other xai script does.
_ENV = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if _ENV.exists():
    for _line in _ENV.read_text().splitlines():
        if "=" in _line and not _line.strip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

# ── Skip dirs for language detection ──────────────────────────────────────────
_SKIP_DIRS = {".git", "node_modules", "__pycache__", "dist", "build", ".mypy_cache",
              ".pytest_cache", ".tox", "venv", "venv_x", ".venv", ".env", "site-packages"}

# ── Registry I/O ──────────────────────────────────────────────────────────────

def load_registry() -> dict:
    """Load the registry from disk. Returns {"updated":"...", "projects":{...}}.

    Fail-soft: returns an empty registry if the file is missing or unparseable.
    """
    try:
        return json.loads(REGISTRY_PATH.read_text())
    except Exception:
        return {"updated": "", "projects": {}}


def _save_registry(reg: dict) -> None:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    reg["updated"] = datetime.now().isoformat()
    REGISTRY_PATH.write_text(json.dumps(reg, indent=2, default=str))


# ── Pure-Python introspection ──────────────────────────────────────────────────

def _top_extensions(root: Path, max_files: int = 2000) -> list[str]:
    """Return the top 6 file extensions (no dot) by count, skipping skip dirs."""
    counts: dict[str, int] = {}
    seen = 0
    for p in root.rglob("*"):
        if seen >= max_files:
            break
        # Skip blacklisted directory names anywhere in the path
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.is_file() and p.suffix:
            ext = p.suffix.lstrip(".")
            counts[ext] = counts.get(ext, 0) + 1
            seen += 1
    return [ext for ext, _ in sorted(counts.items(), key=lambda x: -x[1])[:6]]


def _agentic_flags(root: Path) -> dict:
    """Detect agentic-shape flags with cheap file-system checks."""
    has_agents = (
        (root / "AGENTS.md").exists()
        or (root / "CLAUDE.md").exists()
        or (root / "agents").is_dir()
    )
    has_skills = (
        (root / ".claude" / "skills").is_dir()
        or (root / "skills").is_dir()
    )
    # has_loops: files named *loop* or grep for /loop usage (limit to small text files)
    has_loops = bool(list(root.glob("**/scripts/*loop*"))) or bool(list(root.glob("**/*loop*.py")))
    if not has_loops:
        # Cheap grep: search *.py *.md files for "/loop" — cap at 500 files
        count = 0
        for p in root.rglob("*.py"):
            if count > 500:
                break
            if any(part in _SKIP_DIRS for part in p.parts):
                continue
            try:
                if "/loop" in p.read_text(errors="ignore"):
                    has_loops = True
                    break
            except Exception:
                pass
            count += 1

    has_tests = (root / "tests").is_dir() or bool(list(root.glob("**/*_test.py"))[:1]) or bool(list(root.glob("**/test_*.py"))[:1])

    has_orchestrator = (
        bool(list(root.glob("**/orchestrat*"))[:1])
    )

    return {
        "has_agents": has_agents,
        "has_skills": has_skills,
        "has_loops": has_loops,
        "has_tests": has_tests,
        "has_orchestrator": has_orchestrator,
    }


# Frontend signals: file extensions and config markers that indicate a UI surface.
_UI_EXTS = {"tsx", "jsx", "vue", "svelte", "css", "scss", "html"}
_UI_MARKERS = (
    "index.html", "vite.config.ts", "vite.config.js", "tailwind.config.js",
    "tailwind.config.ts", "next.config.js", "svelte.config.js",
)
# Conventional names for distinct UI sub-surfaces inside one repo.
_UI_SURFACE_DIRS = ("ui", "frontend", "web", "webapp", "client", "admin",
                    "extension", "dashboard", "site", "www", "app")


def _ui_surfaces(root: Path) -> dict:
    """Detect whether a project has a UI and enumerate its distinct surfaces.

    Pure-Python, cheap: looks for frontend file extensions, build-tool markers,
    and conventionally-named sub-surface directories (ui/, admin/, extension/…).
    Returns {"has_ui": bool, "surfaces": [names]}. Surfaces let the assessment
    layer say "applies to TBMM Admin AND TBMM Extension", not just "TBMM".
    """
    surfaces: list[str] = []
    has_ui = False

    # Marker files anywhere shallow (root + one level) flag a UI build.
    for marker in _UI_MARKERS:
        if (root / marker).exists():
            has_ui = True
            break

    # Conventionally-named sub-surface dirs that actually contain frontend code.
    for name in _UI_SURFACE_DIRS:
        d = root / name
        if not d.is_dir() or any(part in _SKIP_DIRS for part in d.parts):
            continue
        has_frontend = (
            any((d / m).exists() for m in _UI_MARKERS)
            or any(p.suffix.lstrip(".") in _UI_EXTS
                   for p in list(d.rglob("*"))[:400]
                   if p.is_file() and not any(part in _SKIP_DIRS for part in p.parts))
        )
        if has_frontend:
            has_ui = True
            surfaces.append(name)

    # Fall back to extension scan if no marker/surface but UI files are present.
    if not has_ui:
        exts = set(_top_extensions(root))
        if exts & _UI_EXTS:
            has_ui = True

    return {"has_ui": has_ui, "surfaces": surfaces}


def _read_file_head(path: Path, max_chars: int) -> str:
    try:
        return path.read_text(errors="ignore")[:max_chars]
    except Exception:
        return ""


def _last_active(root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "log", "-1", "--format=%cI"],
            capture_output=True, text=True, timeout=10,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except Exception:
        return ""


def _find_readme(root: Path) -> str:
    for name in ("README.md", "readme.md", "README.txt", "README"):
        p = root / name
        if p.exists():
            return _read_file_head(p, 3000)
    return ""


def _find_agent_docs(root: Path) -> str:
    for name in ("CLAUDE.md", "AGENTS.md"):
        p = root / name
        if p.exists():
            return _read_file_head(p, 2000)
    return ""


def _find_manifest_keys(root: Path) -> list[str]:
    """Extract top-level keys from package.json or pyproject.toml if present."""
    keys: list[str] = []
    for fname in ("package.json", "pyproject.toml"):
        p = root / fname
        if p.exists():
            try:
                text = p.read_text(errors="ignore")
                keys.append(fname)
                # Extract name / description from package.json
                if fname == "package.json":
                    data = json.loads(text)
                    if data.get("name"):
                        keys.append(f"name:{data['name']}")
                    if data.get("description"):
                        keys.append(f"desc:{data['description'][:80]}")
            except Exception:
                pass
    return keys


def _introspect(root: Path) -> dict:
    """Pure-Python profile — no LLM needed."""
    name = root.name
    flags = _agentic_flags(root)
    ui = _ui_surfaces(root)
    return {
        "name": name,
        "path": str(root),
        "last_active": _last_active(root),
        "languages": _top_extensions(root),
        "readme": _find_readme(root),
        "agent_docs": _find_agent_docs(root),
        "manifest_keys": _find_manifest_keys(root),
        **flags,
        **ui,
    }


# ── LLM profile ───────────────────────────────────────────────────────────────

def _llm_profile(intro: dict) -> dict:
    """Call the balanced LLM tier to produce a thin project profile.

    Returns the parsed JSON dict, or an empty dict on any failure (the caller
    merges it with the introspection-only profile, leaving purpose="").
    """
    try:
        from llm_router import call_llm
        from _extract_common import parse_json_response
    except ImportError as e:
        print(f"  [scan] LLM import failed: {e} — using introspection only", file=sys.stderr)
        return {}

    readme = (intro.get("readme") or "")[:1500]
    agent_docs = (intro.get("agent_docs") or "")[:1000]
    manifest = ", ".join(intro.get("manifest_keys") or [])
    languages = ", ".join(intro.get("languages") or [])
    flags_summary = ", ".join(
        k.replace("has_", "")
        for k in ("has_agents", "has_skills", "has_loops", "has_tests", "has_orchestrator")
        if intro.get(k)
    ) or "none"

    system = (
        "Profile a software project so new tools/skills/techniques can be matched to it. "
        "Output ONLY JSON, no markdown fences, no explanation."
    )
    user = f"""Project name: {intro["name"]}
Languages: {languages}
Agentic shape: {flags_summary}
Manifest: {manifest}

README (first 1500 chars):
{readme}

Agent/CLAUDE docs (first 1000 chars):
{agent_docs}

Output JSON with exactly these keys (no extras):
{{
  "purpose": "<1-2 sentences describing what the project does>",
  "stack": ["python", "flask"],
  "domains": ["ai-agents"],
  "keywords": ["agent", "router", "knowledge-base"],
  "current_needs": ["<a gap ACTUALLY STATED in the README/AGENTS/ROADMAP, an open TODO/FIXME, or a recent commit subject — do NOT invent a plausible-sounding gap; return [] if none is stated>"],
  "non_goals": ["<what this project explicitly is NOT / refuses to become — from a README/AGENTS 'non-goals'/'out of scope' section if present; [] if none stated>"]
}}"""

    raw = call_llm("balanced", system, user, max_tokens=400)
    if not raw:
        print(f"  [scan] LLM returned empty for {intro['name']}", file=sys.stderr)
        return {}
    parsed = parse_json_response(raw)
    if not isinstance(parsed, dict):
        print(f"  [scan] LLM JSON parse failed for {intro['name']}: {raw[:200]}", file=sys.stderr)
        return {}
    return parsed


# ── Merge into a registry entry ───────────────────────────────────────────────

def _build_entry(intro: dict, llm: dict, existing: dict | None = None,
                 force_overwrite: bool = False) -> dict:
    """Merge introspection + LLM profile into a registry entry dict.

    Preserves owner_edited=True and owner-written fields if they exist.
    """
    entry: dict = {
        "path": intro["path"],
        "name": intro["name"],
        "purpose": llm.get("purpose") or "",
        "stack": llm.get("stack") or [],
        "domains": llm.get("domains") or [],
        "keywords": llm.get("keywords") or [],
        "current_needs": llm.get("current_needs") or [],
        # non_goals is the only hard-reject lever in assessment — make it durable:
        # write the LLM's, but never wipe an existing value with an empty one (P4).
        "non_goals": llm.get("non_goals") or (existing or {}).get("non_goals") or [],
        "languages": intro["languages"],
        "last_active": intro["last_active"],
        "has_agents": intro["has_agents"],
        "has_skills": intro["has_skills"],
        "has_loops": intro["has_loops"],
        "has_tests": intro["has_tests"],
        "has_orchestrator": intro["has_orchestrator"],
        "has_ui": intro.get("has_ui", False),
        "surfaces": intro.get("surfaces", []),
        "owner_edited": False,
    }
    # If the owner has edited this entry, preserve their overrides — unless
    # the caller explicitly targeted this project with --refresh NAME (force_overwrite=True).
    if existing and existing.get("owner_edited") and not force_overwrite:
        entry["owner_edited"] = True
        for field in ("purpose", "current_needs", "non_goals"):
            if existing.get(field):
                entry[field] = existing[field]
    return entry


# ── Root-scanning logic ────────────────────────────────────────────────────────

def _parse_roots() -> list[Path]:
    """Read projects/_roots.txt and expand ~ paths."""
    if not ROOTS_PATH.exists():
        return []
    roots = []
    for line in ROOTS_PATH.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        roots.append(Path(line).expanduser())
    return roots


def _find_scannable(root: Path) -> list[Path]:
    """Return the list of scannable project directories under a root.

    If root itself has a .git, it IS the project. Otherwise, find immediate
    sub-directories (depth 1) that have a .git or a CLAUDE.md/AGENTS.md.
    """
    if not root.exists():
        print(f"  [scan] root does not exist: {root}", file=sys.stderr)
        return []
    # If root itself is a git repo or has agent docs, treat it as the project.
    if (root / ".git").exists() or (root / "CLAUDE.md").exists() or (root / "AGENTS.md").exists():
        return [root]
    # Otherwise scan immediate children.
    candidates = []
    try:
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith("."):
                continue
            if (child / ".git").exists() or (child / "CLAUDE.md").exists() or (child / "AGENTS.md").exists():
                candidates.append(child)
    except PermissionError:
        pass
    return candidates


def scan(roots: list[Path] | None = None, refresh: bool = False,
         refresh_name: str | None = None) -> dict:
    """Scan roots and update the registry.

    roots: list of Path to scan. Defaults to paths from _roots.txt.
    refresh: if True, re-scan all projects (including already-registered ones).
    refresh_name: re-scan only this project name (takes precedence over refresh).

    Returns the updated registry dict.
    """
    if roots is None:
        roots = _parse_roots()

    reg = load_registry()
    projects = reg.get("projects") or {}

    for root in roots:
        dirs = _find_scannable(root)
        for project_dir in dirs:
            name = project_dir.name
            existing = projects.get(name)

            # Skip protection: owner_edited + not targeted
            if existing and existing.get("owner_edited") and not (
                refresh or (refresh_name and refresh_name == name)
            ):
                print(f"  [scan] skip {name} (owner_edited=true)", file=sys.stderr)
                continue

            # Skip already-registered unless refresh was requested
            if existing and not refresh and not (refresh_name and refresh_name == name):
                print(f"  [scan] skip {name} (already registered; use --refresh)", file=sys.stderr)
                continue

            # force_overwrite=True when this specific project was explicitly targeted
            force = bool(refresh_name and refresh_name == name)
            print(f"  [scan] profiling {name} at {project_dir}…", file=sys.stderr)
            intro = _introspect(project_dir)
            llm = _llm_profile(intro)
            entry = _build_entry(intro, llm, existing, force_overwrite=force)
            projects[name] = entry
            print(f"  [scan] done {name}: purpose={entry['purpose'][:60]!r} "
                  f"agents={entry['has_agents']} loops={entry['has_loops']}",
                  file=sys.stderr)

    reg["projects"] = projects
    _save_registry(reg)
    write_all_profiles(projects)
    return reg


def write_all_profiles(projects: dict | None = None) -> int:
    """Draft projects/<name>/profile.md for each registry entry (ADR-0002 LENS).

    Owner-curated profiles (owner_edited: true) are preserved. Returns count written.
    """
    try:
        import project_intel
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import project_intel
    if projects is None:
        projects = (load_registry().get("projects") or {})
    written = 0
    for name, proj in projects.items():
        if project_intel.write_profile(name, proj):
            written += 1
        project_intel.ensure_memory(name)
    return written


# ── Module API ─────────────────────────────────────────────────────────────────

def discover_candidates(depth: int = 2) -> list[Path]:
    """Find candidate repos under ~ (depth 1-2) that have a .git dir.

    Prints results but does NOT add them to the registry.
    """
    home = Path.home()
    candidates: list[Path] = []
    _seen: set[str] = set()

    # Gather registered paths so we can mark them
    reg = load_registry()
    registered_paths = {str(Path(p["path"]).resolve()) for p in reg.get("projects", {}).values()}

    for d in sorted(home.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        key = str(d.resolve())
        if key not in _seen and (d / ".git").exists():
            _seen.add(key)
            candidates.append(d)
        if depth >= 2:
            try:
                for sub in sorted(d.iterdir()):
                    if not sub.is_dir() or sub.name.startswith("."):
                        continue
                    sub_key = str(sub.resolve())
                    if sub_key not in _seen and (sub / ".git").exists():
                        _seen.add(sub_key)
                        candidates.append(sub)
            except PermissionError:
                pass
    return [c for c in candidates if str(c.resolve()) not in registered_paths]


# Source-keyword vocab that signals a UI/frontend item. A bookmark like the
# CSS glass-refraction one keyword-matches none of a media app's domain words
# (torbox/tmdb/jackett), so keyword overlap alone would filter out the very
# projects it applies to. When the source is UI-flavored we union in every
# has_ui project so the assessment LLM gets to judge them.
_UI_SIGNAL_KEYWORDS = {
    "ui", "ux", "frontend", "front-end", "css", "scss", "html", "glass",
    "glassmorphism", "design", "animation", "motion", "component", "widget",
    "layout", "theme", "dark-mode", "react", "vue", "svelte", "tailwind",
    "shader", "webgl", "svg", "refraction", "blur", "gradient", "typography",
    "button", "modal", "drawer", "dashboard", "responsive", "interface",
}

# Generic agentic-shape vocab that matches EVERY registered project (they're all
# agentic) and therefore can't discriminate between them — excluded from prefilter
# scoring so a source about "agents" doesn't tie-match all three projects (P4).
_GENERIC_SHAPE_VOCAB = {
    "agent", "agents", "agentic", "orchestrator", "orchestration", "skill",
    "skills", "loop", "loops", "subagent", "subagents", "framework", "tool",
    "tools", "ai", "llm", "automation", "workflow",
}


def prefilter_projects(keywords: list[str], top_n: int = 3) -> list[str]:
    """Rank registry projects by keyword/domain/stack overlap, return top_n names.

    Used by Phase 2 to fan-out assessment to the most-relevant projects.
    Returns a list of project names (not paths), sorted by match score desc.

    UI-aware: if the source keywords signal a frontend item, every project with
    has_ui=True is guaranteed a candidate slot (the assessment LLM then judges
    real fit per-surface), even when no literal keyword overlaps.
    """
    reg = load_registry()
    projects = reg.get("projects") or {}
    if not projects:
        return []

    kw_lower = [k.lower() for k in keywords]
    is_ui_source = bool(set(kw_lower) & _UI_SIGNAL_KEYWORDS)
    # Match only on SPECIFIC terms — generic agentic-shape words can't tell the
    # projects apart and were the main source of mis-routing (P4).
    specific_kws = [k for k in kw_lower if k not in _GENERIC_SHAPE_VOCAB]
    scored: list[tuple[int, str]] = []

    for name, proj in projects.items():
        score = 0
        # Fields to match against
        fields = (
            list(proj.get("keywords") or [])
            + list(proj.get("domains") or [])
            + list(proj.get("stack") or [])
            + [(proj.get("purpose") or "")]
            + list(proj.get("current_needs") or [])
        )
        text = " ".join(f.lower() for f in fields if isinstance(f, str))
        for kw in specific_kws:
            if kw in text:
                score += 1
        # Down-rank when the source matches THIS project's NON-GOALS — an idea
        # serving a stated non-goal is a poor fit, not a candidate (P4).
        non_goal_text = " ".join(g.lower() for g in (proj.get("non_goals") or [])
                                 if isinstance(g, str))
        if non_goal_text:
            for kw in specific_kws:
                if kw in non_goal_text:
                    score -= 1
        # UI sources get a guaranteed floor for projects that actually have a UI.
        if is_ui_source and proj.get("has_ui"):
            score = max(score, 1)
        scored.append((score, name))

    scored.sort(key=lambda x: -x[0])
    # Zero positive overlap → retain-as-knowledge ([]); never silently route to an
    # arbitrary insertion-order project (P4). assess_source's own fallback decides
    # whether to fan out to all projects when this is empty.
    return [name for sc, name in scored[:top_n] if sc > 0]


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="xAI project registry scanner")
    ap.add_argument("--refresh", nargs="?", const="__all__", default=None,
                    metavar="NAME",
                    help="re-scan all (no arg) or a specific project NAME")
    ap.add_argument("--discover", action="store_true",
                    help="print candidate repos under ~ (depth 1-2), don't add to registry")
    ap.add_argument("--list", action="store_true",
                    help="print registered projects (name + purpose)")
    ap.add_argument("--detect-ui", action="store_true", dest="detect_ui",
                    help="backfill has_ui/surfaces on existing entries (pure-python, no LLM)")
    ap.add_argument("--profiles", action="store_true",
                    help="(re)draft projects/<name>/profile.md + memory.md from the registry (no LLM)")
    args = ap.parse_args()

    if args.profiles:
        n = write_all_profiles()
        reg = load_registry()
        print(f"Wrote {n} profile(s) + ensured memory ledgers for "
              f"{len(reg.get('projects') or {})} project(s).")
        return

    if args.detect_ui:
        reg = load_registry()
        projects = reg.get("projects") or {}
        if not projects:
            print("No projects registered. Run scan_projects.py first.")
            return
        for name, proj in projects.items():
            root = Path(proj.get("path") or "").expanduser()
            if not root.is_dir():
                print(f"  {name}: path missing ({root}) — skipped")
                continue
            ui = _ui_surfaces(root)
            proj["has_ui"] = ui["has_ui"]
            proj["surfaces"] = ui["surfaces"]
            surf = (", surfaces=" + ", ".join(ui["surfaces"])) if ui["surfaces"] else ""
            print(f"  {name}: has_ui={ui['has_ui']}{surf}")
        _save_registry(reg)
        print(f"Backfilled UI signals on {len(projects)} project(s).")
        return

    if args.discover:
        candidates = discover_candidates()
        if not candidates:
            print("No unregistered candidate repos found under ~/")
        else:
            print(f"Candidate repos (not yet registered, {len(candidates)} found):")
            for c in candidates:
                git_head = ""
                try:
                    r = subprocess.run(["git", "-C", str(c), "log", "-1", "--format=%s"],
                                       capture_output=True, text=True, timeout=5)
                    git_head = r.stdout.strip()[:60] if r.returncode == 0 else ""
                except Exception:
                    pass
                print(f"  {c}  {git_head}")
        return

    if args.list:
        reg = load_registry()
        projects = reg.get("projects") or {}
        if not projects:
            print("No projects registered. Run scan_projects.py to scan.")
            return
        print(f"Registered projects ({len(projects)}):")
        for name, proj in sorted(projects.items(), key=lambda x: x[1].get("last_active") or "", reverse=True):
            flags = " ".join(
                f for f, k in [("🤖", "has_agents"), ("⚙️", "has_skills"),
                                ("🔁", "has_loops"), ("✅", "has_tests")]
                if proj.get(k)
            )
            print(f"  {name}  {flags}")
            print(f"    {proj.get('purpose') or '(no purpose yet)'}")
        return

    # Default: scan
    refresh_all = args.refresh == "__all__"
    refresh_name = None if (args.refresh is None or refresh_all) else args.refresh
    reg = scan(refresh=refresh_all, refresh_name=refresh_name)
    projects = reg.get("projects") or {}
    print(f"Registry updated: {len(projects)} project(s) registered.")
    for name, proj in projects.items():
        print(f"  {name}: {proj.get('purpose')[:80] if proj.get('purpose') else '(no purpose)'}")


if __name__ == "__main__":
    main()
