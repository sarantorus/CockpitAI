# Case study — how a bookmark becomes work in YOUR project

> Two real bookmarks, traced through every pipeline step with the actual
> numbers from 2026-06-09. Written as a baseline: each step lists what can
> still go wrong, so future improvements have something concrete to beat.
>
> **Case A — codegraph** (tweet `2059282561545666610`, @cathrynlavery):
> "been starting to use codegraph in projects. It builds a local knowledge…"
> **Case B — glass refraction** (tweet `2062934834402799710`, @abjt14):
> "We've achieved glass on the web ✨ Real refractions. Real DOM…"

---

## Step 1 — Ingest + classify + score (`daily_process.py`, fast tier)

Every X bookmark gets a bucket and three scores (relevance to you, M3-Mac
fit, composite).

| | Case A codegraph | Case B glass |
|---|---|---|
| bucket (confidence) | `must_try` (0.87) | `must_try` (0.87) |
| relevance | **91** | **8** |
| mac_fit | 100 | 95 |
| composite | 47.3 | 21.4 |

Your check-in answers bias this step: `~/.xai_user_state.json` (focus/mood/
avoid) is injected into the classifier and scorer prompts; the avoid list
filters promotion.

*Failure caught here:* relevance is noisy — glass scored 8 yet turned out to
be a real TBMM fit. That's exactly why scoring is not the last word; the
assess step exists.

## Step 2 — Promote to must-try (`must_try/<slug>.md`)

High-signal items become a vault page with frontmatter (score, priority,
mac_fit, status: backlog). Both cases got pages. Dup hazard: Case A was
ingested twice under two slugs (`been-starting-to-use-codegraph-…` and
`codegraph-local-symbol-…`); Case B likewise (`real-css-glass-…` and
`we-ve-achieved-glass-…`).

*Fixed since:* **dedup-on-ingest** — same tweet-id or ≥0.6 title overlap now
skips/merges instead of writing a twin page.

## Step 3 — Assess: which project does this fit? (`assess_source.py`, agentic Sonnet)

The expensive, smart step. The agent reads the source link (WebFetch), the
tweet's image, and judges the idea against **each project's profile**
(purpose, stack, current_needs, NON-GOALS, real file layout) plus its
**memory ledger** (past decisions). Profiles are injected as text —
`live_read_dirs=0`, which cut assess tokens ~80-90%.

Case A verdict (real): `type=tool, owner_relevance=78, confidence=high` —
it WebFetched the actual GitHub repo and found facts not in the tweet
("~16% cheaper, ~58% fewer tool calls, 100% local"). Fits:
**xai 70 `integrate-tool`** ("read-only MCP, no shell exec → respects xai
NON-GOAL"). TBMM scored low *on purpose* — TBMM's NON-GOALS list
"code-intelligence / dev-agent tooling".

Case B verdict (real): `type=technique, owner_relevance=42`. Fits:
**TBMM 62 `upgrade-component`** ("glass could skin card/modal components"),
xai 28.

*Fixed since:* profiles auto-refresh before every assess (2.3s); same
tweet-id assessed under a twin slug now **reuses the verdict** (zero LLM —
verified on Case A's twin pair); first Case A run returned empty (transient)
— re-run persisted.

## Step 4 — Route: Adopt vs Launch (ADR-0002 gating)

Interventions decide the path: `upgrade-component`/`integrate-tool`/
`add-skill`/… → **Adopt into the existing repo**. **Launch** (greenfield
`~/projects/<slug>/`) is offered ONLY when no project adopts. A skill is
never its own project — it's applied to one.

Case A: Adopt → xai. Case B: Adopt → TBMM. (Before this gate existed,
Case A wrongly spawned a junk greenfield folder — that incident produced
ADR-0002.)

## Step 5 — Owner override (`＋ Assign to project`, 2026-06-09)

You disagreed with Case A: you see codegraph value for TBMM despite its
NON-GOAL. One click pinned an owner fit (**TBMM 75 `integrate-tool`**,
machine's "no fit" preserved as `machine_fit_score`), the override row
landed on `projects/TBMM/memory.md`, and TBMM got its own Adopt button.
Future assessments see that ledger row — repeated overrides retrain the
fits and expose over-aggressive NON-GOALS (tracked in the calibration
report below).

## Step 6 — Adoption package (`prepare_task.py`, reasoning tier)

Generates `docs/tasks/task-<slug>-TASK.md`: what it is, why it matters to
THIS project, exact files to change, acceptance criteria, scoped prompt.

Case B exposed the pipeline's worst bug: package v1 named
`frontend/src/components/DiscoverCard.jsx` — **a file that does not exist**.
TBMM's UI lives in `static/design/*.jsx`. Root cause: the profile had stack
but no layout, so the model invented the conventional React structure.

*Fixed since (three layers):* profiles carry a **`## Layout` section** with
real paths; `prepare_task` injects the full profile as "use ONLY these real
paths"; and **`lint_package.py`** verifies every referenced path against the
target repo after generation — misses get a visible ⚠ section. Package v2
audit: **7/7 paths exist**, including the standalone Safari-test previews
(`cult-bg-preview.html`) and the real app port 4789.

## Step 7 — Master prompt (`master_prompt.py`, zero LLM)

One copyable handoff bundling every generated doc by absolute path + the
scoped task + acceptance + working rules. Auto-opens after Adopt/Launch;
also path-linted. Its final instruction closes the last mile: the
implementing Claude Code session must append one
`shipped|abandoned` row to the project's memory ledger — execution reality
flows back into future fits. Never hand-swap the project name in a prompt:
it embeds the working directory and fit rationale (that question is what
produced the Assign feature).

## Step 8 — Learning loops (what makes it self-improving)

| Loop | Mechanism | Real state 2026-06-09 |
|---|---|---|
| Daily check-in | cockpit questions → `checkins/_checkins.json` → biases step 1, appends project memory, closes follow-ups | first check-in: 3 answers, all 3 bridges fired |
| Backlog re-rank | after each check-in, open tasks re-scored vs your week → "Top picks for you now" | 4 picks, each tied to your stated focus |
| Backlog triage | 1 fast call ranks unassessed backlog; cron deep-assesses top 2/day | 60 reviewed → 17 queued (of ~450 never assessed) |
| Feedback | adopted/skipped/useful → injected into future assess prompts | 3 outcomes recorded |
| Calibration | machine fit vs your verdicts → `checkins/calibration-YYYY-MM.md` | separation **-0.5 pts** → fit_score not yet a trustworthy ranker (3 data points) |
| Weekly digest | balanced-tier synthesis of the week's answers + choices | first digest names 3 focus tasks |

## What this case study says to improve next

1. **Calibration needs data** — 3 outcomes is nothing. Rate every adoption
   (👍/👎 in the task drawer, or just answer the check-in follow-ups);
   at ~20 outcomes the separation number becomes meaningful and thresholds
   can be tuned from evidence.
2. **Relevance scoring missed glass (8/100)** — when calibration has data,
   compare step-1 relevance vs final outcomes too; the scorer prompt may
   need your taste profile, not just the focus line.
3. **NON-GOALS vs overrides tension** — Case A is one data point that
   TBMM's "no dev tooling" NON-GOAL is too broad. Second override on the
   same project = edit the profile (calibration report flags this
   automatically).
4. **Execution outcomes are untested** — no master prompt has been run to
   completion yet. The first real build (Case B is ready:
   `docs/prompts/real-css-glass-refraction-effect-for-web-MASTER.md`) is
   the true end-to-end proof; its shipped/abandoned ledger row will be the
   first execution datapoint.

---
_Written 2026-06-10 from live data: `_scored_bookmarks.json`,
`_assessments.json`, `projects/*/memory.md`, `checkins/`, session logs.
Treat as the baseline snapshot — regenerate the numbers, not the narrative._
