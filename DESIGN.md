---
title: xAI System Design
created: 2026-06-04
updated: 2026-06-09
type: design
bucket: knowledge
tags: [ai, agents, tooling]
sources: [decision:2026-06-04]
confidence: high
---

# xAI System Design

This file is the canonical design document for the xAI vault and autonomous
research loop. Per-feature design documents still live in `docs/designs/`, but
this file defines the product architecture. Product craft rules live in
`CRAFT.md` and are mandatory for any UI, dashboard, digest, prototype, or
per-feature design.

## Product Goal

Build a persistent Obsidian-style research wiki that watches daily social and
technical feeds, turns high-signal items into durable knowledge, proposes useful
agent/software experiments, and improves its future choices from measured
outcomes.

The system optimizes for agent/software ideas first. Local model experiments
are secondary and should only become must-try items when they plausibly fit an
M3 MacBook Pro with 32 GB RAM or are strategically important enough to flag.

## Project-Specific Context

This is not a generic AI dashboard. It is a personal research operating system
for a user who wants social and technical feeds to become a compounding wiki,
experiment queue, benchmark history, and product memory.

The system must keep the user oriented:

- what the feeds are saying repeatedly
- what is genuinely new
- what should become a durable wiki note
- what should become a scaffold-only experiment
- what should be skipped, archived, or kept as knowledge
- what changed since the last checkpoint
- what the agent believes and why

Every future LLM should optimize for context preservation, provenance,
checkpoints, and measured learning over speed theater.

## Vault Boundary

`xai/` is the Obsidian vault and should become its own git repository.

All xAI-related source, docs, generated wiki pages, scripts, runbooks, archived
digests, and benchmark records live under `xai/`. The root virtualenv remains
outside the vault so it is not committed or opened as Obsidian content.

## Architecture

```mermaid
flowchart TD
  feeds["X / Reddit / Substack / GitHub / HF / HN / arXiv"] --> ingest["Ingest"]
  ingest --> classify["Classify + score"]
  classify --> wiki["Obsidian wiki pages"]
  classify --> candidates["Candidate experiments"]
  wiki --> context["Persistent context"]
  candidates --> assess["Assess vs project profiles + memory (ADR-0002)"]
  assess -->|fits existing| adopt["Adopt into project"]
  assess -->|nothing adopts| launch["Launch greenfield"]
  assess -->|no fit| knowledge["Keep as knowledge"]
  adopt --> master["Master prompt -> Claude Code"]
  launch --> master
  candidates --> gate["Policy gate"]
  gate -->|safe| scaffold["PRD -> Design -> Plan -> Scaffold"]
  scaffold --> evals["Benchmark + verification"]
  evals --> leaderboard["Leaderboard"]
  leaderboard --> select["Adaptive future selection"]
  context --> select
  owner["Owner check-in (cockpit, ADR-0003)"] --> state["User state + project memory + feedback"]
  state --> classify
  state --> assess
  state --> rerank["Backlog re-rank: top picks now"]
  state --> digest["Weekly digest"]
```

## Core Flows

### Daily Archive Flow

Every feed item should become part of a persistent archive. New feed items are
not just rendered as a digest; they should update existing topic pages, add
context to prior stories, or create a new note when the idea is genuinely new.

The archive should preserve:

- source URL and date
- raw excerpt or exact tweet text
- resolved links
- topic classification
- why the item mattered
- relation to prior notes
- whether it created, enriched, or contradicted an existing idea

### Wiki Flow

The wiki is the long-term memory. It should favor stable notes over one-off
daily summaries.

- `knowledge/` stores durable concepts, tools, models, patterns, and rejected
  high-RAM ideas.
- `implementation/` stores tools/repos/frameworks that can be used or tested.
- `must_try/` stores concrete experiments worth attempting.
- `docs/prds/`, `docs/designs/`, and `docs/planning/` store generated product
  artifacts for experiments.
- `docs/decisions/` stores architectural decisions.

### Experiment Flow

The system may generate PRD, design, and planning documents automatically.
Autonomous shell execution is disabled until allowlists, benchmarks, and safety
checks exist.

Candidate count is adaptive, not fixed. Some days the correct number is zero;
some days it is more than one. Selection depends on fit, source confidence,
risk, expected learning value, and previous benchmark outcomes.

### Owner Feedback Flow (ADR-0003)

The loop is bidirectional: the system asks, the owner answers, prior knowledge
gets re-valued.

- The cockpit **Check-in** page asks daily questions (focus/mood/shipped/
  blockers/avoid, per-project pulse, adoption follow-ups, stale-backlog nudge).
- Answers persist in `checkins/_checkins.json` and bridge to
  `~/.xai_user_state.json` (biases classify/score/promotion),
  `projects/<name>/memory.md`, and `record_feedback`.
- After every check-in the open backlog is **re-ranked** against the owner's
  stated week (`tasks/_rerank.json` → "Top picks for you now").
- A **weekly digest** synthesizes the answers + adoption feedback into
  patterns and named next-week focus tasks.
- An unanswered check-in is a silent no-op — a missed morning never breaks a run.

### Adoption Flow (ADR-0002)

Skills/tools/techniques are applied TO projects; they are never projects
themselves. Assessment judges each idea against per-project profiles
(incl. NON-GOALS) and memory, then routes: **Adopt** (upgrade-component /
integrate-tool / add-skill / …) into the existing repo, or **Launch**
greenfield ONLY when nothing adopts. Local-model ideas additionally gate on
M3/32GB `mac_fit`. Either route ends in a single copyable **master prompt**
that hands all generated docs to a Claude Code session in the target repo.

## Decision Policy

Use this priority order:

1. Agent/software ideas that improve the research loop, coding workflow,
   automation, evaluation, or wiki quality.
2. Small experiments that can be scaffolded and evaluated cheaply.
3. Local model experiments only when RAM/disk/latency fit the M3 32 GB machine
   or when the idea is important enough to retain as knowledge.
4. High-RAM or unsuitable local models become knowledge notes, not must-try
   execution tasks.

## Design Docs

There are two design-document layers:

- `DESIGN.md`: system-level design and operating policy.
- `docs/designs/<slug>-DESIGN.md`: per-experiment implementation design.

Every per-experiment design should include:

- project-specific context from this vault
- source and provenance
- problem statement
- user workflow
- proposed approach
- alternatives considered
- file layout
- visual craft plan from `CRAFT.md`
- transition and animation plan
- icon plan
- execution risk
- benchmark plan
- rollback plan
- reason the experiment should or should not run locally

## Product Craft

All user-facing work must follow `CRAFT.md`.

Default visual references:

- Transitions.dev for practical CSS/React transition patterns
- BnbIcons for playful isometric icons when useful
- Lucide-style line icons for functional controls
- Radix/shadcn-style primitives when building dense operational UI

The design bar is: clear, useful, evidence-rich, safe, and a little fun. Avoid
generic AI copy, decorative dashboards, fake metrics, and visual noise.

## Readiness

The current foundation is ready for controlled wiki building and scaffold-only
experiments. It is not ready for unattended shell execution.

Required before daily autonomous execution:

- git checkpoint for `xai/`
- clean lint rules for vault pages
- persistent artifact manifest for each generated experiment
- benchmark and leaderboard loop
- command allowlist
- adaptive 0-N selection policy
- daily archive writeback into existing notes
