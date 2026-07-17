# AI Agent Division of Labor — xAI

**Mirror of `~/RGRDUnblock/AGENTS.md`. Read this before editing anything in xai/.**

> **Routing note (2026-06-09):** all LLM traffic goes through
> `scripts/llm_router.py` tiers (`fast`/`balanced`/`reasoning`/`vision`).
> Default backend is the owner's Claude Max subscription (fast→Haiku,
> balanced→Sonnet, reasoning→Opus); OpenRouter (DeepSeek/MiniMax chains) is
> the env kill-switch. The role split below describes WHICH TIER owns which
> work — see `tools/model_routing.md` for the live model map.

## 1. `balanced` / `reasoning` tier (was: DeepSeek direct)
* **Scope:** Knowledge extraction, implementation detail drafting, must-try priority reasoning, PRD/design/planning doc generation, adoption packages, weekly check-in digest, blog/digest intro synthesis. Primary worker.
* **Owns:** `scripts/extract_knowledge.py`, `scripts/extract_implementation.py`, `scripts/extract_must_try.py`, `scripts/draft_prd.py` (reasoning), `scripts/draft_design.py` (reasoning), `scripts/draft_planning.py`, `scripts/prepare_task.py` (reasoning), `scripts/assess_source.py` (agentic Opus — reasoning tier, budget-gated + cap-counted; anchored `score_basis` rubric; runs `prepare_task` upstream), `scripts/weekly_digest.py`, `catchup.py::run_llm`.
* **Status:** Active.

## 2. `fast` tier (was: MiniMax M3 direct)
* **Scope:** Bulk classification triage, slug generation, wikilink suggestion, quick scoring, quiz grading, backlog re-rank, tweet-relevance scoring for the "Editor's Pick" formula.
* **Owns:** `scripts/classify_bookmarks.py`, `scripts/score_bookmarks.py` (tweet_relevance + mac_fit components), `scripts/rerank_backlog.py`, `ui/app.py` quiz grader.
* **Status:** Active.

## 3. Local heuristics
* **Scope:** URL-domain pre-classification, slug generation, dedup, spam filtering, t.co short-URL resolution, linkify text rendering, check-in question generation (`scripts/checkin.py`), master-prompt assembly (`scripts/master_prompt.py`), project profile generation (`scripts/project_intel.py`), all front-end HTML/CSS/JS for the catchup digest and cockpit.
* **Owns:** all `_heuristic_*()` functions in scripts; `catchup.py::_label_for_url`, `catchup.py::linkify_text`, `catchup.py::resolve_short_urls`, the entire `render_html()` function and its inline `<style>` / `<script>` blocks (v6+ features: dark mode, search, badges, tooltips, hover-expand, save-to-read-later, JSON export, print stylesheet).
* **Status:** Always runs first. Zero tokens.

## Conflict resolution
- If two agents want to edit the same page, the page's owner (above) wins. Non-owners must submit a `docs/planning/<FEATURE>_IMPLEMENTATION_PLAN.md` and let the owner implement.
- For `catchup.py` HTML/UX changes: the **local heuristics** agent owns all CSS/JS in `render_html()`. LLM-driven text content (intro, summaries) belongs to DeepSeek/xAI paths.
- If you don't see your role here, you don't have write access. Ask the human.

## 4. Code review / closeout (`autoreview` skill, external)
* **Scope:** Post-commit structured code review of multi-file commits in `xai/`. Uses the upstream [openclaw/agent-skills `autoreview` skill](https://github.com/openclaw/agent-skills/tree/main/skills/autoreview), installed at `~/.cursor/skills-cursor/agent-skills/`.
* **Owns:** Closeout reports for the last commit when it is "non-trivial" (≥3 files, or touched the safety boundary, or introduced a new pattern). Records the verdict in `HANDOVER_*.md` and appends to the relevant wiki page.
* **Invocation:** `~/agent-skills/skills/autoreview/scripts/autoreview --mode commit --commit HEAD --engine claude`
* **Notes:** Routes through the user's shell function (claude → DeepSeek) for cost. Not for every commit; for the multi-file ones. See `tools/closeout.md` for the xAI-specific review context.
* **Status:** Active as of 2026-06-05.

## Read first (every session)
1. `xai/CLAUDE.md`
2. `xai/SCHEMA.md`
3. `xai/index.md`
4. `xai/log.md` (last 20 entries)
5. `xai/CHANGELOG.md` (last 50 lines)
6. `catchup.py` module docstring (for digest-pipeline context)
7. `tools/closeout.md` (if landing a non-trivial commit)

