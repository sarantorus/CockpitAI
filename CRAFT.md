---
title: xAI Product Craft Standard
created: 2026-06-04
updated: 2026-06-05
type: reference
bucket: knowledge
tags: [ai, agents, tooling, design]
sources: [decision:2026-06-04, transitions.dev, bnbicons.com]
confidence: high
---

# xAI Product Craft Standard

This file defines the product taste rules for any UI, dashboard, digest,
prototype, generated design doc, or user-facing workflow in the xAI vault.
Future agents must read this before designing or implementing product surfaces.

## First Principles

Build from the user's actual workflow, not from generic AI-product patterns.
This system is a research cockpit for one person who wants compounding insight,
clean code checkpoints, and low-regret experiments. The UI should feel useful,
sharp, calm, and slightly fun, not like a marketing template.

Every product surface should answer:

1. What changed?
2. Why does it matter?
3. What should I do next?
4. What is risky, stale, duplicated, or not worth running?
5. What evidence supports the recommendation?

## Taste Pass

Before shipping a UI or design doc, run a taste pass:

- remove generic filler text
- prefer dense, scannable information over hero fluff
- make the primary workflow visible in the first screen
- show source, confidence, status, and next action near each decision
- use restrained color with one or two meaningful accents
- avoid one-note purple/blue/slate/cream palettes
- use motion only to clarify state change or reward completion
- make empty, skipped, failed, and loading states feel intentional
- include delight where it helps orientation or motivation

## Impeccable Pass

Before committing, run an impeccable pass:

- no overlapping text or controls
- no clipped labels on mobile or desktop
- no decorative card-inside-card layouts
- every repeated item has a stable height or responsive constraint
- controls use real affordances: toggles, tabs, menus, sliders, icon buttons
- important actions have clear disabled/loading/success/error states
- every generated visual has a purpose
- every UI decision is tied to the user's research loop
- every prototype has a verification path

## Anti-Slop Rules

Do not ship AI slop:

- no vague "unlock insights" copy
- no fake dashboards with meaningless metrics
- no placeholder gradients as the main visual system
- no bloated landing pages when the user asked for a tool
- no icons or illustrations that do not map to the feature
- no generated install commands without safety review
- no local-model hype that ignores RAM, disk, latency, and user value
- no deleting failed ideas; record why they failed and keep the learning

## Animation Defaults

Use [Transitions.dev](https://transitions.dev/) for practical UI animation
patterns when building web surfaces. Prefer these patterns:

- card resize for expanding digest rows
- number pop-in for score/count changes
- notification badge for new trend evidence
- text state swap for status changes
- menu/modal/panel transitions for command surfaces
- page side-by-side for forward/back research navigation
- icon swap and success check for completion feedback
- skeleton loader and reveal for archive/wiki loading states
- tabs sliding for switching views
- tooltip transitions for dense controls

Motion should be quick, explain state, and never obscure reading.

## Icon Defaults

Use icons based on function:

- Lucide-style line icons for toolbars, commands, navigation, and compact UI
- [BnbIcons](https://bnbicons.com/) isometric icons for playful empty states,
  hero moments, onboarding cards, or digest category art
- generated isometric icons must be consistent as a set; avoid mixing random
  styles in the same screen
- icons should label the idea, not decorate the page
- prefer familiar symbols for save, search, filter, run, skip, benchmark, and
  archive actions

Useful icon prompts for BnbIcons:

- "isometric research notebook with linked nodes"
- "isometric benchmark leaderboard with checkmark"
- "isometric safe command terminal with shield"
- "isometric archive box with glowing feed cards"
- "isometric agent workflow with small tools"

## Additional References To Consider

Use these as optional taste references when the project needs them:

- Radix UI: accessible low-level primitives
- shadcn/ui: pragmatic component composition
- Lucide: functional line icons
- Motion / Framer Motion: production React animation
- Rive: animated product icons and state machines
- Observable-style notebooks: explainable data views
- Linear-style issue/workflow density: calm operational UI
- Obsidian graph/backlink patterns: durable knowledge navigation

Do not add a dependency just because it is listed here. Use it only when it
matches the current codebase and task.

## Inspiration Decks

When starting UI work for the local research cockpit, review
[docs/design-inspiration/README.md](docs/design-inspiration/README.md) first.
The 10 decks map current design references to xAI-specific surfaces:

- mission control and daily state
- command palette and read-only navigation
- Obsidian-style graph/wiki exploration
- trend radar and source evidence
- experiment board and benchmark history
- agent command center and handovers
- spatial canvas for later sensemaking
- data health and regression console
- daily briefing/archive narrative
- motion and icon system

For the first MVP, blend Mission Control, Trend Radar, Experiment Board, Data
Health Console, and Motion/Icon System. Keep Knowledge Graph and Spatial Canvas
as later layers unless the homepage workflow proves stable.

## Required Design Doc Sections

Every `docs/designs/<slug>-DESIGN.md` should include:

- Product context: why this matters to this xAI loop
- User workflow: the real sequence the user will follow
- Information architecture: screens, panels, states, and data hierarchy
- Visual craft: layout, color, type, icon, and motion rules
- Animation plan: which transitions are used and why
- Icon plan: which functional icons or BnbIcons prompts are used and why
- Safety and failure states
- Benchmark and verification plan
- Non-goals

## Commit Standard

Every product/design change should end with:

```bash
python3 scripts/check.py
```

For UI work, also capture a screenshot or otherwise verify the rendered surface.
