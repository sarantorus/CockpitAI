"""
scaffold_contract.py — Single source of truth for scaffold file contracts
=========================================================================

The xAI scaffold function (`implement.scaffold()`) writes a set of files
into `implementation/<slug>/`. The `check_scaffolds()` regression gate
verifies that every implementation directory contains those files and
that `manifest.json`'s `required_files` field matches.

These two places (`implement.py` and `check.py`) used to each define
their own `REQUIRED_SCAFFOLD_FILES` constant. They drifted apart when
`REVIEW.md` and `DIFF.md` were added to the scaffold output (commit
4bd5078). This module centralizes the contract so the two stay in
sync by construction.

If you add a new scaffold output (e.g. a "summary.md" or "summary.json"),
add the filename here, and both the generator and the gate will pick
it up. Do not define the file list anywhere else.
"""
from __future__ import annotations


REQUIRED_SCAFFOLD_FILES: set[str] = {
    # Standard scaffold outputs (the "must have" set)
    "README.md",
    "install.sh",
    "test.sh",
    "run.sh",
    "meta.json",
    "result.log",
    "manifest.json",
    "skip.json",
    # Safety-net artifacts (added in commit 4bd5078)
    "REVIEW.md",
    "DIFF.md",
}


def as_sorted_list() -> list[str]:
    """Return REQUIRED_SCAFFOLD_FILES as a sorted list (for manifest JSON)."""
    return sorted(REQUIRED_SCAFFOLD_FILES)
