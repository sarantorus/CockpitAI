"""
lint_package.py — verify generated docs reference REAL paths
============================================================
E2E validation (glass→TBMM, 2026-06-09) showed adoption packages can invent
conventional file layouts. The profile Layout fix makes that unlikely; this
linter makes it IMPOSSIBLE to ship silently: after a package or master prompt
is generated, every repo-relative path it references is checked against the
target project on disk.

Zero LLM. Returns the verdict; callers (prepare_task, master_prompt, the
cockpit) surface missing paths to the owner before the prompt is copied.

Module API:  lint_text(text, project_root) -> {ok, found, missing, checked}
             lint_package(package_path, project_root) -> same
CLI:         python3 lint_package.py --file docs/tasks/<f>.md --root ~/TBMM
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Repo-relative path tokens: at least one '/' and a known source extension,
# OR a bare well-known root file. Conservative on purpose — false "missing"
# alarms erode trust faster than a missed path.
_EXTS = r"(?:jsx|tsx|js|ts|py|css|html|md|json|svelte|vue|sh|yml|yaml|toml)"
_PATH_RE = re.compile(rf"\b((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.{_EXTS})\b")
_BARE_FILES = {"CLAUDE.md", "AGENTS.md", "README.md", "TEST_PLAN.md",
               "package.json", "requirements.txt", "vite.config.js"}
# Paths the doc legitimately references outside the target repo (vault docs,
# generic examples) — anything under these prefixes is skipped.
_SKIP_PREFIXES = ("docs/", "knowledge/", "must_try/", "tasks/", "implementation/",
                  "checkins/", "projects/", "tools/", "scripts/llm_router",
                  "node_modules/", "path/to/", "your/", "example/")


def _candidates(text: str) -> set[str]:
    out = set()
    for m in _PATH_RE.finditer(text):
        p = m.group(1).lstrip("./")
        if p.startswith(_SKIP_PREFIXES) or p.count("/") > 6:
            continue
        out.add(p)
    for f in _BARE_FILES:
        if re.search(rf"(?<![\w/]){re.escape(f)}\b", text):
            out.add(f)
    return out


def lint_text(text: str, project_root: Path) -> dict:
    root = Path(project_root).expanduser()
    if not root.is_dir():
        return {"ok": True, "skipped": f"project root not on disk: {root}",
                "found": [], "missing": [], "checked": 0}
    cands = _candidates(text)
    found, missing = [], []
    for rel in sorted(cands):
        # Absolute paths (vault docs etc.) lose their leading slash in the
        # regex capture — check them as absolute, not repo-relative.
        if Path("/" + rel).exists():
            found.append("/" + rel)
        elif (root / rel).exists():
            found.append(rel)
        elif "/" not in rel and (any(root.glob(f"*/{rel}")) or any(root.glob(f"*/*/{rel}"))):
            # Bare well-known files (TEST_PLAN.md, …) may live one or two
            # levels deep (e.g. docs/operations/TEST_PLAN.md).
            found.append(rel)
        else:
            missing.append(rel)
    return {"ok": not missing, "found": found, "missing": missing,
            "checked": len(cands)}


def lint_package(package_path: Path, project_root: Path) -> dict:
    p = Path(package_path)
    if not p.exists():
        return {"ok": False, "error": f"package not found: {p}",
                "found": [], "missing": [], "checked": 0}
    return lint_text(p.read_text(errors="ignore"), project_root)


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify a generated doc references real repo paths")
    ap.add_argument("--file", required=True)
    ap.add_argument("--root", required=True, help="target project root")
    args = ap.parse_args()
    r = lint_package(Path(args.file), Path(args.root))
    print(json.dumps(r, indent=2))
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
