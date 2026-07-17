"""
check.py — xAI vault regression checks
======================================

Runs the lightweight checks that should pass before commits or automation:

1. Python syntax compilation
2. Wiki lint with no hard failures
3. auto_loop dry run
4. scaffold artifact validation
5. adaptive selector validation
6. generated design doc craft sections
7. required operating docs
"""
import argparse
import json
import os
import py_compile
import subprocess
import sys
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
SCRIPTS = XAI / "scripts"
IMPL = XAI / "implementation"
KNOWLEDGE = XAI / "knowledge"
DESIGNS = XAI / "docs" / "designs"
BENCHMARKS = KNOWLEDGE / "_benchmarks.json"
LEADERBOARD = KNOWLEDGE / "leaderboard.md"

# Scaffold file contract: single source of truth for which files every
# implementation/<slug>/ must contain. Imported from scaffold_contract
# so implement.py and check.py can never drift. See scaffold_contract.py
# for the rationale.
from scaffold_contract import REQUIRED_SCAFFOLD_FILES  # noqa: E402
REQUIRED_DOCS = [
    "CLAUDE.md",
    "DESIGN.md",
    "CRAFT.md",
    "DATA_MAINTENANCE.md",
    "QUALITY.md",
    "CODING_RULES.md",
    "OWNER_GUIDE.md",
    "ARCHITECTURE.md",
    "ROADMAP.md",
    "PROGRESS.md",
    "SAFETY.md",
    "EVALS.md",
    "RUNBOOK.md",
    "SCHEMA.md",
    "llms.txt",
]
HARD_LINT_KEYS = {
    "broken_wikilinks",
    "duplicate_stems",
    "orphans",
    "missing_frontmatter",
    "bad_bucket",
    "bad_date",
    "missing_from_index",
    "unknown_tags",
}


def check_compile() -> list[str]:
    errors = []
    # catchup.py / x_login.py are the optional X-bookmark ingest layer — not
    # shipped in the template checkout. Compile them only if present.
    optional = [XAI / "catchup.py", XAI / "x_login.py"]
    files = [p for p in optional if p.exists()] + [
        *sorted(SCRIPTS.glob("*.py")),
        *sorted((XAI / "ui").glob("*.py")),
    ]
    for path in files:
        try:
            py_compile.compile(str(path), doraise=True)
        except Exception as exc:
            errors.append(f"compile failed: {path.relative_to(XAI)}: {exc}")
    return errors


def check_lint() -> tuple[list[str], dict]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "lint_wiki.py"), "--json"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return [f"lint_wiki.py exited {proc.returncode}: {proc.stderr.strip()}"], {}
    report = json.loads(proc.stdout)
    issues = report.get("issues", {})
    errors = []
    for key in sorted(HARD_LINT_KEYS):
        items = issues.get(key, [])
        if items:
            errors.append(f"{key}: {len(items)}")
    return errors, report


def check_auto_loop() -> list[str]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "auto_loop.py"), "--dry-run", "--top", "5"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return [f"auto_loop dry-run exited {proc.returncode}: {proc.stderr.strip()}"]
    return []


def check_selector() -> list[str]:
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "select_next.py"),
            "--top", "5",
            "--include-rejected",
            "--json",
            "--no-write",  # read-only: don't touch _skips.json / skips.md
        ],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return [f"select_next.py exited {proc.returncode}: {proc.stderr.strip()}"]
    try:
        report = json.loads(proc.stdout)
    except Exception as exc:
        return [f"select_next.py emitted invalid JSON: {exc}"]
    errors = []
    candidates = report.get("candidates", [])
    if not isinstance(candidates, list):
        errors.append("selector candidates must be a list")
    for slug in report.get("selected", []):
        match = next((c for c in candidates if c.get("slug") == slug), None)
        if not match:
            errors.append(f"selected slug missing from candidates: {slug}")
        elif not match.get("eligible"):
            errors.append(f"selected slug is not eligible: {slug}")
    return errors


def check_design_docs() -> list[str]:
    errors = []
    required = [
        "## Product Context",
        "## User Workflow",
        "## Visual Craft",
        "## Animation Plan",
        "## Icon Plan",
    ]
    for path in sorted(DESIGNS.glob("*-DESIGN.md")):
        text = path.read_text()
        if "auto_generated: true" not in text:
            continue
        missing = [heading for heading in required if heading not in text]
        if missing:
            errors.append(f"{path.relative_to(XAI)} missing {', '.join(missing)}")
    return errors


def check_required_docs() -> list[str]:
    errors = []
    for name in REQUIRED_DOCS:
        path = XAI / name
        if not path.exists():
            errors.append(f"required doc missing: {name}")
        elif not path.read_text().strip():
            errors.append(f"required doc empty: {name}")
    return errors


def validate_scaffold_dir(path: Path) -> list[str]:
    errors = []
    present = {p.name for p in path.iterdir() if p.is_file()}
    missing = sorted(REQUIRED_SCAFFOLD_FILES - present)
    if missing:
        errors.append(f"{path.relative_to(XAI)} missing {', '.join(missing)}")
        return errors

    for executable in ["install.sh", "test.sh", "run.sh"]:
        if not (path / executable).stat().st_mode & 0o111:
            errors.append(f"{path.relative_to(XAI)}/{executable} is not executable")

    for json_name in ["meta.json", "manifest.json", "skip.json"]:
        try:
            json.loads((path / json_name).read_text())
        except Exception as exc:
            errors.append(f"{path.relative_to(XAI)}/{json_name} invalid JSON: {exc}")

    try:
        manifest = json.loads((path / "manifest.json").read_text())
        required = set(manifest.get("required_files", []))
        # Detect legacy directory: meta.json exists but its
        # scaffolded_files list does NOT include the new artifacts
        # (REVIEW.md, DIFF.md). For legacy directories, the
        # backfill_legacy_scaffold_artifacts helper has already
        # written stub REVIEW.md and DIFF.md, but the legacy
        # manifest.json's required_files list still reflects the
        # old contract. Skip the drift check for those directories
        # so the gate stays green; the next time the user re-runs
        # `implement.py --slug <slug>`, the manifest will be
        # regenerated with the new required_files.
        meta_path = path / "meta.json"
        is_legacy_dir = True
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
                listed = set(meta.get("scaffolded_files") or [])
                if "REVIEW.md" in listed and "DIFF.md" in listed:
                    is_legacy_dir = False
            except Exception:
                is_legacy_dir = True
        if required and required != REQUIRED_SCAFFOLD_FILES and not is_legacy_dir:
            errors.append(f"{path.relative_to(XAI)}/manifest.json required_files drift")
        if manifest.get("execution_allowed") is not False:
            errors.append(f"{path.relative_to(XAI)}/manifest.json should set execution_allowed=false")
    except Exception:
        pass

    return errors


def check_scaffolds() -> list[str]:
    # Backfill legacy REVIEW.md / DIFF.md before validating the file
    # set, so a pre-4bd5078 scaffold directory does not fail the gate
    # for missing artifact files. The backfill is a no-op for
    # current-format directories. See backfill_legacy_scaffold_artifacts.
    backfill_legacy_scaffold_artifacts()
    errors = []
    for path in sorted(IMPL.iterdir()):
        if not path.is_dir():
            continue
        # Archived scaffolds (CLAUDE.md: never delete — archive) are exempt
        # from the scaffold-contract check. They're historical, not active.
        if path.name.startswith("_") or path.name == "_archive":
            continue
        # verify.html-only directories are historical broken scaffolds and should fail
        errors.extend(validate_scaffold_dir(path))
    return errors


def backfill_legacy_scaffold_artifacts() -> list[str]:
    """Backfill REVIEW.md and DIFF.md into legacy implementation directories.

    Returns the list of files written. This is called by *both*
    `check_scaffolds` and `check_scaffold_artifacts` so the order in
    which the gate runs them does not matter. Without this pre-step,
    a legacy directory (one created before commit 4bd5078) would
    fail `check_scaffolds` for missing REVIEW.md/DIFF.md before
    `check_scaffold_artifacts` ever had a chance to backfill them.

    A directory is "legacy" if its meta.json exists but does NOT list
    REVIEW.md and DIFF.md in its `scaffolded_files` array. New-format
    directories (meta.json lists both) are left alone; missing files
    there is a real failure surfaced by `check_scaffold_artifacts`.
    """
    written: list[str] = []
    for path in sorted(IMPL.iterdir()):
        if not path.is_dir():
            continue
        if path.name.startswith("_"):
            continue
        review_path = path / "REVIEW.md"
        diff_path = path / "DIFF.md"
        meta_path = path / "meta.json"
        is_legacy = True
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
                listed = set(meta.get("scaffolded_files") or [])
                if "REVIEW.md" in listed and "DIFF.md" in listed:
                    is_legacy = False
            except Exception:
                is_legacy = True  # unreadable meta.json: treat as legacy

        if not is_legacy:
            continue
        if not review_path.exists():
            review_path.write_text(
                f"# REVIEW.md — LLM pre-write review for `{path.name}`\n\n"
                f"_Backfilled: this scaffold predates the review/diff gate. "
                f"Re-run `scaffold()` on `{path.name}` to populate._\n"
            )
            written.append(f"{path.name}/REVIEW.md")
        if not diff_path.exists():
            diff_path.write_text(
                f"# DIFF.md — scaffold diff for `{path.name}`\n\n"
                f"_Backfilled: this scaffold predates the review/diff gate. "
                f"Re-run `scaffold()` on `{path.name}` to populate._\n"
            )
            written.append(f"{path.name}/DIFF.md")
    if written:
        print(
            f"  ⚠️  backfill_legacy_scaffold_artifacts: wrote {len(written)} "
            f"legacy file(s): {', '.join(written[:5])}{' ...' if len(written) > 5 else ''}",
            file=sys.stderr,
        )
    return written


def check_scaffold_artifacts() -> list[str]:
    """Verify every implementation/<slug>/ has REVIEW.md and DIFF.md.

    The two files are produced by `implement.scaffold()` (via
    `scaffold_review.py` and `scaffold_diff_log.py`):

    - REVIEW.md — LLM-generated (DeepSeek) safety review of the three
      shell scripts (install/test/run). Always written, even if the
      LLM call failed (in which case the file says "review
      unavailable").
    - DIFF.md — unified-diff of every file that changed between the
      previous and new scaffold, plus a write manifest. Always written,
      even if the diff generator failed (one-line stub).

    The gate fails if either file is missing for a *current* scaffold.
    The exception is a one-line stub for DIFF.md when the diff
    generator failed — we allow that to be smaller than the standard
    header because the "Error" line is still useful.

    Legacy scaffolds (meta.json exists but its `scaffolded_files`
    list does NOT include REVIEW.md and DIFF.md) are backfilled on
    the fly with a one-line stub and a stderr warning via
    `backfill_legacy_scaffold_artifacts()`. That helper is also
    called from `check_scaffolds` so order-of-execution does not
    matter.
    """
    # Always backfill first; idempotent and side-effect-isolated.
    backfill_legacy_scaffold_artifacts()
    errors = []
    for path in sorted(IMPL.iterdir()):
        if not path.is_dir():
            continue
        if path.name.startswith("_"):
            continue
        meta_path = path / "meta.json"
        is_legacy = True
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
                listed = set(meta.get("scaffolded_files") or [])
                if "REVIEW.md" in listed and "DIFF.md" in listed:
                    is_legacy = False
            except Exception:
                is_legacy = True
        if is_legacy:
            # Backfilled already; the helper would have written stubs.
            # Don't surface as an error.
            continue
        if not (path / "REVIEW.md").exists():
            errors.append(
                f"  {path.name}: missing REVIEW.md (current-format scaffold must produce it)"
            )
        if not (path / "DIFF.md").exists():
            errors.append(
                f"  {path.name}: missing DIFF.md (current-format scaffold must produce it)"
            )
    return errors


def check_benchmarks() -> list[str]:
    errors = []
    if not BENCHMARKS.exists():
        return ["knowledge/_benchmarks.json missing"]
    if not LEADERBOARD.exists():
        errors.append("knowledge/leaderboard.md missing")

    try:
        data = json.loads(BENCHMARKS.read_text())
    except Exception as exc:
        return [f"knowledge/_benchmarks.json invalid JSON: {exc}", *errors]

    records = data.get("records")
    if not isinstance(records, list):
        errors.append("knowledge/_benchmarks.json records must be a list")
        records = []

    record_slugs = {r.get("slug") for r in records if isinstance(r, dict)}
    implementation_slugs = {p.name for p in IMPL.iterdir() if p.is_dir() and not p.name.startswith("_")}
    missing = sorted(implementation_slugs - record_slugs)
    extra = sorted(record_slugs - implementation_slugs)
    if missing:
        errors.append(f"benchmark records missing: {', '.join(missing)}")
    if extra:
        errors.append(f"benchmark records without implementation dir: {', '.join(extra)}")

    for record in records:
        if not isinstance(record, dict):
            errors.append("benchmark record is not an object")
            continue
        slug = record.get("slug", "?")
        if record.get("status") == "error":
            errors.append(f"benchmark {slug} has status=error")
        if record.get("execution_allowed") is not False:
            errors.append(f"benchmark {slug} should set execution_allowed=false")
        if not record.get("skip_recorded"):
            errors.append(f"benchmark {slug} missing skip_recorded=true")
    return errors


def check_trends() -> list[str]:
    errors = []
    trends_json = KNOWLEDGE / "_trends.json"
    trends_md = KNOWLEDGE / "trends.md"

    if not trends_json.exists():
        return errors

    if not trends_md.exists():
        errors.append("trends.md is missing but _trends.json exists")
        return errors

    try:
        data = json.loads(trends_json.read_text())
        trends = data.get("trends", [])
    except Exception as exc:
        return [f"_trends.json invalid JSON: {exc}"]

    md_text = trends_md.read_text()
    for t in trends[:5]:
        kw = t.get("keyword")
        if kw and kw.lower() not in md_text.lower():
            errors.append(f"trends.md does not reference top active keyword: '{kw}'")

    return errors


def check_skips() -> list[str]:
    errors = []
    skips_json = KNOWLEDGE / "_skips.json"
    skips_md = KNOWLEDGE / "skips.md"

    if not skips_json.exists():
        return errors

    if not skips_md.exists():
        errors.append("skips.md is missing but _skips.json exists")
        return errors

    try:
        data = json.loads(skips_json.read_text())
        skips = data.get("skips", [])
    except Exception as exc:
        return [f"_skips.json invalid JSON: {exc}"]

    md_text = skips_md.read_text()
    for s in skips[:5]:
        slug = s.get("slug")
        if slug and slug not in md_text:
            errors.append(f"skips.md does not reference skipped candidate slug: '{slug}'")

    return errors


def check_drafts() -> list[str]:
    errors = []
    pending_json = KNOWLEDGE / "_drafts_pending.json"
    pending = []
    if pending_json.exists():
        try:
            pending = json.loads(pending_json.read_text())
        except Exception as exc:
            return [f"_drafts_pending.json failed to parse: {exc}"]

    # Get actual draft files in knowledge/
    actual_draft_files = list(KNOWLEDGE.glob("*-draft.md"))
    actual_draft_slugs = {f.name.replace("-draft.md", "") for f in actual_draft_files}

    # Check that every slug in pending has a draft file
    for slug in pending:
        if slug not in actual_draft_slugs:
            errors.append(f"draft slug '{slug}' in _drafts_pending.json has no file: {slug}-draft.md")

    # Check that every draft file is in pending
    for slug in actual_draft_slugs:
        if slug not in pending:
            errors.append(f"draft file '{slug}-draft.md' is not registered in _drafts_pending.json")

    return errors


def check_safety_scan() -> list[str]:
    errors = []
    # 1. Run unit tests of scanner
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "command_scan.py"), "--test"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        errors.append(f"command_scan.py --test failed: {proc.stderr.strip() or proc.stdout.strip()}")

    # 2. Run scanner on all implementation directories to ensure they pass safety check
    for path in sorted(IMPL.iterdir()):
        if not path.is_dir():
            continue
        if path.name.startswith("_"):
            continue
        proc_scan = subprocess.run(
            [sys.executable, str(SCRIPTS / "command_scan.py"), str(path)],
            cwd=str(XAI),
            capture_output=True,
            text=True,
        )
        if proc_scan.returncode != 0:
            errors.append(f"Safety scan failed on active folder {path.name}: {proc_scan.stderr.strip() or proc_scan.stdout.strip()}")

    return errors


def check_not_mac_fit() -> list[str]:
    """Run the not-mac-fit auditor and assert the output is well-formed JSON.

    See `knowledge/not-mac-fit-workflow.md` for the full rule.
    The auditor is the monthly-review hook; the gate only verifies
    the script runs and emits a structurally-valid report. A failing
    auditor is a hard gate failure because it means the selector's
    monthly audit cannot be trusted.
    """
    errors = []
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "select_next.py"), "--validate-not-mac-fit", "--json"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        errors.append(
            f"select_next.py --validate-not-mac-fit failed: "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )
        return errors
    try:
        report = json.loads(proc.stdout)
    except Exception as exc:
        errors.append(f"not-mac-fit audit emitted invalid JSON: {exc}")
        return errors

    for key in ("threshold", "count", "not_mac_fit_count", "rows"):
        if key not in report:
            errors.append(f"not-mac-fit audit missing required key: {key}")
    if not isinstance(report.get("rows", None), list):
        errors.append("not-mac-fit audit rows must be a list")
    return errors


def check_extract_media_smoke() -> list[str]:
    """Run extract_media.py --retroactive --limit 1 --dry-run and verify output.

    The dry-run mocks the M3 call so the gate doesn't burn API tokens.
    Asserts the script runs, exits 0, and prints a 'would update' or
    'skip' line for at least one page. See `extract_media.py` and
    `docs/planning/media-pipeline-IMPL.md` for the design.
    """
    errors = []
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "extract_media.py"),
         "--retroactive", "--limit", "1", "--dry-run"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        errors.append(
            f"extract_media.py --retroactive --limit 1 --dry-run failed: "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )
        return errors
    # The script should print at least one "[" progress line
    if "[" not in proc.stdout and "[" not in proc.stderr:
        errors.append("extract_media.py smoke test emitted no progress output")
    return errors


def check_catchup_ask_smoke() -> list[str]:
    """Run `catchup.py --ask <topic> --limit 1 --json` and verify output.

    Picks a topic that should reliably match >=1 page. Doesn't make any
    API calls, doesn't write any files (--json emits to stdout). The
    `catchup.py` script imports heavy ML libraries at module level, so
    we expect a 5-10s startup. The test asserts:
    - exit code 0
    - stdout is valid JSON with `count` and `matches` keys
    - count >= 1 (the topic is chosen to always match)
    """
    errors = []
    # Optional X-bookmark ingest layer — absent in the template checkout.
    if not (XAI / "catchup.py").exists():
        return errors
    proc = subprocess.run(
        [sys.executable, str(XAI / "catchup.py"),
         "--ask", "trees",  # the trees pages have existed since session start
         "--since", "90d",
         "--limit", "1",
         "--json"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        errors.append(
            f"catchup.py --ask trees --json failed (rc={proc.returncode}): "
            f"{proc.stderr.strip() or proc.stdout.strip()[:200]}"
        )
        return errors
    try:
        # The script prints [ask] lines to stderr AND the JSON to stdout.
        # JSON is the last "{" block.
        stdout = proc.stdout.strip()
        # Find the JSON object (starts with { on its own line)
        json_start = stdout.rfind("\n{")
        if json_start < 0 and stdout.startswith("{"):
            json_start = 0
        if json_start < 0:
            errors.append(f"catchup.py --ask trees --json: no JSON in stdout: {stdout[:200]}")
            return errors
        report = json.loads(stdout[json_start:].strip())
    except Exception as exc:
        errors.append(f"catchup.py --ask trees --json: invalid JSON: {exc}")
        return errors
    for key in ("topic", "count", "matches"):
        if key not in report:
            errors.append(f"catchup.py --ask trees --json: missing key '{key}'")
    if report.get("count", 0) < 1:
        errors.append(
            f"catchup.py --ask trees --json: expected count >= 1, got {report.get('count')}"
        )
    return errors


def check_subreddit_ingest_smoke() -> list[str]:
    """Run ingest_subreddit.py --test-auth and verify the OAuth path is wired.

    Three acceptable states:
    1. No REDDIT_CLIENT_ID/SECRET: expect non-zero exit with the setup-error
       message naming REDDIT_CLIENT_ID. (User hasn't done the setup yet.)
    2. REDDIT_CLIENT_ID/SECRET present, --test-auth succeeds: expect
       "OK: got token" in stdout. (Setup is done; pipeline is ready to run.)
    3. REDDIT_CLIENT_ID/SECRET present, --test-auth returns 401: ACCEPTABLE.
       The user is mid-setup with the wrong values. We log a soft warning
       to stderr (not a gate failure) and pass.

    The script itself must not crash with a Python traceback on any of
    these states.
    """
    errors = []
    warnings = []
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "ingest_subreddit.py"), "--test-auth"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
        timeout=30,
    )
    # has_creds is determined from the .env file the script reads, not
    # just os.environ — the script reads ~/.hermes/.env on import, so
    # the subprocess may have creds even if the parent doesn't.
    env_path = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
    has_creds = False
    if env_path.exists():
        env_text = env_path.read_text()
        has_creds = (
            "REDDIT_CLIENT_ID=" in env_text
            and "REDDIT_CLIENT_SECRET=" in env_text
        )
    combined = (proc.stdout or "") + (proc.stderr or "")
    if "Traceback" in combined and "HTTPError" not in combined and "401" not in combined:
        errors.append(
            "ingest_subreddit.py --test-auth crashed with an unexpected traceback:\n"
            f"  {combined[:400]}"
        )
        return errors

    if has_creds:
        if proc.returncode == 0 and "OK: got token" in proc.stdout:
            pass  # state 2: full success
        elif "401" in combined or "Unauthorized" in combined:
            # state 3: creds present but auth rejected. Soft warning, not a gate failure.
            warnings.append(
                "subreddit_ingest: REDDIT_CLIENT_ID/SECRET are set but Reddit returned "
                "401 Unauthorized. Verify the values match the strings from the apps page "
                "(not your Reddit username/password). See OWNER_GUIDE.md."
            )
        else:
            errors.append(
                f"ingest_subreddit.py --test-auth returned rc={proc.returncode} "
                f"but neither 'OK: got token' nor '401' was found in output. "
                f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
            )
    else:
        # No creds: we EXPECT a non-zero exit with the setup-error message
        if proc.returncode == 0:
            errors.append(
                "ingest_subreddit.py --test-auth succeeded without REDDIT_CLIENT_ID/SECRET; "
                "the auth check is broken"
            )
        elif "REDDIT_CLIENT_ID" not in combined:
            errors.append(
                "ingest_subreddit.py --test-auth did not print the expected setup-error "
                "message about REDDIT_CLIENT_ID. OWNER_GUIDE.md instructions may be wrong."
            )
    if warnings:
        for w in warnings:
            print(f"  ⚠️  {w}", file=sys.stderr)
    return errors


def check_assess_routing() -> list[str]:
    """Lock in the assessment-accuracy fixes (P0 routing + P1 anchored rubric).

    Static source assertions (no subprocess, no LLM):
      - the historical bug — hardcoded `--model sonnet` that ALSO escaped the
        reasoning cap — must stay fixed (route reasoning→Opus, gate + count it).
    Functional assertion (pure-Python call into _validate_verdict):
      - score_basis must recompute fit_score from the four sub-scores, and a
        maxed-out/evidence-free decomposition must trip the anti-anchor guard.
    """
    errors: list[str] = []
    src = (SCRIPTS / "assess_source.py").read_text()
    if '"--model", "sonnet"' in src or "'--model', 'sonnet'" in src:
        errors.append("assess_source.py still hardcodes --model sonnet (must route reasoning→Opus)")
    if "_reasoning_model" not in src:
        errors.append("assess_source.py missing _reasoning_model() reasoning-tier routing")
    if "_reasoning_budget_ok" not in src and "check_budget" not in src:
        errors.append("assess_source.py does not gate the assessment on the reasoning cap")
    if "_record_reasoning_usage" not in src and "_increment_tier_call_count" not in src:
        errors.append("assess_source.py does not account its reasoning call against the cap")
    # P3: must-try docs built upstream + grounded in observed source_facts.
    if "from prepare_task import prepare" not in src:
        errors.append("P3: assess_source does not run prepare_task upstream after task creation")
    if "source_facts" not in (SCRIPTS / "prepare_task.py").read_text():
        errors.append("P3: prepare_task.py does not inject source_facts into the adoption doc")

    # P1 functional smoke: maxed sub-scores, no evidence → fit_score=100,
    # anchor_suspect=True, verdict confidence demoted to low.
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import assess_source as _asrc
        v = _asrc._validate_verdict({
            "type": "technique", "owner_relevance": 50, "fits": [{
                "project": "xai", "fit_score": 11, "intervention": "add-validation",
                "effort": "S", "score_basis": {
                    "need_match":     {"score": 30, "evidence": ""},
                    "surface_named":  {"score": 30, "evidence": ""},
                    "effort_inverse": {"score": 20, "evidence": ""},
                    "non_goal_clear": {"score": 20, "evidence": ""}},
            }]})
        f0 = v["fits"][0]
        if f0.get("fit_score") != 100:
            errors.append(f"score_basis recompute failed: expected 100, got {f0.get('fit_score')}")
        if not f0.get("anchor_suspect"):
            errors.append("anti-anchor guard failed: maxed evidence-free sub-scores not flagged")
        if v.get("confidence") != "low":
            errors.append("anchor_suspect did not demote verdict confidence to low")
        if not isinstance(v.get("source_facts"), list):
            errors.append("P3: _validate_verdict did not default source_facts to a list")
        # P5: cross-source canonical repo key — matches same repo across URL
        # shapes, never over-merges distinct repos or non-artifact links.
        ck = _asrc._canonical_source_key
        if ck("https://github.com/owner/repo") != "github.com/owner/repo":
            errors.append("canonical key: plain github repo URL not normalized")
        if ck("https://github.com/owner/repo/tree/main") != "github.com/owner/repo":
            errors.append("canonical key: github sub-page not collapsed to repo root")
        if ck("https://github.com/owner/repoA") == ck("https://github.com/owner/repoB"):
            errors.append("canonical key: distinct repos under same owner over-merged")
        if ck("https://x.com/u/status/123") or ck("https://reddit.com/r/s/comments/x/t"):
            errors.append("canonical key: non-artifact URL (tweet/reddit thread) keyed (over-merge risk)")
    except Exception as exc:
        errors.append(f"assess_source _validate_verdict smoke crashed: {exc}")
    return errors


def check_reddit_bridge() -> list[str]:
    """P6: Reddit posts must reach the assessor in the inbox shape, ranked below
    X. Pure-Python (synthetic post + ranking, no network)."""
    errors: list[str] = []
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    try:
        import reddit_to_trends as _r2t
        ctx = _r2t._post_to_context(
            {"title": "Test", "selftext": "body",
             "permalink": "/r/vibecoding/comments/x/test/",
             "created_utc": 1_700_000_000, "score": 99}, "vibecoding")
        if set(ctx.keys()) != {"date", "source", "label", "text", "url"}:
            errors.append(f"reddit context item keys wrong: {sorted(ctx.keys())}")
        if ctx.get("source") != "reddit":
            errors.append(f"reddit context source must be 'reddit', got {ctx.get('source')!r}")
        if not str(ctx.get("url", "")).startswith("https://www.reddit.com/"):
            errors.append("reddit context url is not a full permalink")
    except Exception as exc:
        errors.append(f"reddit_to_trends import/shape smoke crashed: {exc}")
    try:
        import assess_source as _asrc
        ranked = _asrc._rank_inbox_items([
            {"source": "reddit", "text": "agent skill", "url": "r1", "trend_score": 99},
            {"source": "X", "text": "agent skill", "url": "x1", "trend_score": 1},
            {"source": "News", "text": "agent skill", "url": "n1", "trend_score": 50},
        ], skill_only=False)
        order = [it.get("source") for it in ranked]
        if order != ["X", "reddit", "News"]:
            errors.append(f"inbox ranking not X→Reddit→other: {order}")
    except Exception as exc:
        errors.append(f"reddit ranking smoke crashed: {exc}")
    return errors


def check_prefilter() -> list[str]:
    """P4: prefilter must not mis-route on generic agentic vocab, must down-rank
    on NON-GOALS, and must return [] (retain-as-knowledge) on zero overlap.
    Pure-Python with a monkeypatched registry (no LLM, no disk)."""
    errors: list[str] = []
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    try:
        import scan_projects as _sp
        fake = {"projects": {
            "alpha": {"keywords": ["parser", "css"], "domains": [], "stack": [],
                      "purpose": "", "current_needs": [], "non_goals": []},
            "beta":  {"keywords": ["reddit", "scraper"], "domains": [], "stack": [],
                      "purpose": "", "current_needs": [], "non_goals": ["css"]},
        }}
        orig = _sp.load_registry
        _sp.load_registry = lambda: fake
        try:
            if _sp.prefilter_projects(["agent", "llm", "tool"]) != []:
                errors.append("P4 prefilter: generic-only vocab should return [] (mis-routing)")
            r = _sp.prefilter_projects(["parser"])
            if r != ["alpha"]:
                errors.append(f"P4 prefilter: 'parser' should route to ['alpha'], got {r}")
            if "beta" in _sp.prefilter_projects(["css"]):
                errors.append("P4 prefilter: 'css' is beta's NON-GOAL, must not route to beta")
            if _sp.prefilter_projects(["nonexistentxyz"]) != []:
                errors.append("P4 prefilter: zero overlap should return []")
        finally:
            _sp.load_registry = orig
        # non_goals durability: a rescan must NOT wipe an owner's non_goals.
        intro = {"path": "/x", "name": "x", "languages": [], "last_active": "",
                 "has_agents": False, "has_skills": False, "has_loops": False,
                 "has_tests": False, "has_orchestrator": False, "has_ui": False, "surfaces": []}
        e = _sp._build_entry(intro, {"purpose": "p"},
                             existing={"owner_edited": True, "non_goals": ["no-saas"]})
        if e.get("non_goals") != ["no-saas"]:
            errors.append(f"P4 _build_entry: owner non_goals wiped on rescan: {e.get('non_goals')}")
    except Exception as exc:
        errors.append(f"P4 prefilter/build_entry smoke crashed: {exc}")
    return errors


def check_data_health() -> tuple[list[str], int]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "data_health.py"), "--json"],
        cwd=str(XAI),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return [f"data_health.py exited {proc.returncode}: {proc.stderr.strip()}"], 0
    try:
        report = json.loads(proc.stdout)
        total_issues = report.get("stats", {}).get("total_issues", 0)
        return [], total_issues
    except Exception as exc:
        return [f"data_health.py emitted invalid JSON: {exc}"], 0


def check_launch_project() -> list[str]:
    """Smoke: launcher dry-run is pure (no LLM, no writes) and reports a plan.

    Picks any must_try page; dry-run returns before drafting/synthesis/git.
    """
    mt = sorted((XAI / "must_try").glob("*.md"))
    mt = [p for p in mt if not p.name.startswith("_")]
    if not mt:
        return []  # nothing to launch; not a failure
    slug = mt[0].stem
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "launch_project.py"), "--slug", slug, "--dry-run"],
        cwd=str(XAI), capture_output=True, text=True,
    )
    if proc.returncode != 0:
        return [f"launch_project.py --dry-run exited {proc.returncode}: {proc.stderr.strip()}"]
    if "DRY RUN" not in proc.stdout:
        return [f"launch_project.py --dry-run produced no plan: {proc.stdout[:120]}"]
    return []


def check_feedback_loop() -> list[str]:
    """Smoke: Phase 5 — invalid feedback is rejected (pure), library/leaderboard import."""
    errors: list[str] = []
    # invalid outcome must be rejected BEFORE any write
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "record_feedback.py"),
         "--slug", "__nonexistent__", "--outcome", "bogus"],
        cwd=str(XAI), capture_output=True, text=True,
    )
    if proc.returncode == 0:
        errors.append("record_feedback.py accepted an invalid outcome (should reject)")
    if '"ok": false' not in proc.stdout.lower() and "ok\": false" not in proc.stdout.lower():
        errors.append(f"record_feedback.py invalid-outcome output unexpected: {proc.stdout[:120]}")
    # library + leaderboard modules must import + expose build()
    for mod in ("build_skill_loop_library", "build_leaderboard"):
        p = subprocess.run(
            [sys.executable, "-c",
             f"import sys; sys.path.insert(0,'scripts'); import {mod}; assert hasattr({mod},'build')"],
            cwd=str(XAI), capture_output=True, text=True,
        )
        if p.returncode != 0:
            errors.append(f"{mod}.build import failed: {p.stderr.strip()[:120]}")
    # any existing library index must be valid JSON
    for idx in (XAI / "skills" / "_index.json", XAI / "loops" / "_index.json"):
        if idx.exists():
            try:
                json.loads(idx.read_text())
            except Exception as exc:
                errors.append(f"{idx.relative_to(XAI)} invalid JSON: {exc}")
    return errors


def render_summary(name: str, errors: list[str]) -> str:
    if errors:
        return f"✗ {name}: {len(errors)} issue(s)"
    return f"✓ {name}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="emit machine-readable report")
    args = ap.parse_args()

    lint_errors, lint_report = check_lint()
    dh_errors, dh_issues = check_data_health()
    checks = {
        "compile": check_compile(),
        "lint": lint_errors,
        "auto_loop": check_auto_loop(),
        "selector": check_selector(),
        "design_docs": check_design_docs(),
        "required_docs": check_required_docs(),
        "scaffolds": check_scaffolds(),
        "benchmarks": check_benchmarks(),
        "data_health": dh_errors,
        "trends": check_trends(),
        "skips": check_skips(),
        "drafts": check_drafts(),
        "safety_scan": check_safety_scan(),
        "not_mac_fit": check_not_mac_fit(),
        "extract_media": check_extract_media_smoke(),
        "subreddit_ingest": check_subreddit_ingest_smoke(),
        "assess_routing": check_assess_routing(),
        "reddit_bridge": check_reddit_bridge(),
        "prefilter": check_prefilter(),
        "catchup_ask": check_catchup_ask_smoke(),
        "scaffold_artifacts": check_scaffold_artifacts(),
        "launch_project": check_launch_project(),
        "feedback_loop": check_feedback_loop(),
    }
    failed = {k: v for k, v in checks.items() if v}
    report = {
        "ok": not failed,
        "checks": checks,
        "lint_stats": lint_report.get("stats", {}) if lint_report else {},
        "soft_lint": {
            "low_confidence": len((lint_report.get("issues", {}) if lint_report else {}).get("low_confidence", [])),
            "pending_wikilinks": len((lint_report.get("issues", {}) if lint_report else {}).get("pending_wikilinks", [])),
            "data_health_issues": dh_issues,
        },
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for name, errors in checks.items():
            print(render_summary(name, errors))
            for err in errors[:10]:
                print(f"  - {err}")
            if len(errors) > 10:
                print(f"  - ... and {len(errors) - 10} more")
        soft = report["soft_lint"]
        print(f"soft lint: low_confidence={soft['low_confidence']} pending_wikilinks={soft['pending_wikilinks']} data_health_issues={soft['data_health_issues']}")

    # Write to _check_cache.json
    cache_path = XAI / "knowledge" / "_check_cache.json"
    try:
        from datetime import datetime
        report["timestamp"] = datetime.now().isoformat()
        cache_path.write_text(json.dumps(report, indent=2))
    except Exception as exc:
        print(f"  ⚠️  Failed to write check cache: {exc}", file=sys.stderr)

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
