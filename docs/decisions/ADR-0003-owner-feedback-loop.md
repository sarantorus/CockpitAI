---
title: ADR-0003 — Owner Feedback Loop (check-ins · backlog re-rank · skill routing)
created: 2026-06-09
updated: 2026-06-09
type: decision
bucket: knowledge
tags: [ai, agents, tooling, eval]
sources: [decision:2026-06-09]
confidence: medium
---

# ADR-0003 — Owner Feedback Loop

## Status
**Accepted (owner, 2026-06-09) — items 1, 2, 5 implemented same day.** Written from
the owner's 2026-06-09 review question: "is the end-to-end agent self-learning? does
it ask me questions? is there a cron that learns how my day/projects are going and
re-evaluates which bookmarks help me?"

Implementation (2026-06-09 night):
- **Item 1+2 → cockpit Check-in page** (`scripts/checkin.py`, `/api/checkin`):
  core + project-pulse + follow-up + backlog questions; answers persist in
  `checkins/_checkins.json` and bridge to user-state / project memory / feedback.
- **Item 5 → follow-up questions** surface automatically for adoptions ≤14 days
  old without a useful/not_useful verdict; answers route through `record_feedback`.
- **Added: weekly digest** (`scripts/weekly_digest.py`) — owner-requested trend
  synthesis across answers → `checkins/digest-YYYY-Www.md`.
- **Added: master prompt** (`scripts/master_prompt.py`) — copyable Claude Code
  handoff bundling all generated docs, on Adopt and Launch.
- **Item 3 → backlog re-rank** (`scripts/rerank_backlog.py`, same day): open/prepared
  tasks re-scored against the freshest owner state (one fast-tier call, zero-LLM
  fallback) → `tasks/_rerank.json`; "Top picks for you now" on the Check-in page,
  auto-recomputed after each check-in save.
- **Still open:** item 4 (skill routing into new launches — partially exists via
  `seed_skills_loops` at launch time); Telegram transport (1b); cron install.

## Context — honest audit of what exists today

The bookmark→project half of the loop is real and recent (ADR-0002):

| Capability | State |
|---|---|
| Bookmark → project fit (scores, interventions, UI-aware prefilter) | ✅ live |
| Per-project lens (`profile.md` NON-GOALS) + ledger (`memory.md`) | ✅ live |
| Skill ≠ project: adopt vs launch routing, launch gated to greenfield-only | ✅ live (ADR-0002) |
| Local-model path: `mac_fit` scoring, not-mac-fit retained as knowledge | ✅ live |
| Owner taste learning: `record_feedback` outcomes → injected into future prompts | ✅ live, thin |
| **Asking the owner questions** (morning questionnaire via Telegram) | ⚠️ **built but DEAD** |
| **Daily cron** (`com.hermes-agent.daily-7am/6pm.plist`) | ⚠️ **written, never installed** |
| **Re-evaluating OLD bookmarks when projects/owner state change** | ❌ does not exist |
| **Routing retained skills into NEW projects at launch** | ❌ does not exist |
| **"Did the adoption help?" follow-up** | ❌ manual only |

Why "dead": `cron/ask_morning.sh` + `parse_morning.sh` exist and `daily_process.py`
already reads `~/.xai_user_state.json` (focus / mood / avoid) at steps 2/3/3.5 — but
no crontab entry, the launchd plists were never copied to `~/Library/LaunchAgents/`,
Telegram creds are absent (`HTTP 400` in `ask_morning.log`), and the state file has
never been written. So the system **can** listen but is never asked anything, and the
state bias only touches **newly ingested** items — the existing backlog of assessed
bookmarks is never re-ranked as the owner's week evolves.

**Verdict on "is it self-learning?": it learns per-bookmark taste (feedback injection,
project memory) but it is not yet a closed loop — no live question channel, no
re-evaluation of prior knowledge against current owner/project state.**

## Decision (proposed, in priority order)

### 1. Revive the check-in channel (smallest fix first)
Install the existing launchd plists; make the questionnaire transport owner-reachable.
Options, cheapest first:
- **a. Cockpit check-in card** (no external deps): morning card in the UI, one tap →
  writes `~/.xai_user_state.json` via a new `POST /api/checkin`. Owner already opens
  the cockpit daily.
- b. Fix Telegram creds in `~/.hermes/.env` (keeps the push model; the scripts are done).
Recommend **a now, b later** — a push channel matters only once the loop has something
urgent to say.

### 2. Project-pulse questions, not just mood
Extend the questionnaire from `focus/mood/avoid` to per-project pulse:
*"Which project this week?" · "What did you ship yesterday?" · "Blocked on anything?"*
Answers append to `projects/<name>/memory.md` (the ADR-0002 ledger) and can update
`current_needs` in the profile. This is what makes fits track the owner's **actual
week**, not a static project description.

### 3. Nightly backlog re-rank (the missing "re-evaluate my bookmarks" piece)
New `scripts/rerank_backlog.py`, run by the existing daily cron:
- Input: all unadopted assessments (`_assessments.json` fits), fresh user state,
  per-project `current_needs` + recent memory.
- One cheap fast-tier call (batch, no agentic re-assess) → re-orders the backlog and
  emits **"top 5 for you now"** into the cockpit + daily digest, with one line each on
  *why now*.
- No page mutations → no mass-update concern; pure ranking artifact (`tasks/_rerank.json`).

### 4. Skill routing into NEW projects at launch
Skills apply to projects; they are never projects (gated since ADR-0002). The missing
half: when `launch_project.py` scaffolds a greenfield repo, query the vault for retained
`type: skill` pages matching the new project's domain/tags and write a
`SKILLS_TO_TRY.md` into the scaffold (and seed `.claude/skills/` when the page carries a
concrete skill file). Retained skills stop being write-only knowledge.

### 5. Adoption outcome follow-up
N days (default 7) after `record_feedback --outcome adopted`, the daily run asks
*"did <slug> actually help <project>?"* via the check-in channel → records
`useful/not_useful`. Closes the loop that makes future fit scores trustworthy.

## Consequences
- + The loop becomes bidirectional: the system asks, the owner answers, prior knowledge
  gets re-valued — self-learning in the sense the owner means.
- + Reuses everything already built (morning_state, daily_process hooks, memory ledger,
  feedback records); items 1–2 are wiring, not new architecture.
- − Item 3 adds one daily LLM call (fast tier, capped).
- − A check-in unanswered must stay a silent no-op (morning_state fallback philosophy
  already guarantees this).

## Rollout order
1 → 2 → 3 (each independently shippable; 4 and 5 after the loop is observed live for a
few days).
