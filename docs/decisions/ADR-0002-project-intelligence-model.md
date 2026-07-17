---
title: ADR-0002 — Project Intelligence Model (profile · memory · routing)
created: 2026-06-09
updated: 2026-06-09
type: decision
bucket: knowledge
tags: [ai, agents, tooling, eval]
sources: [decision:2026-06-09]
confidence: high
---

# ADR-0002 — Project Intelligence Model

## Status
Accepted (incremental rollout). Supersedes the thin `_registry.json` profile as the
sole project context.

## Context
First end-to-end test surfaced a routing flaw: **Codegraph** (a tool that *improves an
existing codebase*) was offered a greenfield **"Launch project"** action — but it should
be **adopted into an existing project** (xai), not spun into a new `~/projects/` repo.

Two root issues:
1. **No routing by intent.** Every must_try idea can be "Launched" as greenfield. The
   verdict already carries `intervention` (upgrade-component / integrate-tool /
   add-validation / try-experiment …) and `fit.project`, but the loop ignores it.
2. **Shallow project understanding.** Fit is judged from a one-line `purpose` blurb in
   `_registry.json`. "TBMM doesn't need codegraph" was *luck*, not principle — there was
   no statement of what TBMM is **not** for, and no memory of past decisions.

## Decision

### 1. Route by intervention (greenfield vs adopt)
```
upgrade-component / integrate-tool / add-validation / introduce-loop / add-skill
        → ADOPT into the target existing project  (prepare_task → scoped prompt into the real repo)
try-experiment with NO good existing-project fit, or a genuinely new standalone product
        → LAUNCH greenfield  (~/projects/<slug>)
```
The cockpit must surface the **right** action per item: "⚡ Adopt into `xai`" for
improvements; "🚀 Launch project" only when greenfield. No new folder for improvements.

### 2. Per-project intelligence lives in the vault, build-truth in the repo
```
xai/projects/<name>/
  profile.md   — the LENS: purpose, architecture summary, stack, current_needs,
                 NON-GOALS (hard-reject signals). Scanner-drafted + owner-curated.
  memory.md    — append-only LEDGER: each idea assessed for this project →
                 fit score → adopted / skipped → why → outcome. Per-project Phase-5
                 feedback. Stops re-suggesting rejected ideas; biases future fit.
```
- The **real repos keep their own `CLAUDE.md`/`AGENTS.md`** as the source of truth for
  *building in* them. The vault holds a **distilled model**, not a copy — because xai must
  reason **across** projects to route an idea, and `~/TBMM` should not carry xai's ledger.
- `non_goals` is the cheap, high-signal first step (added to `_registry.json` 2026-06-09):
  it lets a project reject an off-domain idea **with reasoning** (TBMM non-goal:
  "code-intelligence / dev-agent tooling" → Codegraph correctly scores low for TBMM).

### 3. Assessment consumes profile + memory
`assess_source` injects the project profile (now incl. NON-GOALS) and recent per-project
memory, so fit decisions are deep and *learning*, not blurb-deep.

## Rollout
- [x] Add `non_goals` to `_registry.json` + inject into the assessor prompt (done).
- [x] Route the cockpit action by `intervention` (adopt vs launch) — `mtAppliesTo()` +
      rubric fix (UI enhancement → upgrade-component → Adopt).
- [x] `scripts/scan_projects.py` drafts `projects/<name>/profile.md` via
      `project_intel.write_profile` (`--profiles`; auto on scan; owner_edited-protected).
- [x] `projects/<name>/memory.md` ledger; `record_feedback` appends outcomes; `assess`
      appends each assessment row and injects recent entries via `_project_profile`.

## Result (token optimization)
`assess_source` now `--add-dir`s only profile-LESS projects and tells the agent to judge
from the injected digests, not by Reading repo files every bookmark. Verified: a 3-project
assessment runs with `live_read_dirs=0` (was 3+ multi-turn file reads) — the per-bookmark
token hog (~80-90% of the budget) collapses toward a single-shot call, same verdict
quality. Profiles are pure-Python drafted (no extra LLM); the repo's own CLAUDE.md stays
build-truth.

## Consequences
- Improvements adopt into real repos (no junk greenfield folders); greenfield stays for
  genuinely new products.
- Fit quality scales with profile depth; the system accumulates per-project taste.
- One more place to keep coherent (profile/memory vs the repo's own docs) — mitigated by
  keeping the vault copy *distilled*, repo as build-truth.
