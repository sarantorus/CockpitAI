---
title: xAI Progress
created: 2026-06-04
updated: 2026-07-09
type: summary
bucket: knowledge
tags: [ai, agents, tooling]
sources: [log:2026-06-04, log:2026-06-05, log:2026-06-06, log:2026-06-07, log:2026-06-08a, log:2026-06-08b, log:2026-06-08-PM, log:2026-07-09]
confidence: high
---

# xAI Progress

## Current State

**Revived 2026-07-09** after a month-long silent outage (cron auth/PATH — see
log.md + CHANGELOG). The loop is now fully closed and unattended: launchd runs
the pipeline 7am/6pm, and a zero-LLM Telegram digest (`scripts/push_digest.py`)
pushes the top assessments to the owner's phone each run. Phase 1 of
`docs/planning/REVIVAL_SIMPLIFICATION_PLAN.md` executed: 10 orphan scripts,
`legacy/`, and 53 MB of render junk archived; codegraph index resynced.

The xAI project is an Obsidian-style vault and git repository under `xai/`.
The catchup runtime, archive sidecar, X helpers, wiki pages, generated artifacts,
and operating docs live inside the vault. The root folder only keeps the
external virtualenv and local cruft.

## Completed

- Daily catchup digest exists and lives in `xai/catchup.py`
- X/Reddit/Substack archive exists in `xai/catchup_archive/`
- Topic index exists at `xai/catchup_archive/topics_index.json`
- Knowledge, implementation, and must_try buckets exist
- PRD/design/planning artifact chain exists
- Scaffold-only auto loop exists
- `xai/` git repo has baseline and migration commits
- System docs exist:
  - `DESIGN.md`
  - `ARCHITECTURE.md`
  - `RUNBOOK.md`
  - `SAFETY.md`
  - `EVALS.md`
  - `ROADMAP.md`
  - `llms.txt`
- Wiki lint no longer reports false hard breakage for pending concept links
- `scripts/check.py` validates compile, hard lint failures, auto-loop dry run,
  scaffold manifests, and data health warning counts
- `scripts/data_health.py` reports duplicates, stale drafts, orphans, state discrepancies, and lifecycle-stuck items
- Existing Unsloth scaffold discrepancy has been repaired in scaffold-only mode
- Generated experiments now include `manifest.json` and `skip.json`
- `scripts/bench.py` records non-executing scaffold/safety benchmarks
- `knowledge/_benchmarks.json` and `knowledge/leaderboard.md` now exist
- `scripts/implement.py` refreshes benchmark records after scaffolding
- `scripts/select_next.py` performs adaptive use-case selection
- `scripts/auto_loop.py` defaults to scaffold-only and requires an explicit
  flag for generated shell execution
- `CRAFT.md` now defines product taste, animation, icon, and anti-slop rules
- `DATA_MAINTENANCE.md` defines data lifecycle, retention, and state-file policy
- `QUALITY.md` defines regression prevention and definition of done
- `OWNER_GUIDE.md` gives novice-safe product owner review rules
- `scripts/trend_index.py` indexes keywords/topics across bookmarks, HTML archives, and X tweets, writing `_trends.json` and rendering `trends.md`
- `scripts/select_next.py` applies trend boosts (max +30.0) from `_trends.json` to candidates based on keyword matches and writes skipped candidates to `_skips.json` and `skips.md`
- `scripts/check.py` validates `_trends.json` and `_skips.json` compilation and consistency with `trends.md` and `skips.md`
- Created `docs/wiki/NOTE_STYLE.md` defining note standards, tags, confidence levels, and promotion workflow
- Implemented `scripts/review_drafts.py` supporting `list`, `publish` (promote), and `reject` (archive) operations for auto-generated drafts
- Integrated `--publish-draft` and `--reject-draft` flags in `catchup.py`
- Updated Concept Maps in `index.md` to point dynamically to promoted notes or draft notes
- Added drafts pending consistency checks to `check.py`
- Promoted all 8 low-confidence drafts (`agents`, `code`, `infra`, `labs`, `local`, `models`, `multimodal`, `training`) to high-confidence durable wiki pages

- Created `scripts/command_scan.py` to statically verify scaffold shell scripts against SAFETY.md allowlist and directory isolation bounds
- Integrated command scanner validation into `implement.py` and `auto_loop.py` execution blocks
- Added mock-based scanner validation to check gate in `scripts/check.py`
- **Trending sources wired** (commit f4d2f18) — 4 new fetchers in `scripts/ingest_trending.py`: Hacker News, GitHub Trending, Hugging Face, arXiv. Fail-soft, deduped against X bookmarks, enabled in both daily cron plists via `--trending-all`. Adds ~40 items/run.
- **Score-based must_try promotion** (commit 81f707b) — step 3.5 in `daily_process.py`. Items with M3 `relevance >= 75 AND mac_fit >= 80` get force-promoted to `must_try` when the classifier missed them. X-bookmark tiebreaker +5, capped at 5 per run. Catches first-person runnable reports (e.g. "I got Gemma 4 12B running on my 24GB MacBook Pro") that the classifier buckets as `knowledge`.
- **M3 think-block fix** (commit 1f563a2) — M3 wraps responses in `<think>...</think>`; added `_strip_thinking_and_fences()` to 4 LLM sites. Without it, scoring fell back to 50/50 for every item.
- **User-state personalization** (commit 81f707b) — `scripts/morning_state.py` + `cron/ask_morning.sh` + `cron/parse_morning.sh` reads a morning questionnaire from Telegram and biases the classifier + scorer with focus / mood / avoid. Avoid list also filters `must_try` promotion. Env-agnostic, safe no-op when not configured.
- **`knowledge/_PROJECT_STATUS.md` + `scripts/bump_project_status.py`** (commit 6b3260f) — live system-state doc injected into all 4 LLM prompts as a ~300-token "current state" block. Bump helper appends a new versioned entry at session-end. The next agent's first read.
- **Gate is read-only** (this commit) — `scripts/check.py` no longer touches `knowledge/_skips.json`. Added `--no-write` to `select_next.py` and threaded through `auto_loop.py --dry-run`. `check.py` passes it on every dry-run. Checked: hash unchanged across 2 consecutive runs.
- **2 hard lints fixed** (this commit) — `[[CI/CD]]` broken wikilink resolved via new `knowledge/cicd.md` stub + lowercase slug rewrite. `gemma-4-12b-mtp` duplicate stem resolved by renaming the concept page to `knowledge/mtp-speculative-decoding-on-mlx-vlm.md` and pointing the implementation page to it.
- **Cockpit UI dark-mode polish** (2026-06-06) — `ui-preview/styles.css` contrast fixes for warn pills, readonly pills, notes, secondary buttons, tags, point chips, ghost buttons. `ui/app.py` got `/api/user-state` route. `ui-preview/index.html` + `app.js` got theme toggle, focus banner, compact curation thumbnails, captioned media figures, zero-click auto-previews. End-to-end `daily_process.py` dry-run completed clean.
- **Merge-into-existing-note** (2026-06-07) — `extract_knowledge.py` and `extract_implementation.py` now merge new sources into existing notes when run with `--force` and the slug already exists. Default `skip_existing=True` flow is unchanged (so the daily cron is unaffected). 4 shared helpers added to `_extract_common.py` (`parse_markdown_note`, `parse_markdown_sections`, `get_original_handle`, `merge_sources`); `KNOWLEDGE_MERGE_SYSTEM` + `IMPL_MERGE_SYSTEM` prompts and `render_merged_*_md()` helpers wire it up. On merge failure the existing note is preserved. `cron/README.md` now documents the Telegram env vars and crontab entries for the morning questionnaire. Gate green (19/19).
- **OpenRouter LLM routing** (2026-06-07) — `scripts/llm_router.py` is the only LLM call site in the project. 4 tiers (`fast`/`balanced`/`reasoning`/`vision`) map to OpenRouter model chains with auto-fallback. Per-day caps. Usage logged to `knowledge/_llm_usage.json`. The 3 sites that previously hit `api.deepseek.com` / `api.minimax.io` directly (`classify_bookmarks.py`, `score_bookmarks.py`, `extract_media.py`) now route through the router. `call_deepseek` in `_extract_common.py` is now a thin shim routing to `balanced`. No more direct OpenAI-compatible urllib calls in the codebase. `tools/model_routing.md` documents the tier defaults, per-task call-site inventory, and $1.24/day cost target. Gate green (19/19).
- **Quiz me button on every wiki article** (2026-06-07) — `scripts/quiz_prompt.py` holds the adapted Gist prompt + JSON schema + 5-level configs (ELI5 -> Expert, 4 MC + 1 free-text per level = 5x5 = 25 questions). `scripts/extract_quiz.py` is a 3-stage auto-research agent: (1) extract 5-8 concepts from the article via `fast` tier, (2) fetch external research via the existing `ingest_trending` HN/GH/HF/arXiv fetchers (deduped, capped at 10), (3) synthesize the quiz via `reasoning` tier (Opus). Results cached at `knowledge/_quizzes/<slug>.json`. `ui/app.py` exposes `GET /api/quiz?path=<wiki-page>` and `POST /api/quiz/grade` (M3 fast-tier grader). The cockpit UI now has a "Quiz me" button on every Inbox + must_try card, opening a Dribbble-style modal with concept chips, progress strip, MC + free-text input, model-answer reveal, and correct-streak tracking in `localStorage`. `daily_process.py` gets `--with-quiz [--quiz-force] [--quiz-limit N]` step 7.5 (idempotent, off by default). First quiz: `knowledge/_quizzes/auto-research-with-goal-for-rapid-app-improvement.json` (25 questions, 6 concepts, 2 external sources, 90s end-to-end on Opus). Gate green (19/19).
- **Opus-quality docs for parakeet must_try items** (2026-06-08) — `draft_prd.py` and `draft_design.py` now call `llm_router.call_llm("reasoning", ...)` directly (was the `balanced`-tier `call_deepseek` shim). Both got their `max_tokens` raised (1000/1200) to avoid Opus-truncation fallback. Generated Opus PRDs + Designs + heuristic IMPL plans for both parakeet slugs (`try-parakeet-06b-v3-model-in-moshi-for-fast-asr` P1 and `parakeet-06b-v3-asr-model-faster-than-whisper-large-turbo-v3` P2) and moved them to `in_progress`. JSON parse resilience: added `_try_repair_truncated_json` in `_extract_common.py` (strips the partial string and closes unclosed braces/brackets when Opus is cut off mid-token). `classify_bookmarks.py` and `score_bookmarks.py` prompts now explicitly require the `id` field on each list item; added position-based re-keying as a safety net. The earlier 0-promoted run today traced back to M3 returning list-items without `id`, so the by-id merge silently dropped all of them.
- **Maintenance pass** (2026-06-08 PM) — full audit of every unrecorded change since the last commit. Three previously-undocumented untracked files surfaced and catalogued: `scripts/llm_router.py` (396 lines, OpenRouter client + per-tier cap — see OpenRouter LLM routing entry above for the full description), `scripts/quiz_prompt.py` (285 lines, 5-level quiz system prompt), and `scripts/extract_quiz.py` (527 lines, 3-stage auto-research agent). `tools/model_routing.md` (122 lines, the LLM tier / model / cap cheat sheet) is now pinned as the canonical routing reference. The `knowledge/_quizzes/` cache directory and `knowledge/_llm_usage.json` cap tracker are now explicitly mentioned in `_PROJECT_STATUS` and PROGRESS. No code changes in this pass — pure bookkeeping. Gate: 19/19 GREEN. Wiki lint: clean.
- **Cockpit UI redesign wired to the live vault** (2026-06-08) — the redesigned
  prototype is now a server-backed surface at `/ui-redesign/` (root `/` redirects
  there; `ui-preview/` untouched). New `ui-redesign/{index.html,app.js,styles.css}`
  split from the single-file prototype with the embedded `DATA`/`DATA.docs` snapshot
  replaced by a `fetch()` data layer (`loadAll`/`reload`). New `scripts/build_graph.py`
  + `GET /api/graph` expose the `[[wikilink]]` backlink graph (cached by mtime/count
  signature). New `POST /api/approve` bumps must_try frontmatter (`status: approved`
  + `approved_docs`), logs to `log.md`, refreshes index — never triggers
  implementation (SAFETY honored). All owner actions wired to existing endpoints with
  toast + loading/error states: promote, prepare-docs/impl, async doc reader
  (`/api/file`), quiz (`/api/quiz` + on-miss generate + free-text grade), and a ⌘K
  palette over `/api/wiki/search`. Verified in-browser at 1280px: live data (269
  pages / 92 inbox / 15 must_try), zero horizontal overflow on all 5 views, doc
  reader renders markdown, approve writes status+log (tested with backup/restore),
  backlinks match the graph. Gate 18/18 GREEN. See
  `HANDOVER_2026-06-08-UI-REDESIGN.md`.

- **Project intelligence + routing (2026-06-09, ADR-0002)** — `assess_source.py`
  judges each bookmark against per-project `profile.md` (incl. NON-GOALS) +
  `memory.md` ledgers (`live_read_dirs=0`, ~80-90% assess-token cut). Cockpit
  routes by intervention: **Adopt** into an existing project, greenfield
  **Launch** only when nothing adopts. `record_feedback.py` outcomes re-inject
  into future verdicts.
- **Owner feedback loop (2026-06-09, ADR-0003)** — cockpit **Check-in** page
  (daily questions: core state, project pulse, adoption follow-ups, backlog
  nudge; durable history in `checkins/_checkins.json`, bridges to user-state /
  project memory / feedback), **weekly digest** (`weekly_digest.py` →
  `checkins/digest-YYYY-Www.md`), **backlog re-rank** (`rerank_backlog.py` →
  `tasks/_rerank.json`, "Top picks for you now", auto-runs after check-in),
  and **master prompts** (`master_prompt.py` → `docs/prompts/<slug>-MASTER.md`,
  one copyable Claude Code handoff per Adopt/Launch).

## Current Health

Latest known lint & health state (as of 2026-06-08 PM, post-omnibus-commit `d15c23d`):

- 270 wiki pages (192 `knowledge/` + 63 `implementation/` + 15 `must_try/`)
- 4 parakeet artifacts ready: 2 PRDs + 2 Designs (Opus) + 2 IMPL plans (heuristic) for the two parakeet must_try items
- 1 cached quiz (`auto-research-with-goal-for-rapid-app-improvement.json`); enable `--with-quiz` to generate more
- 3 low-confidence pages (`cicd` stub + 2 trending seeds)
- 300 data_health soft issues from the +60 trending ingest, all non-blocking:
  74 near-duplicate candidates (e.g. `neural-txt-*` ×3, `dopamine-fracking-*` ×3,
  `bradley-terry-*` ×2 — dedup not yet applied), 224 isolated graph nodes (new
  pages with no inbound/outbound wikilinks yet), 2 scaffold mismatches
  (`implementation/_archive` not registered in `_benchmarks.json`)
- 1413 pending concept links (mostly `[[eslint]]`, `[[code review]]`, etc. — concept seeds)
- 0 hard lint failures
- 0 broken wikilinks
- 0 duplicate stems
- 0 stale drafts / lifecycle-stuck items
- 0 missing frontmatter / bad bucket / bad date
- 0 missing from index
- 0 orphan pages
- 0 direct `api.deepseek.com` / `api.minimax.io` urllib calls in the codebase (all LLM calls now go through `scripts/llm_router.py`)
- Gate exits 0 (green) on 18/18 hard checks; only soft "Reddit 401" warning
  is non-blocking (user is mid-setup, env-cred issue)

## Active Product Policy

- Agent/software ideas first
- Local model ideas second
- Local models must fit M3 MacBook Pro 32 GB to become must-try execution
  candidates
- High-RAM or unsuitable models stay as knowledge
- Candidate count is adaptive: zero, one, or many
- Generated shell execution requires passing `command_scan.py` safety validator

## Next Concrete Step

1. Resolve the highest-traffic pending concept links (`[[eslint]]`, `[[code review]]`,
   `[[software documentation]]` — each referenced by 5+ pages). Either create
   stubs or convert to backtick-quoted text.
2. **3-pane inbox dashboard** is now live (TweetDeck-style). The previous 2-pane layout
   was dropping 36 of 60 items via `.slice(0, 24)` — fixed; pagination now shows the
   full corpus at 15 items/page (4 pages). Filter chips (All / Tweets / News) are
   wired and work. Left rail has Trends / Sources / Type facets with live counts.
2. ~~Get `TELEGRAM_HOME_CHANNEL` into `~/.hermes/.env`~~ — superseded by the
   cockpit **Check-in** page (2026-06-09), which writes the same state file.
   Telegram push is now optional; revive only if you want away-from-desk asks.
3. Fix Reddit 401 — re-check `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` in
   `~/.hermes/.env` against the values from https://www.reddit.com/prefs/apps
   (not your Reddit password). Soft warning, not blocking.
4. Review and commit the 60 trending-sources pages that landed this morning
   (auto-extracted, all at `confidence: medium`).
5. Refine the classifier's bucket logic so first-person runnable reports
   don't have to be force-promoted via step 3.5 (the band-aid is working,
   but the underlying prompt example is wrong).

## UI Workstream (2026-06-08 second session)

### On-demand quiz generation
- Added `POST /api/quiz/generate` to the cockpit backend. The Quiz me button
  in the UI now calls this synchronously on a cache miss, with a 3-stage
  progress UI (Concepts → External → Synthesis) while the 3-stage
  extract_quiz pipeline runs (60-120s on Opus typical).
- This removes the prior "No quiz cached" dead-end and the manual
  command-line hint.

### Doc reader popup
- New `openDocModal(path)` in `ui-preview/app.js`, with a Notion/Bear-style
  reader (`ui-preview/styles.css`, ~280 lines of new CSS).
- Triggered by clicking any of the clickable path rows in the Signal panel
  (PRD / Design / Plan / Implementation). Each row is now a real button
  (`<button class="doc-link">`) instead of plain text.
- Features: max 70ch typography, smooth scroll, dark/light theme aware,
  TL;DR summary (first 5 bullets from the doc, or first paragraph if no
  list), Open-raw link, ESC + click-outside dismissal.

### Health sweep results
- Before: 3 hard gate fails (lint, scaffolds, safety_scan) + 1 broken
  wikilink + 1 duplicate-stem + 2 install.sh violations + 3 "(insufficient
  content)" stub titles.
- After: 0 hard gate fails. Only soft warning is the pre-existing
  Reddit 401.
- All changes are surgical per CODING_RULES.md (no rewriting, no scope
  creep). The "archive is a deliberate state" rule is now honored by
  `scripts/check.py` in 4 places.
