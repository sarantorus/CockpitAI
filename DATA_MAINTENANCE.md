---
title: xAI Data Maintenance Policy
created: 2026-06-04
updated: 2026-06-09
type: reference
bucket: knowledge
tags: [ai, agents, tooling, safety]
sources: [decision:2026-06-04]
confidence: high
---

# xAI Data Maintenance Policy

This vault is valuable only if its data stays trustworthy. The goal is not to
collect infinite notes. The goal is to build a maintained research memory that
gets cleaner, more connected, and more useful over time.

## Data Principles

- Preserve provenance: every note should say where the idea came from.
- Prefer enriching existing notes over creating duplicates.
- Keep failed, skipped, and high-RAM ideas as learning records.
- Archive instead of deleting.
- Treat generated state files as contracts, not random scratch files.
- Keep human-readable Markdown and machine-readable JSON in sync.
- Record why a decision was made, not only what changed.

## Data Classes

### Durable Knowledge

Location: `knowledge/*.md`

Use for concepts, tools, patterns, model notes, retained failures, and trend
synthesis. These are Obsidian-facing notes and should be readable by a human.

Maintenance:

- merge duplicate concept pages
- promote useful drafts
- archive stale one-offs
- add backlinks and related pages
- update confidence as evidence improves

### Candidate Experiments

Location: `must_try/*.md`

Use for concrete experiments that might become PRD/design/plan/scaffold work.

Maintenance:

- keep status current
- store skip reasons
- mark high-RAM local model items as knowledge/not-Mac-fit when appropriate
- avoid repeated attempts when benchmark history already explains a failure

### Implementation Notes and Scaffolds

Location: `implementation/`

Use for implementation notes and generated prototype folders.

Maintenance:

- every scaffold directory needs `manifest.json` and `skip.json`
- generated shell execution remains disabled by default
- result logs should explain whether execution was not run, skipped, failed, or
  completed

### Pipeline State

Locations:

- `knowledge/_benchmarks.json`
- `knowledge/_trends.json`
- `knowledge/_skips.json`
- `knowledge/_assessments.json` (verdicts + owner feedback history)
- `tasks/_tasks.json`, `tasks/_rerank.json`
- `projects/_registry.json`, `projects/_launches.json`
- `catchup_archive/topics_index.json`

Maintenance:

- JSON must remain valid
- rendered summary Markdown should exist for human review
- state files should not silently drift from source notes
- schema changes need a note in `log.md`

### Owner Check-ins and Project Memory (ADR-0002 / ADR-0003)

Locations:

- `checkins/_checkins.json` — append-style daily answer ledger. NEVER reset:
  this is the owner's longitudinal record; it survives server restarts and is
  git-tracked. Re-submitting a day replaces same-question answers in place.
- `checkins/digest-YYYY-Www.md` — weekly digests; one per ISO week, regenerate
  with `--force` only.
- `projects/<name>/profile.md` — scanner-drafted, owner-curated lens.
  `owner_edited: true` protects manual edits from `scan_projects --profiles`.
- `projects/<name>/memory.md` — append-only decision ledger. Do not rewrite
  history; rows collapse only on same (idea, status) re-assessment.
- `docs/prompts/<slug>-MASTER.md` — regenerable at any time from current
  artifacts (zero-LLM); safe to overwrite, pointless to hand-edit.

These are sidecar data (not wiki pages); `lint_wiki.py` ignores them.

## Lifecycle

Every item should move through a lifecycle:

```text
raw feed item
  -> classified bookmark/topic
  -> draft or durable note
  -> candidate experiment, if actionable
  -> PRD/design/plan/scaffold, if safe
  -> benchmark or skip record
  -> wiki writeback
```

Do not let items get stuck silently. If an item is not actionable, say why.

## Maintenance Cadence

Daily:

- ingest feeds
- owner check-in via the cockpit (biases scoring; re-ranks the backlog)
- update index and log
- run `scripts/check.py` (which includes the `scripts/data_health.py` report)
- run `scripts/data_health.py` directly to check for duplicate notes or stale drafts
- record skips and benchmarks

Weekly:

- generate the weekly digest (`scripts/weekly_digest.py` or the cockpit button)
- run `scripts/data_health.py` to audit contextual orphans and isolated nodes
- review low-confidence drafts
- inspect pending wikilinks
- merge duplicate concepts
- review benchmark leaderboard
- review skipped candidates
- review adoption follow-ups still answering "too_early"

Monthly:

- archive stale low-value notes
- review `not-mac-fit` local model ideas for changes in hardware/model support
  (see `knowledge/not-mac-fit-workflow.md`; run `scripts/select_next.py --validate-not-mac-fit --json`)
- check data state files for schema drift
- update roadmap and progress docs

## Red Flags

Stop and investigate when:

- broken wikilinks appear
- `_benchmarks.json` does not match implementation folders
- a generated design doc lacks craft sections
- candidate selection repeatedly chooses the same rejected idea
- many new notes have no backlinks
- daily archive grows but durable notes do not improve
- a script writes outside `xai/`

## Active Tooling

- [data_health.py](file://<repo>/scripts/data_health.py): Reports duplicate notes, stale drafts, unlinked pages, missing state summaries, and lifecycle-stuck items.

## Future Tooling

Next useful data maintenance scripts:

- `scripts/trend_index.py`: cross-source trend frequency
- `scripts/review_drafts.py`: promote/merge/archive draft notes
- `scripts/record_skip.py`: first-class skip records
