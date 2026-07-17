---
title: ADR-0001 — xAI Vault Boundary and Automation Policy
created: 2026-06-04
updated: 2026-06-04
type: decision
bucket: knowledge
tags: [ai, agents, tooling, safety]
sources: [decision:2026-06-04]
confidence: high
---

# ADR-0001 — xAI Vault Boundary and Automation Policy

## Status

Accepted.

## Context

The project started as a root-level Hermes workspace with digest scripts,
Telegram bot files, generated archives, and an `xai/` knowledge folder. The goal
has shifted toward a persistent Obsidian-style autonomous research vault.

The user clarified:

- `xai/` should be the Obsidian vault
- `xai/` can be its own git repository
- autonomous generated shell execution should be disabled until allowlists and
  benchmarks exist
- agent/software ideas should be prioritized over local model experiments
- high-RAM or failed model ideas should remain as knowledge
- daily archives should persist and enrich context over time

## Decision

`xai/` is the product boundary, Obsidian vault, and git repository.

All xAI source, docs, wiki pages, generated planning artifacts, archive sidecars,
and runtime scripts should live under `xai/`. The root virtualenv remains
outside the vault.

The active automation policy is scaffold-only until safety and eval systems are
implemented.

## Consequences

Positive:

- Obsidian can open the whole product memory as one vault
- git history now tracks product docs and source together
- future agents have a single entry point
- generated execution is constrained by explicit policy

Tradeoffs:

- legacy docs mention old root paths
- catchup runtime is large and now part of the vault repo
- generated HTML archives are present on disk but ignored by git
- future migration work must preserve cron and virtualenv assumptions

## Follow-Ups

- Add `scripts/check.py`
- Add benchmark/skip record schema
- Add scaffold artifact manifest validation
- Update old handovers only if they become actively misleading

