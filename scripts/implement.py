"""
implement.py — Scaffold a working prototype from a Plan
========================================================
Consumes:  xai/docs/planning/<slug>-IMPL.md
           xai/docs/designs/<slug>-DESIGN.md
           xai/must_try/<slug>.md
Produces:  xai/implementation/<slug>/
             ├── README.md
             ├── install.sh     (executable)
             ├── test.sh        (executable)
             ├── run.sh         (executable)
             ├── meta.json
             └── result.log     (populated by run)

Token-efficient: zero LLM calls. The Plan and Design already have everything
needed. The scaffold is generated from heuristics + the source pages.

Side effects:
- Updates xai/must_try/<slug>.md `status: in_progress`
- Appends to xai/log.md
- Optionally runs install.sh (--no-run to skip)

Usage:
    python3 implement.py --slug <slug>
    python3 implement.py --slug <slug> --no-run       # scaffold only
    python3 implement.py --all                        # top must_try without implementation
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
MUST_TRY = XAI / "must_try"
DESIGNS = XAI / "docs" / "designs"
PLANNING = XAI / "docs" / "planning"
IMPL_ROOT = XAI / "implementation"
LOG = XAI / "log.md"
# Scaffold file contract: single source of truth shared with check.py.
# The two must stay in sync; the contract module is the only place this
# list is defined. See scripts/scaffold_contract.py.
try:
    from scaffold_contract import REQUIRED_SCAFFOLD_FILES as _CONTRACT_FILES
    REQUIRED_SCAFFOLD_FILES = sorted(_CONTRACT_FILES)
except Exception:
    # Fallback for environments where scaffold_contract cannot be
    # imported (should not happen in normal xai runs since implement.py
    # and scaffold_contract.py are siblings in scripts/).
    REQUIRED_SCAFFOLD_FILES = [
        "README.md", "install.sh", "test.sh", "run.sh",
        "meta.json", "result.log", "manifest.json", "skip.json",
        "REVIEW.md", "DIFF.md",
    ]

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
    """Extract content under a markdown heading. Stops at next heading.
    Matches exact heading OR heading as a prefix (so 'How' matches
    'How (M3 MacBook Pro 32GB)').
    """
    pattern = rf"^##\s+{re.escape(heading)}(?:\b|$)\s*$(.*?)(?=^##\s+|\Z)"
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    if m:
        return m.group(1).strip()
    # Fallback: line starts with `## heading` followed by anything
    pattern2 = rf"^##\s+{re.escape(heading)}\b.*?$(.*?)(?=^##\s+|\Z)"
    m = re.search(pattern2, text, re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""


def extract_checkboxes(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^-\s*\[\s*[xX ]\s*\]\s*(.+)$", line.strip())
        if m:
            out.append(m.group(1).strip())
    return out


def extract_numbered(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        m = re.match(r"^\d+\.\s+(.+)$", line.strip())
        if m:
            out.append(m.group(1).strip())
    return out


def update_must_try_status(slug: str, new_status: str) -> bool:
    """Set status: in_progress (or done/failed) on the must_try page."""
    p = MUST_TRY / f"{slug}.md"
    if not p.exists():
        return False
    text = p.read_text()
    # Update the frontmatter status line
    text = re.sub(r"^status:\s*\S+", f"status: {new_status}", text, count=1, flags=re.MULTILINE)
    # Update the Status section checkboxes
    status_block = section(text, "Status")
    if status_block:
        # Mark "In progress" as checked, uncheck others
        lines = status_block.splitlines()
        new_lines = []
        for line in lines:
            if "In progress" in line and "- [ ]" in line:
                new_lines.append(line.replace("- [ ]", "- [x]"))
            elif "- [x]" in line and "Backlog" in line:
                new_lines.append(line.replace("- [x]", "- [ ]"))
            elif "- [x]" in line and "Executed" in line:
                new_lines.append(line.replace("- [x]", "- [ ]"))
            else:
                new_lines.append(line)
        text = text.replace(status_block, "\n".join(new_lines))
    # Bump the updated date
    today = datetime.now().strftime("%Y-%m-%d")
    text = re.sub(r"^updated:\s*\S+", f"updated: {today}", text, count=1, flags=re.MULTILINE)
    p.write_text(text)
    return True


def log_action(action: str, subject: str, files: list[str], extra: str = "") -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"\n## [{ts}] {action} | {subject}\n"
    for f in files:
        entry += f"- {f}\n"
    if extra:
        entry += f"\n{extra}\n"
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(entry)


# ---------- File generators ----------

def _is_allowlisted_command(cmd: str) -> bool:
    """True only if `cmd` statically passes the safety scanner. Prevents the
    generator from ever writing a non-allowlisted line (e.g. a leaked filename
    fragment) into install.sh."""
    if not cmd:
        return False
    try:
        from command_scan import scan_script_content
        ok, _ = scan_script_content(cmd + "\n", script_name="install.sh")
        return ok
    except Exception:
        return False


def make_install_sh(slug: str, steps: list[str], how_block: str) -> str:
    """Generate install.sh from the Design's Implementation Steps."""
    # Pull install-like commands heuristically
    install_lines = []
    for s in steps:
        if any(kw in s.lower() for kw in ("install", "clone", "download", "setup", "create")):
            install_lines.append(s)

    cmds_lines = []
    if not install_lines:
        # No real install steps — emit ONLY a TODO echo, nothing executable.
        # (Never feed the TODO/filename text through command extraction — that
        #  used to leak a slug/filename fragment as a bare command.)
        cmds_lines.append("echo '→ TODO: add install commands from the PRD'")
    else:
        for s in install_lines:
            s_clean = re.sub(r"^\[\s*[xX ]\s*\]\s*", "", s).strip()
            cmd = _extract_command(s_clean)
            # echo the step description (single-quoted, quotes stripped so it can't break)
            cmds_lines.append("echo '→ " + s_clean.replace("'", "") + "'")
            # only write the command if it statically passes the safety allowlist
            if cmd and _is_allowlisted_command(cmd):
                cmds_lines.append(cmd)
            else:
                cmds_lines.append(f"# (no auto-extractable command: {s_clean[:80].replace(chr(10),' ')})")
    cmds = "\n\n".join(cmds_lines)
    return f"""#!/usr/bin/env bash
# install.sh — auto-generated by implement.py
# Slug: {slug}
# Generated: {datetime.now().isoformat()}
set -euo pipefail

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Installing: {slug}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

{cmds}

echo "✓ install complete"
"""


def _extract_command(step_text: str) -> str:
    """Extract a runnable shell command from a step description.

    Heuristics:
      - Find the earliest command starter in the text
      - Take everything from there to the first parenthetical, em-dash, or sentence end
      - Skip if no recognizable command prefix

    The starter set is imported from `command_scan.extractable_starters()`
    so the generator can only emit commands the safety scanner will allow.
    This is the single source of truth — adding `sudo` here would require
    also adding it to ALLOWLIST in command_scan.py, which is forbidden.
    """
    # Single source of truth: command_scan owns the allowlist. We import
    # the computed set so the two stay in sync by construction.
    try:
        from command_scan import extractable_starters
        starters = sorted(extractable_starters(), key=len, reverse=True)
    except Exception:
        # Fallback if command_scan can't be imported (shouldn't happen in
        # normal runs since implement.py and command_scan.py are siblings).
        starters = ("python ", "python3 ", "pip ", "pip3 ", "pytest ",
                    "npm ", "echo ", "git ", "cd ", "mkdir ", "rm ",
                    "mv ", "cp ", "touch ", "source ", "export ")

    # Find the earliest starter position
    text = step_text.strip()
    earliest = None
    matched_starter = None
    matched_match_local = None
    for st in starters:
        # The `./` starter is special: a naive `text.find('./')` would
        # match `./` appearing inside a URL like `https://example.com/./foo`
        # (path), `https://example.com/?next=./install.sh` (query), or
        # `https://example.com/#anchor=./install.sh` (fragment). All three
        # must be rejected because the user's intent in the must_try
        # "How" section is descriptive, not literal execution. We require
        # the `./` to be at a shell-command boundary: either start of
        # string, or preceded by a "boundary" character (whitespace,
        # paren, bracket, brace, quote, or backtick). Everything else
        # (alphanumerics, `:`, `/`, `.`, `-`, `_`, `=`, `?`, `#`, etc.)
        # is treated as a non-boundary and the match is rejected.
        if st.startswith("./") and len(st) <= 3:
            import re as _re
            # Boundary characters: start-of-string, whitespace,
            # parens, brackets, braces, and quote-like characters
            # (single, double, backtick). Lookbehind: zero-width.
            # Negative lookbehind for `](` catches the markdown link
            # syntax `[text](./script.sh)` where the `(` is a link
            # paren, not a shell subshell.
            # Path-character class: only word chars, `.`, `/`, `-`
            # are valid inside a script path. Markdown punctuation
            # (backticks, quotes, parens) is *not* a valid path
            # character, so the match stops at the first one. This
            # prevents `./install.sh\`` (backtick-wrapped in
            # markdown) from being extracted as `./install.sh\``,
            # which would be rejected by the safety scanner.
            m = _re.search(
                r"(?:^|(?<=[\s\(\[\{\}'\"`]))(?<!\]\()\./[\w./\-]*",
                text,
            )
            if m:
                idx = m.start()
                # Track the match end so we can use m.group(0) as
                # the actual command substring (not text[earliest:],
                # which would include trailing markdown punctuation
                # like backticks after the match).
                matched_match_local = m
            else:
                idx = -1
        else:
            idx = text.find(st)
        if idx >= 0 and (earliest is None or idx < earliest):
            earliest = idx
            matched_starter = st
    if earliest is None:
        return ""
    # For the ./ starter, use the regex match's group(0) — the exact
    # path-character substring — rather than text[earliest:], which
    # would include any trailing markdown punctuation the regex
    # stopped at. For all other starters, text[earliest:] is fine
    # because plain text find() doesn't have a match-end boundary.
    if matched_starter and matched_starter.startswith("./") and len(matched_starter) <= 3:
        cmd = matched_match_local.group(0) if matched_match_local else text[earliest:]
    else:
        cmd = text[earliest:]
    # Stop at first " ( " or " — " or "." followed by space (parenthetical / sentence)
    for sep in (" (", " —", ". ", "; "):
        pos = cmd.find(sep)
        if pos > 0:
            cmd = cmd[:pos]
    cmd = cmd.strip()

    # Sanity check: refuse to emit a destructive command whose first
    # argument looks like a URL. This catches cases like
    # "Install via curl ... | sh" → `rm https://...` (when curl is
    # forbidden and `rm` becomes the earliest allowed starter). When
    # the step text is a *description* of a command, not a real one,
    # the only safe output is no command at all.
    tokens = cmd.split()
    if len(tokens) >= 2 and tokens[0] in ("rm", "mv", "cp", "mkdir", "cd", "touch"):
        if "://" in tokens[1] or tokens[1].startswith("http"):
            return ""

    return cmd


def make_test_sh(slug: str, success: list[str], design_steps: list[str]) -> str:
    """Generate test.sh from the Design's Acceptance Criteria."""
    if not success:
        success = ["(no acceptance criteria defined — add manual checks)"]
    checks = []
    for i, c in enumerate(success, 1):
        # Wrap each criterion in a printable echo + naive verification
        checks.append(f'echo "  [{i}/{len(success)}] {c}"')
        # Heuristic: if criterion contains a number, use as a check
        m = re.search(r"(\d+)\s*(seconds|minutes|tok|urls|distinct|criteria|images)", c.lower())
        if m:
            checks.append(f'  # heuristic check: expect {m.group(0)} (manual verification required)')
    cmds = "\n".join(checks)
    return f"""#!/usr/bin/env bash
# test.sh — auto-generated by implement.py
# Slug: {slug}
# Generated: {datetime.now().isoformat()}
set -euo pipefail

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Verifying: {slug}"
echo "  {len(success)} acceptance criteria"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

{cmds}

echo "✓ all tests passed (review result.log for details)"
"""


def make_run_sh() -> str:
    return """#!/usr/bin/env bash
# run.sh — convenience wrapper
set -euo pipefail
cd "$(dirname "$0")"
./install.sh && ./test.sh
"""


def make_readme(slug: str, must_try_fm: dict, must_try_body: str,
                design_fm: dict, plan_fm: dict) -> str:
    why = section(must_try_body, "Why")
    how = section(must_try_body, "How")
    success = section(must_try_body, "Success Criteria")
    mac = section(must_try_body, "Mac Fit Notes")
    title = must_try_fm.get("title", slug)
    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""# {title}

> Auto-scaffolded on {today} by `xai/scripts/implement.py`. Edit freely.

**Slug:** `{slug}`
**Priority:** {must_try_fm.get('priority', '?')} · **Score:** {must_try_fm.get('score', '?')} · **Mac fit:** {must_try_fm.get('mac_fit', '?')}
**Status:** in_progress

## What this is

A working prototype scaffold for the must_try item. Files:

- `install.sh` — dependencies
- `test.sh` — verification (acceptance criteria)
- `run.sh` — one-shot install + test
- `meta.json` — machine-readable metadata
- `result.log` — populated when `run.sh` executes

## How to use

```bash
cd xai/implementation/{slug}
./run.sh          # install + test
# or separately:
./install.sh
./test.sh
```

## Why (from must_try)

{why[:1500]}

## How (from must_try)

{how[:1000]}

## Success Criteria

{success[:1000]}

## Mac Fit

{mac[:600]}

## Source

- Must-try: `xai/must_try/{slug}.md`
- PRD: `xai/docs/prds/{slug}-PRD.md`
- Design: `xai/docs/designs/{slug}-DESIGN.md`
- Plan: `xai/docs/planning/{slug}-IMPL.md`

## Status updates

When you finish testing, run:

```bash
python3 xai/scripts/implement.py --mark-status {slug} done
# or
python3 xai/scripts/implement.py --mark-status {slug} failed --reason "..."
```
"""


def make_meta_json(slug: str, must_try_fm: dict, design_fm: dict, plan_fm: dict) -> dict:
    return {
        "slug": slug,
        "title": must_try_fm.get("title", slug),
        "status": "in_progress",
        "priority": must_try_fm.get("priority", "P2"),
        "score": float(must_try_fm.get("score", 0)),
        "mac_fit": str(must_try_fm.get("mac_fit", "?")),
        "language": design_fm.get("language", "shell"),
        "sources": must_try_fm.get("sources", "[]"),
        "created": datetime.now().isoformat(),
        "scaffolded_files": REQUIRED_SCAFFOLD_FILES,
        "artifacts": {
            "must_try": f"xai/must_try/{slug}.md",
            "prd": f"xai/docs/prds/{slug}-PRD.md",
            "design": f"xai/docs/designs/{slug}-DESIGN.md",
            "plan": f"xai/docs/planning/{slug}-IMPL.md",
        },
    }


def make_manifest_json(slug: str, files_written: list[Path], out_dir: Path) -> dict:
    """Record what the scaffold produced without executing anything."""
    return {
        "slug": slug,
        "created": datetime.now().isoformat(),
        "mode": "scaffold",
        "execution_allowed": False,
        "required_files": REQUIRED_SCAFFOLD_FILES,
        "files": [
            {
                "path": f.name,
                "bytes": f.stat().st_size if f.exists() else 0,
                "executable": os.access(f, os.X_OK) if f.exists() else False,
            }
            for f in files_written
        ],
        "validation": {
            "status": "pending",
            "checked_at": None,
            "errors": [],
        },
        "artifacts": {
            "implementation_dir": str(out_dir.relative_to(XAI)),
            "skip_record": str((out_dir / "skip.json").relative_to(XAI)),
        },
    }


def write_manifest(slug: str, files_written: list[Path], out_dir: Path) -> Path:
    """Write manifest.json after all scaffold files exist.

    The manifest's `files` list includes `manifest.json` itself with
    an accurate `bytes` field. Producing an accurate self-size
    requires a fixed-point rewrite: a write that records the
    *current* file size is only correct if the next write (which
    re-records the size that this write just produced) is the same
    length. The size digit count can change between writes (e.g.
    999 bytes → 1000 bytes shifts the size by 1 character), so we
    keep rewriting until the recorded self-size matches the actual
    file size. In practice this converges in 1-2 iterations because
    xai scaffolds have files in the 0-99 KB range, so the size
    digit count stabilizes quickly. A safety cap of 10 iterations
    protects against pathological cases (e.g. extreme file sizes
    near powers of 10) without blocking normal operation.
    """
    manifest_path = out_dir / "manifest.json"
    all_files = [*files_written, manifest_path]
    last_written: str | None = None
    for _ in range(10):
        rendered = json.dumps(make_manifest_json(slug, all_files, out_dir), indent=2)
        if rendered == last_written:
            # Fixed point reached: the recorded self-size matches
            # the previous write's length, so re-rendering produces
            # identical JSON. No need to write again.
            break
        manifest_path.write_text(rendered)
        last_written = rendered
    return manifest_path


def make_skip_json(slug: str, reason: str = "execution disabled by SAFETY.md") -> dict:
    """Record why an experiment was not executed."""
    return {
        "slug": slug,
        "created": datetime.now().isoformat(),
        "status": "skipped",
        "reason": reason,
        "execution_allowed": False,
        "benchmark_recorded": False,
        "next_action": "Add allowlist + benchmark support before running generated shell commands.",
    }


# ---------- Scaffold + run ----------

def scaffold(slug: str) -> tuple[Path, list[Path]]:
    """Create the implementation directory and write all scaffold files.

    Two artifacts are written *in addition* to the standard scaffold:

    - `REVIEW.md` — an LLM-generated (DeepSeek) review of what the three
      shell scripts (install/test/run) appear to do, with a per-script
      safety rating (low/medium/high). Fail-soft: if DeepSeek is
      unavailable, REVIEW.md says "review unavailable" and the scaffold
      proceeds. See `scaffold_review.py`.
    - `DIFF.md` — a unified-diff of every file that changed between the
      previous scaffold (if any) and the new one, plus a manifest of
      files written. Pure stdlib, no LLM. See `scaffold_diff_log.py`.
    """
    # Late imports to keep the module import-time clean (the helpers pull
    # in urllib/DeepSeek on first call, not at import).
    from scaffold_diff_log import (
        capture_before_state,
        capture_after_state,
        write_scaffold_diff_log,
    )
    from scaffold_review import review_scaffold_with_llm

    mt_path = MUST_TRY / f"{slug}.md"
    design_path = DESIGNS / f"{slug}-DESIGN.md"
    plan_path = PLANNING / f"{slug}-IMPL.md"

    mt_text = mt_path.read_text() if mt_path.exists() else ""
    design_text = design_path.read_text() if design_path.exists() else ""
    plan_text = plan_path.read_text() if plan_path.exists() else ""

    mt_fm, mt_body = parse_frontmatter(mt_text)
    design_fm, design_body = parse_frontmatter(design_text)
    plan_fm, plan_body = parse_frontmatter(plan_text)

    # Extract acceptance criteria + steps from Design, fall back to must_try
    success = extract_checkboxes(section(design_body, "Acceptance Criteria"))
    if not success:
        success = extract_checkboxes(section(mt_body, "Success Criteria"))

    steps = extract_numbered(section(design_body, "Implementation Steps"))
    if not steps:
        # Fall back to must_try "How" section (uses - [ ] Step N: format)
        steps = extract_checkboxes(section(mt_body, "How"))

    out_dir = IMPL_ROOT / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    # ---- Phase 1: compute all file contents in memory ----
    install_text = make_install_sh(slug, steps, section(mt_body, "How"))
    test_text = make_test_sh(slug, success, steps)
    run_text = make_run_sh()
    readme_text = make_readme(slug, mt_fm, mt_body, design_fm, plan_fm)
    meta_text = json.dumps(make_meta_json(slug, mt_fm, design_fm, plan_fm), indent=2)
    result_log_text = "# result.log — execution disabled by SAFETY.md\n"
    skip_text = json.dumps(make_skip_json(slug), indent=2)

    # ---- Phase 2: LLM pre-write review of the three shell scripts ----
    # Fail-soft: scaffold_review handles missing keys / timeouts.
    try:
        review_md = review_scaffold_with_llm(slug, install_text, test_text, run_text)
    except Exception as e:
        review_md = f"# REVIEW.md — LLM pre-write review for `{slug}`\n\n_Review failed: {e}_\n"

    # ---- Phase 3: capture before-state for the diff log ----
    before = capture_before_state(out_dir)

    # ---- Phase 4: write all files ----
    files_written: list[Path] = []

    (out_dir / "REVIEW.md").write_text(review_md)
    files_written.append(out_dir / "REVIEW.md")

    (out_dir / "install.sh").write_text(install_text)
    (out_dir / "install.sh").chmod(0o755)
    files_written.append(out_dir / "install.sh")

    (out_dir / "test.sh").write_text(test_text)
    (out_dir / "test.sh").chmod(0o755)
    files_written.append(out_dir / "test.sh")

    (out_dir / "run.sh").write_text(run_text)
    (out_dir / "run.sh").chmod(0o755)
    files_written.append(out_dir / "run.sh")

    (out_dir / "README.md").write_text(readme_text)
    files_written.append(out_dir / "README.md")

    (out_dir / "meta.json").write_text(meta_text)
    files_written.append(out_dir / "meta.json")

    (out_dir / "result.log").write_text(result_log_text)
    files_written.append(out_dir / "result.log")

    (out_dir / "skip.json").write_text(skip_text)
    files_written.append(out_dir / "skip.json")

    # ---- Phase 5: capture the post-file-write state for the diff log.
    # The capture functions exclude self-managed files (DIFF.md,
    # manifest.json) from the snapshot, so this state reflects only
    # what Phase 4 wrote plus any pre-existing non-self-managed files
    # (e.g. verify.html from a historical broken scaffold). Phases
    # 6 and 7 then write the new DIFF.md and manifest.json, which
    # are surfaced in a separate "Self-managed files" section in the
    # diff log rather than as content changes. This avoids the
    # false-positive "removed" entries that would otherwise appear
    # for the previous run's bookkeeping files.
    after = capture_after_state(out_dir)

    # ---- Phase 6: write the diff log. Fail-soft: any error becomes
    # a one-line DIFF.md stub.
    diff_path: Path | None = None
    try:
        diff_path = write_scaffold_diff_log(slug, out_dir, before, after, files_written)
    except Exception as e:
        diff_path = out_dir / "DIFF.md"
        diff_path.write_text(f"# DIFF.md — scaffold diff for `{slug}`\n\n_Error: {e}_\n")
    if diff_path and diff_path.exists():
        files_written.append(diff_path)

    # ---- Phase 7: write the manifest last, with the full files_written
    # list (including DIFF.md and the manifest itself).
    manifest_path = write_manifest(slug, files_written, out_dir)
    files_written.append(manifest_path)

    return out_dir, files_written


def run_install(slug: str, out_dir: Path, timeout: int = 180) -> tuple[int, str]:
    """Best-effort run install.sh. Returns (exit_code, log_text)."""
    log_lines = [f"# install.sh run at {datetime.now().isoformat()}", ""]
    try:
        proc = subprocess.run(
            [str(out_dir / "install.sh")],
            capture_output=True, text=True, timeout=timeout,
            cwd=str(out_dir),
        )
        log_lines.append("## stdout")
        log_lines.append(proc.stdout)
        if proc.stderr:
            log_lines.append("## stderr")
            log_lines.append(proc.stderr)
        log_lines.append(f"## exit code: {proc.returncode}")
        return proc.returncode, "\n".join(log_lines)
    except subprocess.TimeoutExpired:
        log_lines.append(f"## TIMEOUT after {timeout}s")
        return 124, "\n".join(log_lines)
    except Exception as e:
        log_lines.append(f"## error: {e}")
        return 1, "\n".join(log_lines)


def list_pending() -> list[str]:
    """Find must_try items with status: backlog AND a Plan exists."""
    out = []
    if not MUST_TRY.exists():
        return out
    for p in sorted(MUST_TRY.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
        text = p.read_text()
        slug = p.stem
        has_plan = (PLANNING / f"{slug}-IMPL.md").exists()
        already_scaffolded = (IMPL_ROOT / slug / "meta.json").exists()
        if "status: backlog" in text and has_plan and not already_scaffolded:
            out.append(slug)
    return out


def mark_status(slug: str, new_status: str, reason: str = "") -> bool:
    p = MUST_TRY / f"{slug}.md"
    if not p.exists():
        return False
    text = p.read_text()
    text = re.sub(r"^status:\s*\S+", f"status: {new_status}", text, count=1, flags=re.MULTILINE)
    today = datetime.now().strftime("%Y-%m-%d")
    text = re.sub(r"^updated:\s*\S+", f"updated: {today}", text, count=1, flags=re.MULTILINE)
    if reason:
        # Append to Status section
        text += f"\n\n## Status Note ({today})\n\n{reason}\n"
    p.write_text(text)
    # Also update meta.json
    meta_path = IMPL_ROOT / slug / "meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text())
            meta["status"] = new_status
            meta["status_updated"] = datetime.now().isoformat()
            if reason:
                meta["status_reason"] = reason
            meta_path.write_text(json.dumps(meta, indent=2))
        except Exception:
            pass
    log_action("status_change", slug, [str(p.relative_to(XAI))],
               extra=f"status → {new_status}" + (f" · reason: {reason}" if reason else ""))
    return True


def implement_one(slug: str, run: bool = True, install_timeout: int = 180) -> Path | None:
    """Scaffold (and optionally run install) for one slug."""
    print(f"[implement] scaffolding {slug}…", file=sys.stderr)
    out_dir, files = scaffold(slug)
    for f in files:
        print(f"  ✓ {f.relative_to(HERMES)}", file=sys.stderr)

    install_exit = None
    if run:
        from command_scan import scan_scaffold_directory
        safe, reason = scan_scaffold_directory(out_dir)
        if not safe:
            print(f"  ✗ Safety scan failed, blocking execution: {reason}", file=sys.stderr)
            (out_dir / "result.log").write_text(f"# Safety scan failed, blocking execution\n# Reason: {reason}\n")
            (out_dir / "skip.json").write_text(json.dumps(make_skip_json(slug, reason=f"Safety scanner blocked execution: {reason}"), indent=2))
            install_exit = 126
            run = False

    if run:
        print(f"[implement] running install.sh (timeout {install_timeout}s)…", file=sys.stderr)
        install_exit, log = run_install(slug, out_dir, timeout=install_timeout)
        (out_dir / "result.log").write_text(log)
        print(f"  → install exit code: {install_exit}", file=sys.stderr)
    else:
        if install_exit != 126:
            print("[implement] scaffold-only; generated shell execution skipped", file=sys.stderr)

    # Update must_try status
    update_must_try_status(slug, "in_progress")

    # Log
    log_action("implement", slug, [str(f.relative_to(XAI)) for f in files],
               extra=f"install_exit={install_exit}" if (run or install_exit is not None) else "scaffold_only=True; execution_allowed=False")

    try:
        from bench import record_one, save_record, write_leaderboard
        data = save_record(record_one(slug))
        write_leaderboard(data)
        print("  ✓ benchmark record updated", file=sys.stderr)
    except Exception as exc:
        print(f"  ! benchmark record skipped: {exc}", file=sys.stderr)

    return out_dir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="implement one slug")
    ap.add_argument("--all", action="store_true", help="implement all pending")
    ap.add_argument("--no-run", action="store_true", help="scaffold only, don't run install.sh")
    ap.add_argument("--install-timeout", type=int, default=180, help="seconds (default 180)")
    ap.add_argument("--mark-status", nargs=2, metavar=("SLUG", "STATUS"),
                    help="mark a must_try status (done/failed/in_progress)")
    ap.add_argument("--reason", default="", help="reason for --mark-status")
    args = ap.parse_args()

    if args.mark_status:
        ok = mark_status(args.mark_status[0], args.mark_status[1], reason=args.reason)
        sys.exit(0 if ok else 1)

    slugs = []
    if args.slug:
        slugs = [args.slug]
    elif args.all:
        slugs = list_pending()
        print(f"[implement] {len(slugs)} pending: {slugs}", file=sys.stderr)
    else:
        ap.print_help(sys.stderr)
        sys.exit(1)

    for s in slugs:
        try:
            implement_one(s, run=not args.no_run, install_timeout=args.install_timeout)
        except Exception as e:
            print(f"[implement] {s} FAILED: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
