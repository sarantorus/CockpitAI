---
title: xAI Roadmap
created: 2026-06-04
updated: 2026-07-09
type: planning
bucket: knowledge
tags: [ai, agents, tooling, eval]
sources: [decision:2026-06-04]
confidence: high
---

# xAI Roadmap

## North Star

The system should become a persistent research assistant that notices useful
agent/software ideas, updates the wiki, proposes experiments, measures outcomes,
and improves what it chooses next.

## NOW (plan of record: docs/planning/REVIVAL_SIMPLIFICATION_PLAN.md)
- [ ] Verify 3 consecutive unattended cron runs deliver the Telegram digest (07-10 → 07-12)
- [x] Cockpit 3-page trim: Today / Pipeline / Vault (P2c) — shipped 2026-07-09;
  Check-in out of nav, pipeline-pulse cell on Today (honest last-run state)
- [ ] X official MCP (`api.x.com/mcp`) for trends + bookmarks — replaces cookie
  scraping; **BLOCKED on owner**: X dev account + pricing check (P3)
- [ ] Reply-to-adopt via Telegram — must integrate with the hermes gateway,
  which owns the bot's update stream (P2b). Interim: owner replies relayed by
  the orchestrating Claude session; `scripts/delegate_task.py` handles handoff.
- [x] llm_router auto-failover to OpenRouter — mechanics shipped 2026-07-09
  (claude failure falls through; exec-crash hardened). **Dormant until owner
  adds OPENROUTER_API_KEY to ~/.hermes/.env.**

## FROZEN (per revival plan — no feature work until reading habit exists)
- [ ] ~~P1: Port quiz UI into ui-redesign~~ — quiz lived only in
  `_archive/ui-preview/app.js`; backend routes intact in `ui/app.py`.
  Revisit only if the owner asks for quizzes again.

## P0: Foundation Hardening

- [x] Make `xai/` the Obsidian vault boundary
- [x] Make `xai/` a git repository
- [x] Move catchup runtime into `xai/`
- [x] Add system design, safety, eval, and runbook docs
- [x] Generate path-qualified Obsidian index
- [x] Separate pending concept links from hard broken links
- [x] Add `scripts/check.py` or `make check`
- [x] Add scaffold artifact manifest validation
- [x] Fix existing Unsloth scaffold discrepancy
- [x] Add non-executing benchmark/skip record format
- [x] Add first benchmark writer (`scripts/bench.py`)

## P1: Wiki Quality

- [x] Promote or reject 8 low-confidence drafts
- [ ] Create concept-map pages for the highest-value pending links
- [ ] Normalize duplicate/variant concept links
- [ ] Add daily archive writeback into existing topic pages
- [x] Add `docs/wiki/` guidance for note style and promotion rules
- [x] Add design-doc generator support for `CRAFT.md` sections
- [x] Add data health report for duplicate/stale/unlinked notes

## P2: Adaptive Selection

- [x] Replace fixed `top N` must_try logic with adaptive 0-N selection
- [x] Add local Mac fit gate for low-fit local model candidates
- [x] Add use-case taxonomy that prioritizes core loop improvements over local model experiments
- [ ] Keep high-RAM model ideas as knowledge notes with `not-mac-fit`
- [x] Record skip reasons as first-class outcomes
- [x] Add cross-source trend frequency from bookmarks, subreddits, and Substack

## P3: Benchmarks and Feedback

- [x] Add `scripts/bench.py`
- [x] Add `knowledge/_benchmarks.json`
- [x] Add `knowledge/leaderboard.md`
- [x] Patch `implement.py` to emit benchmark/skip records
- [x] Make future selection consult benchmark history

## P4: Execution Safety

- [x] Add command allowlist
- [x] Add generated-script static scan
- [x] Default generated experiments to scaffold-only
- [x] Add explicit execution mode with audit logs

## P5: Product Craft

- [x] Add project-specific craft standard
- [x] Require Transitions.dev animation planning in design docs
- [x] Require BnbIcons/icon planning in design docs
- [x] Patch `draft_design.py` to emit craft, animation, and icon sections
- [x] Add lint check for generated design docs missing craft sections

## P6: Data Maintenance

- [x] Add data maintenance policy
- [x] Add product-owner guide
- [x] Add `scripts/data_health.py`
- [x] Add first-class `_skips.json` and `skips.md`
- [x] Add `_trends.json` and `trends.md`
- [ ] Add stale/duplicate note review workflow
- [ ] Add monthly not-Mac-fit review

## P7: Regression and Release Quality

- [x] Add regression and release quality policy
- [x] Add required-doc validation to `scripts/check.py`
- [x] Add check for state JSON and rendered Markdown pairs
- [ ] Add generated shell static scan
- [ ] Add UI screenshot verification for future web dashboards

## P8: Local Research Cockpit UI

- [x] Prepare 10 UI inspiration decks for review
- [x] Add first-pass read-only cockpit design
- [x] Build local web app shell (`ui/app.py` + `ui-redesign/`, live at :5179)
- [x] Add file readers for Today, Trends, Experiments, and Health
- [x] Add evidence rail with local path/source links (doc modal via `/api/file`)
- [ ] Add screenshot verification across desktop and mobile
- [x] Write routes are owner-triggered only; no generated shell exposed
- [ ] Port quiz UI from archived `ui-preview` into `ui-redesign` (see P1 above)

## P9: Project Intelligence + Owner Feedback Loop (ADR-0002 / ADR-0003)

- [x] Per-bookmark assessment with per-project fits (`assess_source.py`)
- [x] Project profile (NON-GOALS) + memory ledger (`project_intel.py`)
- [x] Route by intervention: Adopt into existing project vs gated greenfield Launch
- [x] Adoption packages + on-demand task-page synthesis (`prepare_task.py`)
- [x] Owner feedback records re-injected into future assessments (`record_feedback.py`)
- [x] Daily check-in page (questions, durable history, bridges) (`checkin.py`)
- [x] Weekly digest over check-in history (`weekly_digest.py`)
- [x] Backlog re-rank against the owner's week (`rerank_backlog.py` → top picks)
- [x] Master prompt: one copyable Claude Code handoff per Adopt/Launch (`master_prompt.py`)
- [x] Owner override: pin a bookmark to any project + intervention (`assign_fit.py`, drawer "＋ Assign"); override recorded in project memory as a learning signal
- [x] Orphan link-applier (`apply_wikilinks.py`) — 192 orphans linked with mutual
  path-qualified Related links (227→~30 orphans); wired into `daily_process` step 8.2
- [x] Dedup-on-ingest (`find_duplicate_existing` in `_extract_common.py`) — same
  tweet-id or ≥0.6 title-token overlap → skip (or merge under `--force`) in all
  3 extractors
- [ ] Telegram push channel for check-in (optional; cockpit page covers it)
- [ ] Install daily launchd plists — needs the owner to run it himself:
  `cp xai/cron/com.hermes-agent.daily-*.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.hermes-agent.daily-7am.plist ~/Library/LaunchAgents/com.hermes-agent.daily-6pm.plist`

## Deferred

- full autonomous arbitrary code execution
- multi-machine orchestration
- production hardening of generated prototypes
- local model benchmark suite beyond Mac-fit triage
