---
title: xAI Runbook
created: 2026-06-04
updated: 2026-06-09
type: reference
bucket: knowledge
tags: [ai, agents, tooling]
sources: [decision:2026-06-04]
confidence: high
---

# xAI Runbook

## Daily Flow

1. Owner check-in on the cockpit Check-in page (answers bias steps 3-5 and
   re-rank the backlog; a missed check-in is a silent no-op).
2. Ingest feeds.
3. Update the persistent daily archive.
4. Classify and score items (biased by `~/.xai_user_state.json`).
5. Update or create wiki notes.
6. Identify candidate experiments; assess project fit (adopt vs launch).
7. Generate PRD/design/plan/scaffold for safe candidates.
8. Owner adopts/launches from the cockpit → master prompt → Claude Code.
9. Skip execution unless the command is allowlisted.
10. Write benchmark or skip reason; record adoption feedback.
11. Update index, log, and leaderboard.

Candidate count is adaptive. The correct number may be zero.

## Cockpit

```bash
python3 ui/app.py 5179
# → http://127.0.0.1:5179/ui-redesign/
```

`ui/app.py` changes need a restart; `ui-redesign/{app.js,styles.css}` are
static — just reload the browser.

## Weekly Maintenance

Run:

```bash
python3.11 xai/scripts/trend_index.py
python3.11 xai/scripts/lint_wiki.py
python3.11 xai/scripts/data_health.py
python3.11 xai/scripts/select_next.py --top 5 --include-rejected
python3.11 xai/scripts/auto_loop.py --dry-run --top 10
python3.11 xai/scripts/bench.py --all
python3.11 xai/scripts/weekly_digest.py          # weekly check-in digest
python3.11 xai/scripts/rerank_backlog.py         # refresh "top picks for you now"
```

Review:

- roadmap status
- progress notes
- craft violations in new UI/design docs
- data maintenance issues from `DATA_MAINTENANCE.md`
- regression risks from `QUALITY.md`
- coding workflow violations from `CODING_RULES.md`
- broken wikilinks
- orphan notes
- pending drafts
- failed experiments
- high-RAM ideas retained as knowledge
- stale must_try items
- benchmark leaderboard
- topic trends from `trends.md`
- skipped candidates from `skips.md`

## Migration Rule

Root-level xAI files should move into `xai/`, but only after:

1. git repository exists in `xai/`
2. baseline checkpoint exists
3. paths are mapped
4. cron scripts are updated
5. smoke checks pass

`catchup.py` now lives in `xai/`. Keep the root virtualenv at
`<repo-parent>/venv_x` unless you do a dedicated environment
migration.

## Smoke Checks

Use these before and after any structural change:

```bash
PYTHONPYCACHEPREFIX=/private/tmp/xai-pyc \
  python3 \
  -m py_compile xai/scripts/*.py

python3 \
  xai/scripts/trend_index.py

python3 \
  xai/scripts/lint_wiki.py

python3 \
  xai/scripts/auto_loop.py --dry-run --top 5

python3 \
  xai/scripts/bench.py --all

python3 \
  xai/scripts/data_health.py

python3 \
  xai/scripts/check.py
```

## Design Review Checklist

Before accepting any UI, dashboard, digest, or generated design doc:

- Read `CRAFT.md`
- Confirm it is specific to the xAI research loop
- Confirm animation choices are purposeful and can use Transitions.dev patterns
- Confirm icon choices are functional; BnbIcons is reserved for playful
  isometric illustration moments
- Remove generic AI-product copy
- Verify the workflow has loading, empty, skipped, failed, and success states

## Product Owner Review

Use `OWNER_GUIDE.md` when deciding what to approve.

Daily questions:

- Did the check gate pass?
- What did the selector choose and reject?
- Did skipped items record useful reasons?
- Did new data enrich existing notes or create duplicates?

Weekly questions:

- Are low-confidence drafts decreasing?
- Are repeated trends becoming durable pages?
- Are benchmarks and skip records influencing selection?
- Are commits clean and scoped?
