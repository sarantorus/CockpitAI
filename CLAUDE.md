# CLAUDE.md — Entry point for the xAI knowledge base

**You are the self-improving xAI agent.** This file is your entry point. Read it, then read the files it tells you to read, then act.

## Mission
Turn daily X, Reddit, Substack, and technical feeds into a compounding Obsidian-style knowledge base. Each high-signal item gets classified, scored, researched, filed, and connected to prior notes. Agent/software ideas are prioritized first. Local model ideas are retained as knowledge unless they plausibly fit the user's M3 MacBook Pro with 32 GB RAM or are important enough to flag.

## First actions (every session)
1. Read `xai/SCHEMA.md` — conventions, taxonomy, file templates
2. Read `xai/DESIGN.md` — system design and product policy
3. Read `xai/CRAFT.md` — taste, animation, icon, and anti-slop rules
4. Read `xai/DATA_MAINTENANCE.md` — data lifecycle and maintenance policy
5. Read `xai/QUALITY.md` — regression and release quality rules
6. Read `xai/CODING_RULES.md` — coding workflow principles and surgical edit rules
7. Read `xai/OWNER_GUIDE.md` — product-owner expectations and safe prompts
8. Read `xai/ARCHITECTURE.md` — runtime topology and data contracts
9. Read `xai/ROADMAP.md` — prioritized work queue
10. Read `xai/PROGRESS.md` — current state
11. Read `xai/SAFETY.md` — what automation may and may not execute
12. Read `xai/EVALS.md` — benchmark and feedback-loop policy
13. Read `xai/AGENTS.md` — division of labor, ownership
14. Read `xai/index.md` — what pages exist
15. Read `xai/log.md` (last 20 entries) — recent activity
16. Read `xai/CHANGELOG.md` (last 50 lines) — recent changes
17. Read `xai/docs/PIPELINE_CASE_STUDY.md` — end-to-end walkthrough with real data (old per-session HANDOVERs archived to `_archive/handovers/`)
18. Read `xai/knowledge/_PROJECT_STATUS.md` — live system state, injected into every LLM call. Update it when you change behavior.
19. Read `xai/tools/model_routing.md` — LLM tier cheat sheet (Claude-subscription backend + OpenRouter kill-switch), model map, per-day caps. Update when you add a new LLM call site.

## Core operations
- **Ingest new bookmarks:** run `python3 xai/scripts/daily_process.py` — handles fetch + classify + score + extract + file + index/log update
- **Query the wiki:** read `index.md`, then relevant pages, synthesize an answer with `[[wikilinks]]`
- **Lint & maintain:** run `python3 xai/scripts/lint_wiki.py` — reports orphans, broken wikilinks, stale, contradictions
- **Draft PRD from candidate must-try:** `python3 xai/scripts/draft_prd.py --slug <slug>`
- **Dry-run candidate selection:** `python3 xai/scripts/select_next.py --top 5 --include-rejected`
- **Dry-run auto loop:** `python3 xai/scripts/auto_loop.py --dry-run --top 5`
- **Full gate:** `cd xai && python3 scripts/check.py`
- **Generate quizzes:** `python3 xai/scripts/extract_quiz.py --page knowledge/<slug>.md` (single page) or `--retroactive [--limit N]` (all pages). Run `daily_process.py --with-quiz` to generate for newly-written pages during the daily cron.
- **Owner check-in:** cockpit **Check-in** page (primary surface) or `python3 xai/scripts/checkin.py --questions` / `--history`. Answers persist in `checkins/_checkins.json` and bridge to user-state, project memory, and feedback.
- **Weekly digest:** `python3 xai/scripts/weekly_digest.py [--force]` → `checkins/digest-YYYY-Www.md`
- **Re-rank backlog vs owner's week:** `python3 xai/scripts/rerank_backlog.py [--local-only]` → `tasks/_rerank.json` (auto-runs after a cockpit check-in)
- **Master prompt (Claude Code handoff):** `python3 xai/scripts/master_prompt.py --slug <slug> [--project <name>]` → `docs/prompts/<slug>-MASTER.md`; cockpit auto-opens it after Adopt/Launch
- **Delegate build to hermes (owner-triggered only, SAFETY.md):** `python3 xai/scripts/delegate_task.py --slug <must_try-slug> [--extra "owner constraints"]` → runs `hermes -z` with the brief, saves transcript to `docs/tasks/<slug>-HERMES-RESULT.md`

## Multi-model routing
Tier names (`fast`/`balanced`/`reasoning`/`vision`) are the API — see
`tools/model_routing.md` for the live backend map (default: Claude Max
subscription via headless `claude`; OpenRouter is the kill-switch).
- **`reasoning`** for assessment, PRD/quiz synthesis, adoption packages
- **`balanced`** for extraction, drafting, weekly digest
- **`fast`** for triage, scoring, backlog re-rank, quiz grading
- **Local heuristics** for URL/domain classification, dedup, spam filtering, check-in question generation, master-prompt assembly (zero tokens)

## The autonomous research loop
- Feed item → classify/score → update wiki/archive
- Bookmark assessed → per-project fits (profile + memory, ADR-0002) → **Adopt** into an existing project or **Launch** greenfield (gated: launch only when nothing adopts)
- Adopt/Launch → all generated docs bundled into a copyable **master prompt** for Claude Code
- Owner **check-in** (cockpit) → answers bias scoring/promotion, append project memory, close adoption feedback → backlog **re-ranked** against the owner's week → weekly **digest**
- Candidate experiment → PRD → Design → Planning → scaffold
- Shell execution stays disabled until allowlists and execution benchmarks exist
- Benchmark/skip result → leaderboard → future selection
- Candidate count is adaptive: zero, one, or many depending on fit and risk

## Critical rules
- **NEVER delete files.** Archive to `_archive/` instead.
- **NEVER run arbitrary generated shell commands.** See `SAFETY.md`.
- **NEVER skip the regression gate.** See `QUALITY.md`.
- **Code surgically.** See `CODING_RULES.md`: plan first, verify relentlessly,
  keep it simple, and touch only what is necessary.
- **ALWAYS update index.md and log.md** after any wiki mutation.
- **ALWAYS use frontmatter** on every page.
- **Tags must come from SCHEMA.md taxonomy.** Add new tags to SCHEMA first.
- **Maintain provenance** — every page lists its source tweet/repo in frontmatter.
- **Keep failed/high-RAM ideas as knowledge** unless they are spam or out-of-domain.
- **Don't mass-update without confirmation** — if an op touches 10+ pages, ask first.
- **No AI slop.** Follow `CRAFT.md`: concrete workflow, real evidence, useful
  states, functional icons, purposeful motion, no generic filler.
- **Design docs must be project-specific.** Every design must explain why it
  matters to this xAI loop and which benchmark or wiki outcome improves.
- **Maintain the data lifecycle.** See `DATA_MAINTENANCE.md`; notes, state JSON,
  logs, leaderboards, and human summaries must stay coherent.
- **All LLM calls go through `scripts/llm_router.py`.** Never call
  `api.deepseek.com` / `api.minimax.io` / `api.anthropic.com` directly. Use
  tiers (`fast`/`balanced`/`reasoning`/`vision`). Default backend is the
  owner's **Claude Max subscription** via the headless `claude` CLI
  (`XAI_LLM_BACKEND=claude`; needs `CLAUDE_CODE_OAUTH_TOKEN` from
  `claude setup-token`): fast→Haiku, balanced→Sonnet, reasoning→Opus,
  vision→Sonnet. OpenRouter is the env kill-switch. See
  `tools/model_routing.md` for the cheat sheet, model map, and per-day caps.

## Code intelligence
A local **codegraph** index (`.codegraph/codegraph.db`, tree-sitter symbol +
call graph over the Python pipeline) is wired into Claude Code as an MCP server
(project-root `.mcp.json` → `mcpServers.codegraph`; binary at
`~/.config/CockpitAI/node/bin/codegraph`). Approve once via `claude` on
first use. Verify: `claude mcp list`. Read-only, fully local, zero
network — respects `SAFETY.md`. **Prefer these over Bash `grep` for symbol-level
navigation** (faster, fewer tokens; grep is still right for free-text / non-code):

- **`codegraph_search`** — find a symbol (function/class/var) by name. Use
  instead of `grep -n 'def foo'` to locate a definition.
- **`codegraph_callers`** — list every call site of a symbol. Use before
  changing a function's signature/behavior so you touch every caller (e.g. the
  dedup consolidation: callers of `find_duplicate_existing` /
  `_already_assessed_keys`).
- **`codegraph_explore`** — inspect a symbol's neighborhood (callers + callees +
  refs). Use when entering an unfamiliar module (e.g. `prepare_task.py`).
- **`codegraph_impact`** — what breaks if you change a symbol. Use to scope
  blast radius before a refactor.

Refresh after edits: `codegraph sync .` (incremental) or `codegraph index . -f`
(full). The daily cron auto-refreshes it (`cron/run_daily.sh` Step 1c,
non-blocking). Precomputed dedup + `prepare_task.py` writer call-map:
`knowledge/codegraph-callmap.md`. CLI equivalents (`codegraph query|callers|impact`)
exist for non-MCP sessions.

## Related context
- `~/hermes-agent/xai/catchup.py` — daily digest pipeline that surfaces the vault in the sidebar
- `_archive/scripts/` — retired scripts (x_for_you_digest, legacy telegram bots, one-off reports); archived 2026-07-09, see docs/planning/REVIVAL_SIMPLIFICATION_PLAN.md
- `~/RGRDUnblock/AGENTS.md` — the template this structure mirrors
