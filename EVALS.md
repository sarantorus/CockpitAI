---
title: xAI Evaluation and Benchmark Plan
created: 2026-06-04
updated: 2026-06-09
type: reference
bucket: knowledge
tags: [ai, agents, eval, tooling]
sources: [decision:2026-06-04]
confidence: high
---

# xAI Evaluation and Benchmark Plan

The loop becomes self-improving only when it measures outcomes and feeds those
measurements back into future selection.

## Evaluation Principle

Use eval-driven development for the autonomous agent. Each new capability needs
a small, repeatable check before it becomes trusted. Generative AI outputs are
variable, so the system needs structured evals rather than only traditional
unit tests.

## Core Metrics

Every experiment should record:

- `selected_at`
- source confidence
- category
- expected value
- expected risk
- scaffold generated: yes/no
- shell execution allowed: yes/no
- install attempted: yes/no
- install time
- install result
- verification result
- disk growth
- memory use, when measurable
- API spend, when measurable
- human usefulness rating, when available

Local model experiments additionally record:

- model name
- quantization
- disk footprint
- peak memory
- first-token latency
- tokens per second
- context window
- whether it fits M3 MacBook Pro 32 GB

Agent/software experiments additionally record:

- setup complexity
- integration effort
- whether it improves this xAI loop
- whether it reduces manual work
- whether it creates reusable scripts, docs, or evals

## Leaderboard

Benchmarks write to:

- `xai/knowledge/_benchmarks.json`
- `xai/knowledge/leaderboard.md`

The leaderboard should rank by category. A small agent workflow improvement
should not compete directly against a local model benchmark.

The current benchmark layer is scaffold/safety only. It confirms artifact
completeness, skip records, disk footprint, Mac-fit metadata, and that generated
shell execution remains disabled.

## Selection Feedback

Future candidate selection should down-rank:

- ideas that failed or were skipped for the same reasons before (by consulting historical records in `_skips.json` or `_benchmarks.json`)
- local models above the MacBook RAM/disk budget
- items with low source confidence
- duplicates of recently tested ideas
- ideas with high install risk and low expected learning value

Future candidate selection should up-rank:

- agent/software ideas that improve ingestion, wiki quality, evals, or coding
- small experiments with clear verification
- ideas that connect multiple feed sources
- tools that can be benchmarked quickly
- candidates with strong cross-source trend indicators (e.g. repeated bookmarks, X tweets, Reddit posts, Substack newsletters) compiled in `_trends.json`.

The selector should treat local model fit as one constraint among many. Other
use cases include agent tooling, evals, RAG/wiki systems, developer tools,
design tools, infra, and voice workflows.

## Owner Feedback Signals (ADR-0002 / ADR-0003)

Beyond scaffold benchmarks, the loop now measures owner outcomes:

- `record_feedback.py` — adopted / skipped / useful / not_useful per task,
  stored on the assessment record and the project memory ledger; the last 12
  outcomes are injected into every assess/prepare prompt.
- Check-in **follow-up questions** automatically request a useful/not_useful
  verdict 14 days after an adoption with no rating ("too_early" re-asks later).
- `rerank_backlog.py` re-scores the open backlog against the owner's stated
  week — selection feedback at the day scale, not just the benchmark scale.
- The **weekly digest** is the human-readable eval: what kinds of ideas earned
  their keep this week, and what keeps getting skipped.
