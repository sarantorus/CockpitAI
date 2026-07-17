---
domain: xAI — Knowledge Base & Self-Improving Agent
created: 2026-06-04
updated: 2026-06-04
schema_version: 1
---

# Wiki Schema

## Domain
The xAI knowledge base and Obsidian vault. Sources include X bookmarks, X For You, Reddit, Substack, GitHub, HuggingFace, HN, and arXiv. Four buckets — **Knowledge** (concepts/papers/tools/retained failures), **Implementation** (code/frameworks), **Must Try** (experiments worth attempting), **Tasks** (actionable two-axis assessments produced by the assessment layer). Maintained by an agent that classifies, scores, extracts, files, benchmarks, and improves future selection.

## Conventions
- File names: lowercase, hyphens, no spaces (e.g., `transformer-architecture.md`, `claude-code-hooks.md`)
- Every wiki page starts with YAML frontmatter (see below)
- Use `[[wikilinks]]` to link between pages (minimum 2 outbound links per page)
- When updating a page, always bump the `updated` date
- Every new page must be added to `index.md` under the correct section
- Every action must be appended to `log.md`
- Product/UI/design work must follow `CRAFT.md`
- Durable graph links should appear in the note body as `[[wikilinks]]`, not only in frontmatter
- `xai/` is the Obsidian vault boundary and future git repository boundary
- **Provenance:** append `^[raw/articles/source.md]` at end of paragraphs on synthesis pages
- **Confidence:** all auto-extracted pages start as `confidence: medium` until manually promoted
- **Source provenance:** every page lists the source tweet URL in `sources: [tweet:<id>]`

## Frontmatter
```yaml
---
title: Page Title
created: YYYY-MM-DD
updated: YYYY-MM-DD
type: entity | concept | comparison | query | summary | implementation
tags: [from taxonomy below]
sources: [tweet:1234567890]
confidence: high | medium | low
contested: true                  # only when contradictions exist
contradictions: [other-slug]     # only when contested
score: 0-100                     # editorial value from scoring model
bucket: knowledge | implementation | must_try | tasks
media: [{type: image|video, source: pbs.twimg|<other>, source_tweet_id: <id>, caption: <2-3 sentences>, confidence: high|medium|low}]  # optional, only when M3 multimodal pass has captioned attached media
---
```

## Tag Taxonomy
- **Buckets:** `knowledge`, `implementation`, `must_try`, `tasks` (assessment-layer task pages), `subreddits` (Reddit r/<sub> posts), `x_for_you` (daily AI stream)
- **Sources:** `tweet`, `article`, `paper`, `repo`, `thread`
- **Topics:** `ai`, `llm`, `agents`, `rag`, `eval`, `prompting`, `tooling`, `dev`, `design`, `business`, `claude`, `openai`, `harness`, `memory`, `voice`, `local`, `dictation`, `ui`, `html`, `css`, `python`, `typescript`, `go`, `rust`, `javascript`, `swift`, `shell`, `coding-agent`, `other`
- **Priority:** `priority-p0`, `priority-p1`, `priority-p2`
- **Topic clusters** (used by `classify_tweet` in catchup.py for X For You filtering):
  - `agents` — agentic systems, MCP, harnesses, tool use, skills
  - `models` — GPT, Claude, Gemini, Llama, Mistral, DeepSeek, Qwen, etc.
  - `labs` — Anthropic, OpenAI, Google DeepMind, Meta AI, NVIDIA, etc.
  - `local` — Ollama, llama.cpp, MLX, GGUF, Unsloth, on-device inference
  - `rag` — retrieval, vector DBs, embeddings, semantic search
  - `eval` — benchmarks, arena, LMSYS, MMLU, SWE-bench
  - `training` — fine-tuning, RLHF, DPO, distillation, transformers, scaling laws
  - `infra` — inference, context windows, KV cache, quantization, MoE
  - `multimodal` — vision, image gen, diffusion, Sora, Veo
  - `voice` — ASR, TTS, Whisper, Parakeet, voice agents
  - `code` — Claude Code, Cursor, Copilot, SWE, dev tools
  - `safety` — alignment, interpretability, jailbreaks, red-teaming
- **Assessment:** `assessment` (two-axis verdict pages in tasks/)
- **System pages:** `leaderboard` (`knowledge/leaderboard.md`), `trends` (`knowledge/trends.md`), `skips` (`knowledge/skips.md`) — pipeline-generated rollups
- **Status:** `draft`, `review`, `approved`, `archived`, `superseded`, `auto-draft`, `auto-filled`, `gap-closed`, `needs-review`, `failed`, `not-mac-fit`, `launched` (must_try idea launched to a real `~/projects/` repo), `handover`, `runbook`, `meta` (for system-internal docs like `_PROJECT_STATUS.md` — not user-facing content)

Rule: every tag must appear in this taxonomy. If you need a new tag, add it here first, then use it.

## Page Thresholds
- **Create a page** when a bookmark is classified into a bucket (one page per bookmark minimum)
- **Create a concept page** when a topic (e.g. "MCP servers") appears in 3+ bookmark pages
- **DON'T create** a page for spam, ads, or out-of-domain content (file to `_archive/` directly)
- **Split a page** when it exceeds 150 lines
- **Archive a page** when (a) marked superseded by newer info OR (b) no inbound links AND `updated` > 180 days ago

## Bucket-Specific Structure

### `knowledge/<slug>.md`
```markdown
---
title: ...
type: concept
bucket: knowledge
score: ...
sources: [tweet:123]
---

# {{title}}

> Source: [@{{handle}}]({{tweet_url}}) · bookmarked {{date}}

## Summary
[3-5 sentence distillation]

## Key Ideas
- ...

## Related
- [[other-page]]
- [[another-page]]
```

### `implementation/<slug>.md`
```markdown
---
title: ...
type: implementation
bucket: implementation
score: ...
sources: [tweet:123, repo:github.com/...]
---

# {{title}}

> Source: [@{{handle}}]({{tweet_url}}) · {{gh_stars}}★ on GitHub

## What It Is
[1 paragraph]

## Code Example
\`\`\`python
...
\`\`\`

## Install / Setup
\`\`\`bash
...
\`\`\`

## Integration Plan
- [ ] Step 1
- [ ] Step 2

## Related
- [[other-impl]]
```

### `docs/designs/<slug>-DESIGN.md`
```markdown
---
title: ...
type: design
status: draft
bucket: implementation
tags: [design, tooling]
sources: [tweet:123]
---

# {{title}}

## Product Context
[Why this matters to the xAI research loop]

## User Workflow
[The real sequence the user follows]

## Visual Craft
[Layout, color, typography, density, and state rules from CRAFT.md]

## Animation Plan
[Transitions.dev patterns or explicit non-animation decision]

## Icon Plan
[Functional icons and any BnbIcons prompts]

## Safety and Failure States
[What can go wrong and how the UI or workflow shows it]

## Benchmark Plan
[How success is measured]
```

### `must_try/<slug>.md`
```markdown
---
title: ...
type: experiment
bucket: must_try
score: ... / 100
priority: P0 | P1 | P2
sources: [tweet:123]
---

# {{title}}

> Source: [@{{handle}}]({{tweet_url}})

## Why
[Reasoning for trying this — what problem does it solve?]

## How (on M3 MacBook Pro 32GB)
[Step-by-step test plan]

## Success Criteria
- [ ] ...

## Status
- [ ] Backlog
- [ ] In progress
- [ ] Done
- [ ] Skipped (reason: ...)
```

### `tasks/<slug>.md`
Assessment-layer task pages. Written by `scripts/assess_source.py` when any
project fit_score ≥ threshold (default 60). Not user-curated; owned by the
assessment pipeline.

```markdown
---
title: "<source title>"
type: skill|tool|local-model|workflow|library|technique|research|product
subtype: <free text>
bucket: tasks
target_projects: [myproject, another-project]
top_intervention: add-validation
owner_relevance: 75
source_url: https://…
kind: assessment
created: YYYY-MM-DD
updated: YYYY-MM-DD
tags: [tasks, assessment, <type>]
sources: []
---

# <title>

> **Recommended:** <one owner-facing action line>

**Source type:** <type> — <subtype>

**Summary:** <1-2 sentences>

## Fits by Project

| Project | Score | Intervention | Effort | Why |
|---|---|---|---|---|
| [[xai]] | 80 | `add-validation` | S | … |

## Related
- [[trends]]
- [[knowledge/<slug>]]
```

Sidecars:
- `tasks/_tasks.json` — machine-readable index (slug → type/project/intervention/status). Underscore-prefixed, excluded from lint/index.

## Update Policy
- Newer sources supersede older ones; check dates
- If contradictory, note both positions + dates, mark `contested: true`, flag in `log.md`
- Lint surfaces `contested: true` and `confidence: low` for review
- Failed or high-RAM local model ideas should be kept as knowledge, not deleted
- Daily archive updates should enrich existing topic pages when possible instead of creating duplicate one-off notes

## Auto-Generated Page Variants

Three pipeline-generated page types live in `xai/knowledge/` alongside human-curated pages. They share the standard frontmatter + body but differ in `tags`, `confidence`, and provenance.

### `*-draft.md` (auto-wiki-draft, threshold: 5+ tweets in 7 days)
```yaml
tags: [<slug>, auto-draft, needs-review]
confidence: low
sources: [tweet:count=<N>]
```
- **Body shape**: Summary / Key Ideas / Notable Links / Open Questions
- **Trigger**: `maybe_auto_draft_wiki()` fires when a topic hits 5+ tweets in 7d AND no real `<slug>.md` exists
- **Mark**: slug added to `_drafts_pending.json` so it doesn't re-draft
- **Action**: human review → either delete, edit, or run `--publish-draft <slug>`

### `<slug>.md` (gap-filled, threshold: min_tweets=2 in 30 days)
```yaml
tags: [<slug>, auto-filled, gap-closed, needs-review]
confidence: medium
sources: [tweet:gap-fill-<date>, github:<repo>, hn:<id>, arxiv:<id>]
```
- **Body shape**: Summary / Key Concepts / Notable Implementations / Recent Discussion / **Implementation Notes**
- **Trigger**: `--fill-gaps [N]` flag; `find_gaps()` detects topics with traffic but no wiki page (drafts don't count)
- **Sources**: 5 external fetchers — GitHub, HuggingFace, Reddit, HN Algolia, arXiv (last 2 are best-effort, may 403/429)
- **Implementation Notes section**: heuristic-generated "Can we implement this for our system?" — skill candidate path, token budget, YAML metadata. No LLM call, ~150 tokens. Always appended.
- **Action**: human review → edit / link from `must_try/<slug>.md` / archive

### `x_for_you/<date>.md` (transient, optional)
Daily digest of X For You stream for that date. Same taxonomy as `*-draft.md` but rotated out after 30 days to keep `xai/knowledge/` lean. Not yet implemented — current behavior is the in-digest HTML view + `topics_index.json` sidecar.

### `index.md` lifecycle
- Real `<slug>.md` and `<slug>-draft.md` listed under `## Knowledge` with their badges (`🆕 auto-draft`, `🔍 gap-filled`)
- `_drafts_pending.json` and `_gaps.json` are *not* wiki pages — they're pipeline state, listed only in the footer badge

## Self-Improving Agent Loop
The agent may generate PRD, design, planning, and scaffold artifacts from candidate must-try items. Shell execution is disabled until `SAFETY.md` allowlists and `EVALS.md` benchmarks exist.

1. Read `xai/CLAUDE.md` and role files
2. Read `DESIGN.md`, `SAFETY.md`, and `EVALS.md`
3. Read `must_try/` sorted by score, source confidence, risk, and fit
4. Select zero or more candidates; one item per day is not a rule
5. Down-rank high-RAM local models unless they fit the M3 MacBook Pro 32 GB
6. Keep unsuitable local models as knowledge notes
7. Draft PRD in `docs/prds/<slug>-PRD.md`
8. Draft Design in `docs/designs/<slug>-DESIGN.md`
9. Draft Planning in `docs/planning/<slug>-IMPL.md`
10. Scaffold only unless execution is allowlisted
11. Benchmark or record skip reason
12. Write back to wiki and leaderboard

Historical approval-gated flow (not the active default):
1. Read `xai/CLAUDE.md` and role files
2. Read `must_try/` sorted by `score` desc, find approved items
3. Pick highest-priority approved
4. Draft PRD in `docs/prds/<slug>-PRD.md`
5. On `/approve`: draft Design in `docs/designs/<slug>-DESIGN.md`
6. On `/approve`: draft Planning in `docs/planning/<slug>-IMPL.md`
7. On `/approve`: ask "Execute now or schedule?"
8. Execute → log to `CHANGELOG.md` and `log.md`
