---
title: xAI Regression and Release Quality Policy
created: 2026-06-04
updated: 2026-06-05
type: reference
bucket: knowledge
tags: [ai, agents, tooling, safety, eval]
sources: [decision:2026-06-04, decision:2026-06-05]
confidence: high
---

# xAI Regression and Release Quality Policy

This file explains how to keep the codebase clean and prevent regressions. It is
written for future agents and for a novice product owner who depends on the
agent to be careful.

## Non-Negotiables

- Never ship without running `scripts/check.py`.
- Never execute generated shell by default.
- Never delete user data; archive instead.
- Never make broad rewrites without a checkpoint.
- Never hide failures; record them in logs, skips, or benchmarks.
- Never let docs say one thing while scripts do another.
- Follow `CODING_RULES.md`: plan first, verify relentlessly, keep edits
  surgical, and minimize side effects.

## Checkpoint Discipline

Use git as the safety rail:

1. Check status before work.
2. Make a scoped change.
3. Run checks.
4. Commit when green.
5. Leave the repo clean or clearly explain why not.

Useful commands:

```bash
cd <repo>
git status --short
python3 scripts/check.py
git diff --check
git log --oneline -5
```

## Regression Gate

`scripts/check.py` is the main gate. It should keep expanding as the product
gets more autonomous.

Current gate covers (19 hard checks, all green as of 2026-06-05 17:30):

- Python compile
- hard wiki lint failures
- auto-loop dry run
- adaptive selector JSON
- generated design-doc craft sections
- scaffold artifact completeness
- scaffold artifact drift (REVIEW.md / DIFF.md / manifest)
- benchmark store validity
- required project docs
- trend state validation
- skip state validation
- data lifecycle health
- generated shell static scan (`scripts/command_scan.py`)
- not-mac-fit audit
- extract-media smoke
- catchup-ask smoke
- subreddit-ingest smoke
- **read-only invariant** (this session) — gate must not modify the
  working tree; checked by hashing `knowledge/_skips.json` before and
  after the run

Future gate should add:

- budget/time/disk telemetry validation
- UI screenshot checks for web surfaces
- per-run accuracy: did the user accept the top must_try selection?

## Definition Of Done

A task is done only when:

- code/docs are updated together
- generated state is refreshed when needed
- `index.md` and `log.md` are updated for wiki changes
- `scripts/check.py` passes
- the repo has a clean commit
- the next step is obvious from `PROGRESS.md` or `ROADMAP.md`

## Release Modes

### Docs-Only

Allowed changes:

- product policy
- design standards
- runbook updates
- handovers

Required checks:

- `scripts/check.py`
- `git diff --check`

### Scaffold-Only

Allowed changes:

- PRD/design/plan/scaffold generation
- no generated shell execution

Required checks:

- `scripts/check.py`
- benchmark refresh
- selector dry run

### Execution-Allowed

Not active yet.

Only allow after:

- command allowlist exists
- generated shell static scan exists
- execution audit log exists
- rollback or cleanup plan exists
- user explicitly approves execution mode

## Regression Patterns To Watch

- A script path points to old root files instead of `xai/`.
- Design docs omit craft or safety sections.
- `auto_loop.py` runs generated shell without explicit approval.
- Selector returns fixed top-N instead of adaptive zero-to-many.
- Local model candidates override better agent/software work.
- State JSON exists but the human-readable summary is missing.
- Low-confidence drafts accumulate without promotion or merge.
- Data grows but the wiki graph does not get more connected.

## What To Do When Something Breaks

1. Do not panic or delete.
2. Capture the failure in `log.md`.
3. Keep the broken artifact if it teaches something.
4. Fix the smallest responsible surface.
5. Run `scripts/check.py`.
6. Commit the repair.
