# Model Routing — xAI LLM Tier Cheat Sheet

All LLM calls in the xAI vault go through `scripts/llm_router.py`. The router
has two backends, picked by `XAI_LLM_BACKEND` (default **`claude`**):

- **`claude`** — the owner's **Claude Max subscription** via the headless
  `claude` CLI (`claude -p`). No per-token API billing — the plan is the cost.
  Each call is isolated (`--system-prompt` replaces the agentic prompt and drops
  project CLAUDE.md, empty `--settings` disables hooks, `--strict-mcp-config`
  disables MCP, scratch cwd outside the repo). **Prerequisite:** run
  `claude setup-token` once and put the token in `CLAUDE_CODE_OAUTH_TOKEN`
  (in `~/.hermes/.env`). Without it every call returns HTTP 401.
- **`openrouter`** — the legacy paid HTTP API, kept as an env kill-switch.

The router tracks per-tier call counts in `knowledge/_llm_usage.json` and
enforces per-day caps.

## Tier definitions

| Tier       | Claude model (subscription) | OpenRouter fallback models                                                                | Daily cap | Use for                                                                                 |
| ---------- | --------------------------- | ----------------------------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------- |
| `fast`     | `haiku`                     | `minimax/minimax-m3, deepseek/deepseek-v4-flash`                                          | 300       | Bulk triage, scoring, classification, free-text grading, quiz stage-1 concept extraction |
| `balanced` | `sonnet`                    | `deepseek/deepseek-chat-v3.1`                                                             | 200       | Knowledge/impl/must_try extractions, merge prompts, scaffold review                     |
| `reasoning`| `opus`                      | `~anthropic/claude-opus-latest, anthropic/claude-sonnet-4.6, deepseek/deepseek-chat-v3.1`| 60        | PRDs, designs, plans, must-try priority, quiz stage-3 synthesis, **source assessment**  |
| `vision`   | `sonnet`                    | `minimax/minimax-m3`                                                                       | 60        | Image captioning in `extract_media.py`                                                  |

Defaults are overridable via env vars in `~/.hermes/.env`:

- Claude backend: `XAI_LLM_BACKEND`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_BIN`,
  `XAI_CLAUDE_FAST`, `XAI_CLAUDE_BALANCED`, `XAI_CLAUDE_REASONING`, `XAI_CLAUDE_VISION`
- OpenRouter backend: `XAI_TIER_*`, `OPENROUTER_API_KEY`
- Caps (both backends): `XAI_CAP_FAST`, `XAI_CAP_BALANCED`, `XAI_CAP_REASONING`, `XAI_CAP_VISION`

> Subscription note: bulk `fast` calls (~114/day) draw on the Max 5-hour usage
> window and can throttle interactive Claude use. Dial back via `XAI_CLAUDE_FAST`
> (cheaper model) or the caps if you hit limits.

## Why these models

- **M3 (MiniMax)** — free under 512K context tier; native multimodal; 0
  reasoning cost. Used for bulk triage and captioning.
- **DeepSeek V3.1** — $0.14/$0.28 per M tokens; strong instruction following
  with the no-hallucination prefix. Workhorse for extractions.
- **DeepSeek V4 Flash / Pro** — newer V4 family; Flash is the cheap fallback
  in the `fast` tier; Pro is paid ($0.435/$0.87) for code-heavy tasks.
- **Claude Opus 4.8** — best SWE-bench Pro + Terminal-Bench scores as of
  June 2026; the `~anthropic/claude-opus-latest` alias auto-upgrades as
  Anthropic ships new versions. Default for `reasoning` tier.
- **Claude Sonnet 4.6** — $3/$15 per M (3x cheaper than Opus). Used as
  fallback when Opus is rate-limited or the `reasoning` cap is hit.
- **Gemini 3.1 Pro** — not currently in any default tier. Listed in
  `DEFAULT_PRICING` for ad-hoc use.

## Cost-control mechanics

1. **Per-tier daily cap** — set in `TIER_CAPS` (defaults shown above). The
   router refuses to make a call when the cap is hit. Use
   `call_llm(..., fallback_tier="balanced")` to retry on a cheaper tier
   automatically. Today's count is in `knowledge/_llm_usage.json` under
   `by_day.<date>.<tier>`.

2. **Per-model cost ledger** — every successful call appends to
   `_llm_usage.json:models.<model_id>` with `calls`, `prompt_tokens`,
   `completion_tokens`, `cost_usd`. Cost is estimated from
   `DEFAULT_PRICING` (`prompt_per_m`, `completion_per_m` per M tokens).

3. **OpenRouter-native fallback** — the `models: [...]` list in the
   payload is sent verbatim; OpenRouter walks the list and returns the
   first model that succeeds. Within a tier, this covers provider outages
   (e.g. Anthropic 5xx → Sonnet 4.6 → DeepSeek).

4. **Inter-tier fallback** — the router's `fallback_tier=` argument is
   for *cross-tier* fallback (e.g. when `reasoning` cap is hit, retry on
   `balanced`). This is a separate path from the within-tier OpenRouter
   chain.

## Call-site inventory (15 sites)

| Script                              | Tier         | Notes                                             |
| ----------------------------------- | ------------ | ------------------------------------------------- |
| `classify_bookmarks.py`             | `fast`       | Batch classify ~25 tweets/call                    |
| `score_bookmarks.py`                | `fast`       | Batched relevance + mac_fit scoring               |
| `extract_knowledge.py`              | `balanced`   | Via `call_deepseek` shim                          |
| `extract_implementation.py`         | `balanced`   | Via `call_deepseek` shim                          |
| `extract_must_try.py`               | `balanced`   | Via `call_deepseek` shim                          |
| `extract_quiz.py` (Stage 1)         | `fast`       | Concept extraction (cheap)                        |
| `extract_quiz.py` (Stage 3)         | `reasoning`  | Quiz synthesis from article + external material   |
| `extract_media.py`                  | `vision`     | M3 multimodal captioning                          |
| `draft_prd.py`                      | `reasoning`  | Via `call_deepseek` shim — upgrade to reasoning   |
| `draft_design.py`                   | `reasoning`  | Via `call_deepseek` shim — upgrade to reasoning   |
| `draft_planning.py`                 | `balanced`   | Via `call_deepseek` shim                          |
| `scaffold_review.py`                | `balanced`   | Via `call_deepseek` shim                          |
| `catchup.py::run_llm` (xAI path)    | `balanced`   | Catchup digest intro                              |
| `catchup.py::run_llm` (DeepSeek)    | `balanced`   | Catchup digest intro (DeepSeek path)              |
| `ui/app.py` quiz grader             | `fast`       | Free-text grading only on user-submitted answers  |
| `weekly_digest.py`                  | `balanced`   | 1 call/week max — synthesizes check-in history (fallback `fast`) |
| `rerank_backlog.py`                 | `fast`       | 1 call per check-in/cron — backlog vs owner's week (zero-LLM local fallback) |
| `assess_source.py`                  | `reasoning`  | Adoption verdict. **Bespoke `claude -p`** (needs `--add-dir`/`--allowedTools`/WebFetch, which `call_llm` can't expose) — routes the model via `CLAUDE_TIER_MODELS["reasoning"]` and counts itself with `check_budget`/`_increment_tier_call_count` |

The shim `call_deepseek` in `_extract_common.py` defaults to `balanced` for
back-compat. To upgrade a specific call to `reasoning`, switch it to
`call_llm("reasoning", ...)` directly.

## CLI debugging

```bash
# Check today's call counts
python3 scripts/llm_router.py --status

# Ping each tier (uses real API credits)
python3 scripts/llm_router.py --tier fast --ping
python3 scripts/llm_router.py --tier balanced --ping
python3 scripts/llm_router.py --tier reasoning --ping
python3 scripts/llm_router.py --tier vision --ping
```

## Daily cost estimate (target: <$1)

| Tier       | Calls/day | Model used                       | Avg cost/call | Subtotal |
| ---------- | --------- | -------------------------------- | ------------- | -------- |
| `fast`     | 5         | M3 (free) / V4 Flash             | $0.00–$0.01   | $0.01    |
| `balanced` | 16        | DeepSeek V3.1                    | $0.01         | $0.19    |
| `reasoning`| 13        | Sonnet 4.6 (PRD) / Opus (quiz)   | $0.04–$0.10   | $1.04    |
| `vision`   | 0         | M3                               | $0.00         | $0.00    |
| **total**  |           |                                  |               | **$1.24**|

The `reasoning` cap (60/day) is the main guardrail. If exceeded, the router
falls back to `balanced` for any subsequent calls in that day.

## Future work

- Per-task override env vars (`XAI_TASK_QUIZ_SYNTH=` opus 4.8 only) for users
  who want finer control.
- Streaming support (only needed if/when we wire the cockpit live-preview to
  a model).
- Migrate `catchup.py` off the dual DeepSeek/MiniMax path. Tracked in
  PROGRESS.md. (`x_for_you_digest.py` archived 2026-07-09 — no longer a
  migration target.)
- Remove `call_deepseek` shim once all 6 call sites are migrated. Currently
  kept for back-compat.
