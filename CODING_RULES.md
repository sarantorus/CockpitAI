---
title: xAI Coding Rules
created: 2026-06-05
updated: 2026-06-05
type: reference
bucket: knowledge
tags: [ai, agents, tooling, dev]
sources: [image:user-2026-06-05]
confidence: high
---

# xAI Coding Rules

This file captures the coding workflow principles from the supplied
Karpathy-style `CLAUDE.md` image and adapts them to this xAI vault.

Future coding agents must read this before editing code.

## Extracted Text

### Coding Workflow Principles

#### 1. Plan Mode First

- Use plan mode for any non-trivial task
- Write detailed specs up front
- Reduce ambiguity before writing code
- Lightweight inline plan for smaller tasks

#### 2. Verify Relentlessly

- Watch like a hawk in a good IDE
- Check assumptions, edge cases, tradeoffs
- Run tests, review diffs, verify correctness
- Do not blindly accept; stay in the loop

#### 3. Keep It Simple

- Avoid overengineering and bloated abstractions
- Prefer 100 lines over 1000
- Clean up dead code and cruft
- Ask: "Is there a simpler way?"

#### 4. Surgical Edits Only

- Change only what is necessary
- Do not touch unrelated code or comments
- Do not "improve" things that are not broken
- Minimize side effects and churn

#### 5. Goal-Driven Execution

- Give clear success criteria
- Write tests first, then make them pass
- Use tools in the loop
- Let the agent iterate until the goal is met

#### 6. Parallelize With Subagents

- Offload research, exploration, analysis
- Use subagents to keep context clean
- One task per subagent for focus
- Merge results back with judgment

## Core Principles

- Simplicity First: minimal code that solves the problem. Nothing speculative.
- No Laziness: find root causes. No temporary fixes. Senior developer
  standards.
- Minimal Impact: only touch what is necessary. No side effects. No new bugs.

## Engineer Mindset

### Tenacity

Agents never get tired. Relentless iteration beats giving up. Stamina is a
force multiplier.

### Leverage

Give success criteria and watch it go. Imperative becomes declarative. Multiply
your leverage.

### Fun

Remove drudgery, focus on creativity. More courage, less blocking.

### Atrophy

Writing and reading code are different. Stay sharp intentionally.

### Speedups Are Not Just Faster

Do more, not just faster. Expand what you can build, not just how quickly.

### Slopocalypse

Brace for AI slop. Hype will be loud. Signal requires judgment.

## Questions To Keep Asking

- What happens to the 10x engineer gap?
- Do generalists increasingly outperform specialists with LLMs?
- What will LLM coding feel like in the future?
- How much of society is bottlenecked by digital knowledge work?

## TLDR

LLM agent capabilities crossed a threshold of coherence around December 2025.
This is a phase shift in software engineering. Intelligence is ahead;
integrations, workflows, and diffusion must catch up. 2026 will be a high
energy year as the industry metabolizes this new capability.

Ship small. Ship often. Keep learning.

## xAI-Specific Application

For this repo, these rules mean:

- Read `CLAUDE.md`, `DESIGN.md`, `CRAFT.md`, `DATA_MAINTENANCE.md`,
  `QUALITY.md`, and this file before code edits.
- Treat `scripts/check.py` as the regression gate.
- Keep generated shell execution disabled unless explicit safety work has been
  completed and approved.
- Prefer small, focused changes with a clean commit.
- Do not rewrite unrelated wiki pages, scripts, or generated state.
- Update docs and code together when behavior changes.
- Preserve data provenance, benchmark records, skip records, and handovers.
- When the repo is dirty, separate your changes from existing user/automation
  changes and never revert work you did not make.
- If a change touches selection, benchmarks, data health, or generated design
  docs, add or update a check so it cannot regress silently.

## Commands

Run from `<repo>`:

```bash
git status --short
python3 scripts/check.py
git diff --check
git log --oneline -5
```
