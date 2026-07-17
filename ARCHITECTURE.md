---
title: xAI Architecture
created: 2026-06-04
updated: 2026-06-09
type: reference
bucket: knowledge
tags: [ai, agents, tooling]
sources: [decision:2026-06-04, decision:2026-06-05]
confidence: high
---

# xAI Architecture

This document describes how the vault, digest pipeline, wiki builders, and
autonomous research loop fit together.

## System Boundary

`xai/` is the product boundary:

- Obsidian vault
- git repository
- daily digest runtime
- feed archive
- wiki pages
- generated PRD/design/planning artifacts
- experiment scaffolds
- scripts and evals

The only intentional dependency outside the vault is the Python environment at
`<repo-parent>/venv_x`.

## Runtime Topology

```mermaid
flowchart TD
  cron["cron/run_daily.sh (launchd 7am+6pm)"] --> daily
  cron -->|Step 1d| digest["push_digest.py → Telegram"]
  cron -->|Step 2 --ask-evening| catchup["catchup.py"]
  catchup --> archive["catchup_archive/"]
  catchup --> topics["topics_index.json"]
  catchup --> drafts["knowledge/*-draft.md"]
  catchup --> gaps["knowledge/_gaps.json"]

  daily["scripts/daily_process.py"] --> classify["classify_bookmarks.py"]
  daily --> score["score_bookmarks.py"]
  daily --> extract["extract_*.py"]
  daily --> auto["auto_loop.py"]

  trends["scripts/trend_index.py"] --> trends_json["knowledge/_trends.json"]
  trends --> trends_md["knowledge/trends.md"]
  topics --> trends
  archive --> trends

  auto --> selector["scripts/select_next.py"]
  trends_json --> selector
  selector --> skips_json["knowledge/_skips.json"]
  selector --> skips_md["knowledge/skips.md"]
  
  auto --> prd["docs/prds/"]
  auto --> design["docs/designs/"]
  auto --> plan["docs/planning/"]
  auto --> scaffold["implementation/<slug>/"]

  scaffold --> evals["scripts/bench.py"]
  evals --> leaderboard["knowledge/leaderboard.md"]
```

## Main Components

### `catchup.py`

Owns the daily archive and reader-facing digest. It fetches X For You, X
bookmarks, Reddit, and Substack; updates `catchup_archive/topics_index.json`;
auto-drafts wiki pages; and can fill topic gaps from external sources.

### `scripts/daily_process.py`

Owns the xAI knowledge pipeline for bookmarks:

1. fetch X bookmarks via `catchup.fetch_x_bookmarks`
2. classify
3. score
4. fetch media
5. extract knowledge/implementation/must_try pages
6. update index/log
7. (with `--with-assess`) bridge Reddit posts into the inbox via
   `reddit_to_trends.py` (curated subs, last 30 days; ranked **X → Reddit →
   other**), then run agentic source assessment (`assess_source.py`, Opus,
   budget-gated; anchored `score_basis` rubric) → per-project fits + upstream
   adoption docs for fits ≥ threshold
8. optionally run the scaffold-only auto loop

### `scripts/auto_loop.py`

Owns the artifact chain:

`must_try` -> PRD -> Design -> Plan -> Scaffold

It uses `scripts/select_next.py` for adaptive use-case selection and should not
execute generated shell commands unless `--execute-generated-shell` is passed
after `SAFETY.md` allowlists and execution benchmarks exist.

### `scripts/trend_index.py`

Owns the trend aggregation layer. It scans `catchup_archive/topics_index.json`, catchup HTML files, and markdown folders to calculate a recency-weighted, engagement-adjusted trend score for each keyword. It writes `knowledge/_trends.json` and renders the human-readable dashboard `knowledge/trends.md`.

### `scripts/select_next.py`

Owns adaptive selection. It reads `must_try/` pages, benchmark history, and `knowledge/_trends.json`, applying a capped trend boost of up to +30.0 points to candidate scores. It writes skipped/rejected candidates and dynamic suggested actions to `knowledge/_skips.json` and `knowledge/skips.md`. It returns eligible candidates based on use case, source score, priority, Mac fit, prior outcomes, and trend signals.

### `scripts/bench.py`

Owns the first non-executing benchmark layer. It records scaffold completeness,
skip reasons, disk usage, Mac-fit metadata, and whether generated shell
execution was allowed. It writes `knowledge/_benchmarks.json` and
`knowledge/leaderboard.md`.

### Assess → route → adopt/launch chain (ADR-0002)

- `scripts/assess_source.py` — agentic per-bookmark assessment: candidate
  projects via `prefilter_projects`, per-project `profile.md` digest +
  `memory.md` ledger injected as text (`live_read_dirs=0`), verdict written to
  `knowledge/_assessments.json`; task page when any fit clears the threshold.
- `scripts/project_intel.py` — writes/reads `projects/<name>/profile.md`
  (LENS: purpose, stack, current_needs, NON-GOALS) and `memory.md`
  (append-only decision ledger).
- `scripts/prepare_task.py` — adoption package
  (`docs/tasks/task-<slug>-TASK.md`); synthesizes the task page on demand from
  the stored verdict when missing.
- `scripts/launch_project.py` — greenfield scaffold under `~/projects/<slug>/`
  (docs + CLAUDE.md + scoped settings + git + seeded skills/loops). Launch is
  offered ONLY when no existing project adopts the idea.
- `scripts/master_prompt.py` — zero-LLM assembly of ONE copyable Claude Code
  prompt per slug (adopt or launch mode) bundling every generated doc by
  absolute path → `docs/prompts/<slug>-MASTER.md`.
- `scripts/record_feedback.py` — owner outcomes (adopted/skipped/useful/
  not_useful) → assessment feedback history + project memory + leaderboard;
  recent outcomes are injected back into future assess/prepare prompts.

### Owner feedback loop (ADR-0003)

- `scripts/checkin.py` — daily questionnaire (zero-LLM generation): core
  focus/mood/shipped/blockers/avoid, per-project pulse, adoption follow-ups,
  stale-backlog nudge. Ledger: `checkins/_checkins.json` (durable, on disk).
  Bridges: `~/.xai_user_state.json` (biases the daily pipeline),
  `projects/<name>/memory.md`, `record_feedback`.
- `scripts/weekly_digest.py` — one `balanced` call/week over check-in history +
  feedback + open tasks → `checkins/digest-YYYY-Www.md`.
- `scripts/rerank_backlog.py` — re-ranks open/prepared tasks against the
  freshest owner state (one `fast` call, zero-LLM fallback) →
  `tasks/_rerank.json`; triggered automatically after a cockpit check-in.

### `ui/app.py` (local cockpit)

Local-only HTTP server (`/ui-redesign/`, default port 5179). Read endpoints:
inbox/bookmarks/must-try/tasks/projects/assessments/graph/file/quiz/health/
checkin/rerank/master-prompt. Write endpoints (owner-triggered only): promote,
prepare-docs/impl/task, assess (background), launch-project, task-feedback,
assign-fit (owner pins a bookmark to a project the assessment missed; the
override is recorded on the project memory ledger as a learning signal),
approve, run-pipeline, checkin, checkin/digest, rerank. No generated shell
execution is exposed.

### `scripts/lint_wiki.py`

Owns vault health checks. It separates:

- hard broken path links
- duplicate basenames
- orphan notes
- missing index entries
- low-confidence drafts
- pending concept links

Pending concept links are not regressions; they are the wiki growth backlog.

## Data Contracts

### Wiki Page

Every durable page should have frontmatter:

```yaml
title:
created:
updated:
type:
bucket:
tags:
sources:
confidence:
```

### Experiment Artifact

Every experiment should eventually produce:

- `docs/prds/<slug>-PRD.md`
- `docs/designs/<slug>-DESIGN.md`
- `docs/planning/<slug>-IMPL.md`
- `implementation/<slug>/meta.json`
- `implementation/<slug>/manifest.json`
- `implementation/<slug>/skip.json`
- benchmark or skip record

### Sidecar State (not wiki pages; lint ignores these)

- `knowledge/_assessments.json` — verdicts + owner feedback history per slug
- `projects/_registry.json`, `projects/<name>/profile.md` + `memory.md`,
  `projects/_launches.json`
- `checkins/_checkins.json` — owner check-in answers (durable across sessions)
- `checkins/digest-YYYY-Www.md` — weekly digests
- `tasks/_tasks.json`, `tasks/_rerank.json` — task index + "top picks now"
- `docs/prompts/<slug>-MASTER.md` — generated master prompts

## Known Architectural Gaps

- no daily archive writeback into existing pages yet
- must_try scoring is not yet discriminative (band-aided by step 3.5
  score-based promotion — see [[knowledge/_PROJECT_STATUS]] TL;DR)
- generated shell execution requires an explicit `--execute-generated-shell`
  flag and passes through `scripts/command_scan.py` (allowlist + path
  safety + cross-script self-invocation guards). Enforced by the gate
  via `check_safety_scan`.
