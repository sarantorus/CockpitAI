"""
scaffold_diff_log.py — Per-scaffold DIFF.md generator
======================================================

When `implement.scaffold()` runs for a slug, it overwrites (or creates)
`implementation/<slug>/install.sh`, `test.sh`, `run.sh`, `README.md`,
`meta.json`, `manifest.json`. To help a human reviewer see what changed
between the previous scaffold and the new one, this module:

  1. Captures the "before" state of every file in `out_dir` before any
     writes (caller passes the dict to us).
  2. Captures the "after" state (re-reads `out_dir` after writes).
  3. Computes a unified diff for each file that changed.
  4. Writes `implementation/<slug>/DIFF.md` with one section per file,
     plus a "Files unchanged" section, plus a summary at the top.

Pure Python stdlib (difflib, json, datetime). No LLM. No API calls.
The function is fail-soft: if anything goes wrong, it returns a
DIFF.md with the error message and doesn't break the scaffold.

Usage:
    from scaffold_diff_log import write_scaffold_diff_log

    before = capture_before_state(out_dir)
    # ... write scaffold files ...
    after = capture_after_state(out_dir)
    write_scaffold_diff_log(slug, out_dir, before, after, files_written)
"""
import difflib
import json
import os
import sys
from datetime import datetime
from pathlib import Path


# Files that the scaffold pipeline writes as part of its own bookkeeping
# (the diff log itself, and the manifest). These are managed by the
# scaffold and should NOT appear in the diff comparison because doing
# so would mean comparing the previous run's bookkeeping against the
# current run's bookkeeping — confusing to a reviewer who then sees
# the files actually exist on disk. The diff log surfaces them in a
# separate "Self-managed files" section instead.
SELF_MANAGED_FILES = frozenset({"DIFF.md", "manifest.json"})


def capture_before_state(out_dir: Path) -> dict[str, str | None]:
    """Snapshot the contents of every existing file in `out_dir`,
    excluding self-managed files (DIFF.md, manifest.json).

    Returns: {relative_path: content_or_None}. `None` means the file
    didn't exist before (will be a +++all+++ in the diff).
    """
    if not out_dir.exists():
        return {}
    state = {}
    for p in sorted(out_dir.glob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(out_dir))
        if rel in SELF_MANAGED_FILES:
            continue
        try:
            state[rel] = p.read_text()
        except Exception:
            state[rel] = None
    return state


def capture_after_state(out_dir: Path) -> dict[str, str | None]:
    """Same as capture_before_state but called after writes."""
    return capture_before_state(out_dir)


def _format_unified_diff(label: str, before: str | None, after: str | None) -> str:
    """Build a unified-diff string for one file.

    `before=None` means the file is new (all lines are +).
    `after=None` means the file was deleted (all lines are -).
    Otherwise it's a real diff.
    """
    before_lines = (before or "").splitlines(keepends=True)
    after_lines = (after or "").splitlines(keepends=True)
    diff = difflib.unified_diff(
        before_lines,
        after_lines,
        fromfile=f"a/{label}",
        tofile=f"b/{label}",
        n=3,
        lineterm="",
    )
    return "\n".join(diff)


def write_scaffold_diff_log(
    slug: str,
    out_dir: Path,
    before: dict[str, str | None],
    after: dict[str, str | None],
    files_written: list[Path],
) -> Path:
    """Write DIFF.md to out_dir. Returns the path of the written file.

    Fails soft: any error becomes a one-line DIFF.md so the gate can
    still see the artifact.
    """
    diff_path = out_dir / "DIFF.md"
    try:
        changed, added, removed, unchanged = [], [], [], []
        all_keys = sorted(set(before.keys()) | set(after.keys()))
        for k in all_keys:
            b = before.get(k)
            a = after.get(k)
            if b is None and a is not None:
                added.append(k)
            elif b is not None and a is None:
                removed.append(k)
            elif b != a:
                changed.append(k)
            else:
                unchanged.append(k)

        parts = [
            f"# DIFF.md — scaffold diff for `{slug}`",
            "",
            f"_Generated {datetime.now().isoformat(timespec='seconds')} by `scaffold_diff_log.py`_",
            "",
            "## Summary",
            "",
            f"- **Files changed**: {len(changed)}",
            f"- **Files added**: {len(added)}",
            f"- **Files removed**: {len(removed)}",
            f"- **Files unchanged**: {len(unchanged)}",
            "",
        ]

        if added:
            parts.append("## New files")
            parts.append("")
            for k in added:
                parts.append(f"### `{k}` (new)")
                parts.append("")
                body = after.get(k, "")
                # Show first 20 lines inline for quick scanning
                preview = "\n".join(body.splitlines()[:20])
                parts.append("```")
                parts.append(preview)
                if body.count("\n") > 20:
                    parts.append(f"... (+{body.count(chr(10)) - 20} more lines)")
                parts.append("```")
                parts.append("")

        if changed:
            parts.append("## Changed files")
            parts.append("")
            for k in changed:
                parts.append(f"### `{k}`")
                parts.append("")
                diff_text = _format_unified_diff(k, before.get(k), after.get(k))
                parts.append("```diff")
                parts.append(diff_text)
                parts.append("```")
                parts.append("")

        if removed:
            parts.append("## Removed files")
            parts.append("")
            for k in removed:
                parts.append(f"- `{k}`")
            parts.append("")

        if unchanged:
            parts.append("## Unchanged files (no diff)")
            parts.append("")
            for k in unchanged:
                parts.append(f"- `{k}`")
            parts.append("")

        # Self-managed files: DIFF.md and manifest.json are produced
        # by the scaffold pipeline itself. They are excluded from
        # the before/after snapshots (see capture_before_state) so
        # they do not falsely appear as "removed" when the previous
        # run's bookkeeping is overwritten by this run. List them
        # here so the reviewer knows they exist and were rewritten.
        # Sizes are not claimed here: at the time this section is
        # constructed, the *new* DIFF.md is being written (so its
        # in-progress size would be misleading) and the *new*
        # manifest.json's size is not yet known. The Write manifest
        # section below does not list them either (it is built
        # before the manifest is finalized). The on-disk files are
        # the source of truth; this section is just a directory of
        # what's where.
        #
        # List the planned self-managed files unconditionally, not
        # only those that exist on disk at this moment. On a
        # brand-new scaffold, neither DIFF.md nor manifest.json
        # exists yet (DIFF.md is being written; manifest.json is
        # written later in implement.scaffold). The audit log must
        # still mention them so a reviewer knows they are part of
        # the scaffold contract, even on a first run.
        if SELF_MANAGED_FILES:
            parts.append("## Self-managed files (rewritten every run)")
            parts.append("")
            parts.append(
                "These files are produced by the scaffold pipeline itself, "
                "not by your `must_try` source. They are intentionally "
                "excluded from the diff above so this run's bookkeeping does "
                "not compare against the previous run's bookkeeping. They are "
                "listed here unconditionally (whether or not they already "
                "exist on disk) so first-run audits still name them."
            )
            parts.append("")
            for name in sorted(SELF_MANAGED_FILES):
                on_disk = (out_dir / name).exists()
                suffix = "" if on_disk else " (will be written by this scaffold)"
                parts.append(f"- `{name}`{suffix}")
            parts.append("")

        # Manifest of what was actually written this run
        parts.append("## Write manifest")
        parts.append("")
        parts.append("Files written by `scaffold()` this run:")
        parts.append("")
        for f in files_written:
            try:
                rel = f.relative_to(out_dir)
                size = f.stat().st_size
                parts.append(f"- `{rel}` ({size} bytes)")
            except Exception:
                parts.append(f"- `{f}` (size unknown)")
        parts.append("")

        diff_path.write_text("\n".join(parts))
        return diff_path
    except Exception as exc:
        # Fail-soft: write a one-line DIFF.md so the gate sees the artifact
        diff_path.write_text(
            f"# DIFF.md — scaffold diff for `{slug}`\n\n"
            f"_Error generating diff: {exc}_\n"
        )
        return diff_path


if __name__ == "__main__":
    # Manual debug: print the diff log for an existing scaffold directory
    if len(sys.argv) < 2:
        print("Usage: python3 scaffold_diff_log.py <implementation_dir>")
        sys.exit(1)
    target = Path(sys.argv[1])
    state = capture_before_state(target)
    print(f"{len(state)} files in {target}")
    for k, v in sorted(state.items()):
        lines = len((v or "").splitlines())
        print(f"  {k}: {lines} lines")
