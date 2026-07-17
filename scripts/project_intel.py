#!/usr/bin/env python3.11
"""project_intel.py — Per-project intelligence model (ADR-0002).

Two distilled artifacts live in the vault per project (NOT a copy of the repo —
the repo's own CLAUDE.md/AGENTS.md stays the build-truth):

  xai/projects/<name>/
    profile.md   — the LENS: purpose, stack, surfaces, current_needs, NON-GOALS,
                   and a short architecture excerpt. Scanner-drafted, owner-curated.
    memory.md    — append-only LEDGER: each idea assessed for this project →
                   fit score → intervention → status → why. Per-project memory so
                   the assessor stops re-suggesting rejected ideas and learns taste.

Why this exists: assess_source used to make the headless Claude agent *Read* files
from each candidate project on every bookmark — a multi-turn, token-heavy loop
(~80-90% of per-bookmark tokens). Injecting a pre-distilled profile digest as text
collapses that to near single-shot. See ADR-0002.

Pure stdlib. Used by scan_projects (writes profiles), assess_source (reads
profile+memory, appends assessment rows), record_feedback (appends outcomes).
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
PROJECTS_DIR = XAI / "projects"


def profile_path(name: str) -> Path:
    return PROJECTS_DIR / name / "profile.md"


def memory_path(name: str) -> Path:
    return PROJECTS_DIR / name / "memory.md"


# ── Front-matter helpers (tiny, dependency-free) ──────────────────────────────

def _read_frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    fm: dict = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm


def is_owner_edited(name: str) -> bool:
    """profile.md with owner_edited: true is protected from scanner overwrite."""
    p = profile_path(name)
    if not p.exists():
        return False
    return _read_frontmatter(p.read_text(errors="ignore")).get("owner_edited", "").lower() == "true"


# ── Profile (the LENS) ────────────────────────────────────────────────────────

def _repo_excerpt(root: Path, max_chars: int = 700) -> tuple[str, str]:
    """Short architecture excerpt from the repo's own docs (README / CLAUDE.md)."""
    for name in ("README.md", "readme.md", "CLAUDE.md", "AGENTS.md", "README"):
        p = root / name
        if p.exists():
            try:
                body = p.read_text(errors="ignore")
                # Drop a leading frontmatter block and markdown H1 noise.
                body = re.sub(r"^---\n.*?\n---\n", "", body, flags=re.S)
                body = body.strip()
                return (body[:max_chars] + ("…" if len(body) > max_chars else ""), name)
            except Exception:
                pass
    return ("", "")


_LAYOUT_SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "_archive",
                "dist", "build", ".next", "data", "test-results", ".claude",
                # archive/scratch dirs whose stale HTML used to masquerade as the
                # live UI in profiles (e.g. xai named _preview_tmp/*.html) (P4)
                "_preview_tmp", "catchup_archive", "HANDOVER_archive", "ui-redesign"}
_UI_EXT = {".jsx", ".tsx", ".html", ".css", ".vue", ".svelte"}
# Server entrypoints that ARE the UI surface when a project renders inline HTML
# from Python (e.g. xai's ui/app.py Flask cockpit) — no .html/.jsx files exist (P4).
_UI_SERVER_FILES = {"app.py", "server.py", "main.py", "cockpit.py"}


def _repo_layout(root: Path, max_dirs: int = 14, max_ui_files: int = 12) -> list[str]:
    """Real file layout so adoption packages name REAL paths, not invented
    conventional ones (e.g. TBMM's frontend is static/design/*.jsx, not
    frontend/src/). Top-level dirs + where the UI source actually lives."""
    if not root.is_dir():
        return []
    try:
        all_dirs = sorted(d.name for d in root.iterdir()
                          if d.is_dir() and d.name not in _LAYOUT_SKIP
                          and not d.name.startswith("."))
        # Live source dirs first — alphabetical order would surface design
        # archives ("App Reference", "TBMM Neon Design") before static/src.
        priority = ["src", "static", "templates", "frontend", "app", "ui",
                    "components", "scripts", "lib", "server", "api"]
        dirs = ([d for d in priority if d in all_dirs]
                + [d for d in all_dirs if d not in priority])[:max_dirs]
        # UI source lives in real UI dirs — NOT in content buckets (a stray
        # implementation/*/verify.html is a generated artifact, not the UI) (P4).
        ui_dir_names = {"ui", "static", "templates", "frontend", "app",
                        "components", "src", "public", "web", "client"}
        ui_search_dirs = [d for d in dirs if d in ui_dir_names]
        ui_files: list[str] = []
        for d in ui_search_dirs:
            for p in sorted((root / d).rglob("*")):
                if len(ui_files) >= max_ui_files:
                    break
                if (p.is_file() and p.suffix in _UI_EXT
                        and not any(s in p.parts for s in _LAYOUT_SKIP)):
                    ui_files.append(str(p.relative_to(root)))
            if len(ui_files) >= max_ui_files:
                break
        # No frontend source files? A server entrypoint inside a UI dir IS the UI
        # surface (e.g. xai's ui/app.py renders the cockpit from Python).
        if not ui_files:
            for d in ui_search_dirs:
                for fname in sorted(_UI_SERVER_FILES):
                    p = root / d / fname
                    if p.is_file() and not any(s in p.parts for s in _LAYOUT_SKIP):
                        ui_files.append(str(p.relative_to(root)))
                        break
                if ui_files:
                    break
        lines = [f"- Top-level dirs: {', '.join(dirs) or '—'}"]
        if ui_files:
            lines.append(f"- UI source lives in: {', '.join(ui_files)}")
        return lines
    except Exception:
        return []


def render_profile(name: str, proj: dict) -> str:
    """Render profile.md markdown from a registry entry (+ live repo excerpt).

    Deterministic, no LLM — owner curates afterward by setting owner_edited: true.
    """
    root = Path(proj.get("path") or "").expanduser()
    excerpt, src = _repo_excerpt(root) if root.is_dir() else ("", "")
    flags = [lbl for flag, lbl in [
        ("has_ui", "ui"), ("has_agents", "agents"), ("has_skills", "skills"),
        ("has_loops", "loops"), ("has_tests", "tests"), ("has_orchestrator", "orchestrator"),
    ] if proj.get(flag)]
    surfaces = proj.get("surfaces") or []
    needs = proj.get("current_needs") or []
    non_goals = proj.get("non_goals") or []

    lines = [
        "---",
        f"name: {name}",
        "kind: project-profile",
        f"updated: {date.today().isoformat()}",
        "owner_edited: false",
        "---",
        "",
        f"# {name} — project profile",
        "",
        "> Distilled LENS for routing incoming ideas. Build-truth lives in the "
        f"repo's own CLAUDE.md/AGENTS.md ({proj.get('path','?')}).",
        "",
        f"- **Purpose:** {proj.get('purpose') or '(unknown)'}",
        f"- **Stack:** {', '.join(proj.get('stack') or []) or '—'}",
        f"- **Domains:** {', '.join(proj.get('domains') or []) or '—'}",
        f"- **Languages:** {', '.join(proj.get('languages') or []) or '—'}",
        f"- **UI surfaces:** {', '.join(surfaces) or ('yes' if proj.get('has_ui') else 'none')}",
        f"- **Agentic shape:** {', '.join(flags) or 'none detected'}",
        f"- **Keywords:** {', '.join(proj.get('keywords') or []) or '—'}",
        "",
        "## Current needs",
        *([f"- {n}" for n in needs] or ["- (none stated)"]),
        "",
        "## NON-GOALS (hard reject — an idea serving only these must score low)",
        *([f"- {g}" for g in non_goals] or ["- (none stated)"]),
        "",
    ]
    layout = _repo_layout(root) if root.is_dir() else []
    if layout:
        lines += ["## Layout (real paths — never invent conventional ones)",
                  *layout, ""]
    if excerpt:
        lines += [f"## Architecture (excerpt from {src})", "", "```", excerpt, "```", ""]
    return "\n".join(lines)


def write_profile(name: str, proj: dict, force: bool = False) -> Path | None:
    """Write projects/<name>/profile.md unless owner-curated (owner_edited: true).

    force=True overwrites even owner-edited files.
    """
    if is_owner_edited(name) and not force:
        return None
    p = profile_path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_profile(name, proj))
    return p


def read_profile(name: str) -> str | None:
    """Return the profile.md body (frontmatter stripped) or None if absent."""
    p = profile_path(name)
    if not p.exists():
        return None
    text = p.read_text(errors="ignore")
    return re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S).strip()


# ── Memory (the LEDGER) ───────────────────────────────────────────────────────

_MEM_HEADER = (
    "---\n"
    "name: {name}\n"
    "kind: project-memory\n"
    "updated: {today}\n"
    "---\n\n"
    "# {name} — assessment & decision ledger\n\n"
    "> Append-only. Each row is an idea assessed for this project: fit, intervention,\n"
    "> status (assessed / adopted / skipped), and why. The assessor reads recent rows\n"
    "> to avoid re-suggesting rejected ideas and to bias future fit (ADR-0002).\n\n"
    "| date | idea | fit | intervention | status | why |\n"
    "|---|---|---|---|---|---|\n"
)


def ensure_memory(name: str) -> Path:
    p = memory_path(name)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_MEM_HEADER.format(name=name, today=date.today().isoformat()))
    return p


def _clean_cell(s: str, limit: int = 140) -> str:
    s = re.sub(r"\s+", " ", str(s or "").replace("|", "/")).strip()
    return s[:limit]


def append_memory(name: str, idea: str, fit, intervention: str,
                  status: str, why: str = "") -> Path:
    """Append one ledger row. Idempotent-ish: collapses an existing row for the
    same (idea, status) so re-assessing doesn't pile duplicates."""
    p = ensure_memory(name)
    row = (f"| {date.today().isoformat()} | {_clean_cell(idea,80)} | {fit} | "
           f"{_clean_cell(intervention,24)} | {_clean_cell(status,16)} | {_clean_cell(why)} |")
    text = p.read_text(errors="ignore")
    # Drop a prior row with the same idea + status to keep the ledger tidy.
    pat = re.compile(r"^\|\s*[\d-]+\s*\|\s*" + re.escape(_clean_cell(idea, 80)) +
                     r"\s*\|.*\|\s*" + re.escape(_clean_cell(status, 16)) + r"\s*\|.*$",
                     re.M)
    text = pat.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text).rstrip() + "\n" + row + "\n"
    p.write_text(text)
    return p


def recent_memory(name: str, limit: int = 8) -> str:
    """Return the last `limit` ledger rows as a markdown table, or '' if none."""
    p = memory_path(name)
    if not p.exists():
        return ""
    rows = [ln for ln in p.read_text(errors="ignore").splitlines()
            if ln.startswith("| ") and not ln.startswith("| date")
            and not ln.startswith("|---")]
    if not rows:
        return ""
    tail = rows[-limit:]
    return ("| date | idea | fit | intervention | status | why |\n"
            "|---|---|---|---|---|---|\n" + "\n".join(tail))
