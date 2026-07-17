"""
llm_router.py — Centralized LLM call router for the xAI vault
=============================================================

Every LLM call in the project goes through `call_llm(tier, system, user, ...)`.

Two backends, selected by XAI_LLM_BACKEND (default "claude"):

  • "claude"     — the owner's Claude Max subscription via the headless `claude`
                   CLI (`claude -p`). No per-token API billing; the plan is the
                   cost. Per-tier model map (Haiku/Sonnet/Opus) is in
                   CLAUDE_TIER_MODELS. Prerequisite: `claude setup-token` once,
                   token in CLAUDE_CODE_OAUTH_TOKEN (set in ~/.hermes/.env).
  • "openrouter" — the legacy paid HTTP API (DeepSeek / MiniMax / Anthropic),
                   kept as an env-flippable kill-switch.

The router:
  1. Reads the per-tier model/override env vars.
  2. Routes to the active backend (claude CLI subprocess, or OpenRouter HTTP).
  3. Tracks per-tier call counts in `knowledge/_llm_usage.json` and enforces
     per-day caps (XAI_CAP_FAST, XAI_CAP_BALANCED, etc.).
  4. Logs every call (model, tier, prompt/completion tokens, cost) so usage is
     auditable from a single file.

The router is intentionally simple: one HTTP POST per call, no streaming, no
async, no connection pooling. The xAI pipeline is a cron job, not a chat
server. If we need streaming later, the router can be extended.

Configuration (all env-overridable, set in ~/.hermes/.env):

  OPENROUTER_API_KEY    required for any LLM call
  XAI_TIER_FAST         default: "minimax/minimax-m3, deepseek/deepseek-v4-flash"
  XAI_TIER_BALANCED     default: "deepseek/deepseek-chat-v3.1"
  XAI_TIER_REASONING    default: "~anthropic/claude-opus-latest, anthropic/claude-sonnet-4.6, deepseek/deepseek-chat-v3.1"
  XAI_TIER_VISION       default: "minimax/minimax-m3"
  XAI_CAP_FAST          default: unlimited (high-volume triage, mostly free)
  XAI_CAP_BALANCED      default: 50
  XAI_CAP_REASONING     default: 60  (Opus; on the Max subscription this is a quota guard, not a $ guard)
  XAI_CAP_VISION        default: unlimited

Tiers are also the unit of cost-control. When a tier's daily cap is hit, the
caller can ask the router to fall back to the next-cheapest tier via
`call_llm(tier, ..., fallback_tier="balanced")`. The router automatically
tries the fallback if the primary returns a hard error (HTTP 4xx) or a soft
error (rate-limit / timeout). OpenRouter's own auto-fallback handles provider-
level outages within a tier.

Usage from another script:

    from llm_router import call_llm
    content = call_llm("balanced", system_prompt, user_prompt, max_tokens=2500)
    if content is None:
        print("[extract] LLM call failed; bailing out")
        return

The function returns the raw content string. Callers that need JSON should
pass it through `_extract_common.parse_json_response` (which already strips
<think> blocks and code fences).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any

# Env loading — same pattern as the rest of xai/. Tolerates missing .env.
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ─────────────────────────────────────────────────────────────────────
# Tier -> model list, env-overridable
# ─────────────────────────────────────────────────────────────────────

TIERS: dict[str, str] = {
    # Default model lists (June 2026). Each tier is a comma-separated fallback
    # chain. OpenRouter tries them in order; first 200 OK wins.
    #
    # "fast"        — bulk triage, scoring, classification. Should be free or
    #                 near-free. M3 is free under 512K tier; V4 Flash is $0.14/M.
    "fast":        os.environ.get(
        "XAI_TIER_FAST",
        "minimax/minimax-m3, deepseek/deepseek-v4-flash",
    ),
    # "balanced"    — extractions, merges, scaffold review. Hallucination
    #                 discipline matters here; DeepSeek V3.1 is the cost-effective
    #                 sweet spot.
    "balanced":    os.environ.get(
        "XAI_TIER_BALANCED",
        "deepseek/deepseek-chat-v3.1",
    ),
    # "reasoning"   — PRDs, designs, must-try priority, quiz synthesis. The
    #                 ~-prefixed alias auto-upgrades as Anthropic ships new
    #                 versions. Sonnet 4.6 is the cost-effective fallback.
    "reasoning":   os.environ.get(
        "XAI_TIER_REASONING",
        "~anthropic/claude-opus-latest, anthropic/claude-sonnet-4.6, deepseek/deepseek-chat-v3.1",
    ),
    # "vision"      — image captioning. M3 is the only currently-wired
    #                 multimodal in the pipeline.
    "vision":      os.environ.get(
        "XAI_TIER_VISION",
        "minimax/minimax-m3",
    ),
}

# Daily per-tier caps. None = unlimited. Default: reasoning is capped tight
# because Opus is $5/$25 per M and we don't want one bad cron run to cost $50.
# Daily per-tier caps guard against a runaway cron burning subscription quota.
# (Before the Claude backend these were dollar guards for the paid API; on the
# Max subscription they're quota guards, so the ceilings are higher.)
TIER_CAPS: dict[str, int | None] = {
    "fast":        int(os.environ["XAI_CAP_FAST"])        if "XAI_CAP_FAST"        in os.environ else 300,
    "balanced":    int(os.environ["XAI_CAP_BALANCED"])    if "XAI_CAP_BALANCED"    in os.environ else 200,
    "reasoning":   int(os.environ["XAI_CAP_REASONING"])   if "XAI_CAP_REASONING"   in os.environ else 60,
    "vision":      int(os.environ["XAI_CAP_VISION"])      if "XAI_CAP_VISION"      in os.environ else 60,
}

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# ─────────────────────────────────────────────────────────────────────
# Backend selection: "claude" (Claude Max subscription via the claude CLI,
# headless `claude -p`) or "openrouter" (the legacy paid HTTP API, kept as an
# env-flippable kill-switch so an auth hiccup can't brick the daily cron).
#
# The Claude backend uses the logged-in Max subscription — NO per-token API
# billing. Prerequisite: run `claude setup-token` once (interactive, browser
# OAuth) so headless calls authenticate. Without it every call returns HTTP 401.
# ─────────────────────────────────────────────────────────────────────
LLM_BACKEND = os.environ.get("XAI_LLM_BACKEND", "claude").lower()
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")

# Per-tier Claude model. Triage stays cheap (Haiku); extraction gets Sonnet;
# only the low-volume reasoning tier spends Opus. All env-overridable.
CLAUDE_TIER_MODELS: dict[str, str] = {
    "fast":      os.environ.get("XAI_CLAUDE_FAST", "haiku"),
    "balanced":  os.environ.get("XAI_CLAUDE_BALANCED", "sonnet"),
    "reasoning": os.environ.get("XAI_CLAUDE_REASONING", "opus"),
    "vision":    os.environ.get("XAI_CLAUDE_VISION", "sonnet"),
}

# Per-M-token pricing (USD). Used to estimate cost in the usage log when the
# response doesn't include a `usage.cost` field (OpenRouter usually does).
# Last refreshed June 2026 from the digitalapplied / maccome / awesomeagents
# benchmarks cited in tools/model_routing.md.
DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    # provider/model           prompt_per_m  completion_per_m
    "minimax/minimax-m3":                  (0.00, 0.00),
    "deepseek/deepseek-v4-flash":          (0.14, 0.28),
    "deepseek/deepseek-v4-pro":            (0.435, 0.87),
    "deepseek/deepseek-chat-v3.1":         (0.14, 0.28),
    "anthropic/claude-sonnet-4.6":         (3.00, 15.00),
    "anthropic/claude-opus-4.7":           (5.00, 25.00),
    "anthropic/claude-opus-4.8":           (5.00, 25.00),
    "~anthropic/claude-opus-latest":       (5.00, 25.00),  # alias; resolved at request time
    "~anthropic/claude-sonnet-latest":     (3.00, 15.00),
    "minimax/minimax-m2.5":                (0.30, 1.20),
    "google/gemini-3.1-pro":               (2.00, 12.00),
}

# Usage tracking — same dir as _trends.json / _skips.json. Excluded from the
# wiki index (underscore prefix).
XAI = Path(__file__).resolve().parent.parent
USAGE_PATH = XAI / "knowledge" / "_llm_usage.json"


# ─────────────────────────────────────────────────────────────────────
# Usage tracking
# ─────────────────────────────────────────────────────────────────────

def _load_usage() -> dict:
    if not USAGE_PATH.exists():
        return {"updated": "", "by_day": {}}
    try:
        return json.loads(USAGE_PATH.read_text())
    except Exception:
        return {"updated": "", "by_day": {}}


def _save_usage(usage: dict) -> None:
    USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    USAGE_PATH.write_text(json.dumps(usage, indent=2) + "\n")


def _today_key() -> str:
    return date.today().isoformat()


def get_tier_call_count(tier: str) -> int:
    """How many calls have been made against `tier` today. 0 if no log yet."""
    usage = _load_usage()
    return usage.get("by_day", {}).get(_today_key(), {}).get(tier, 0)


def _increment_tier_call_count(tier: str, model: str, prompt_tokens: int,
                                completion_tokens: int, cost_usd: float) -> None:
    usage = _load_usage()
    day = _today_key()
    by_day = usage.setdefault("by_day", {})
    day_bucket = by_day.setdefault(day, {})
    day_bucket[tier] = day_bucket.get(tier, 0) + 1

    # Per-model cost accumulator (for auditing)
    models = usage.setdefault("models", {})
    model_key = model or "unknown"
    m = models.setdefault(model_key, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
    m["calls"] += 1
    m["prompt_tokens"] += prompt_tokens
    m["completion_tokens"] += completion_tokens
    m["cost_usd"] = round(m["cost_usd"] + cost_usd, 4)

    usage["updated"] = datetime.now().isoformat()
    _save_usage(usage)


# ─────────────────────────────────────────────────────────────────────
# Budget check
# ─────────────────────────────────────────────────────────────────────

def check_budget(tier: str) -> bool:
    """Return True if `tier` is still under its daily cap. Always True for None caps."""
    cap = TIER_CAPS.get(tier)
    if cap is None:
        return True
    return get_tier_call_count(tier) < cap


# ─────────────────────────────────────────────────────────────────────
# Claude Max subscription backend (headless `claude -p`)
# ─────────────────────────────────────────────────────────────────────

import subprocess
import tempfile
import base64

# Stable scratch cwd OUTSIDE the project tree so the headless CLI never picks
# up xai/CLAUDE.md, skills, or project settings as context.
_CLAUDE_CWD = Path(tempfile.gettempdir()) / "xai_llm_sandbox"

# Vars stripped from the subprocess env to prevent session-local Claude Code
# auth from hijacking the child's auth. Kept here as a module-level constant
# so assess_source.py (and any future callers) can share the same list.
_CLAUDE_STRIP_VARS = (
    "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_EXECPATH", "CLAUDE_AGENT_SDK_VERSION",
    "CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH", "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH",
    "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY",
)


def claude_child_env() -> dict:
    """Return a clean subprocess env for any headless `claude` invocation.

    Strips the CLAUDE_CODE_* / ANTHROPIC_* vars that are injected by a running
    Claude Code session.  Without this, a child `claude -p` call inherits those
    vars and silently authenticates against the wrong endpoint, returning 401.

    Usage::

        from llm_router import claude_child_env
        env = claude_child_env()
        subprocess.run(["claude", "-p", ...], env=env, ...)
    """
    child_env = dict(os.environ)
    for var in _CLAUDE_STRIP_VARS:
        child_env.pop(var, None)
    return child_env


def _images_to_prompt(user_prompt: str, images: list[dict] | None) -> tuple[str, list[str]]:
    """Decode OpenAI-style base64 image blocks to temp PNGs and append @path
    references so the headless CLI reads them. Returns (prompt, tempfiles)."""
    if not images:
        return user_prompt, []
    refs, tmps = [], []
    for img in images:
        url = (img.get("image_url") or {}).get("url", "")
        if not url.startswith("data:"):
            continue
        try:
            header, b64 = url.split(",", 1)
            ext = "png"
            if "jpeg" in header or "jpg" in header:
                ext = "jpg"
            fd, path = tempfile.mkstemp(suffix=f".{ext}", prefix="xai_img_")
            with os.fdopen(fd, "wb") as f:
                f.write(base64.b64decode(b64))
            refs.append(f"@{path}")
            tmps.append(path)
        except Exception:
            continue
    if refs:
        user_prompt = user_prompt + "\n\n" + "\n".join(refs)
    return user_prompt, tmps


def _call_claude_cli(tier: str, system_prompt: str, user_prompt: str,
                     timeout: int, images: list[dict] | None) -> str | None:
    """One headless completion via the Claude CLI on the Max subscription.

    Isolation flags keep each call a clean single-shot completion: --system-prompt
    replaces Claude Code's agentic prompt (and drops project CLAUDE.md), empty
    --settings disables hooks, --strict-mcp-config + empty --mcp-config disables
    MCP, and the scratch cwd lives outside the project tree.
    """
    model = CLAUDE_TIER_MODELS.get(tier, "sonnet")
    _CLAUDE_CWD.mkdir(parents=True, exist_ok=True)
    prompt, tmps = _images_to_prompt(user_prompt, images)

    # Build a clean subprocess env via the shared helper. When invoked from
    # inside another Claude Code session (e.g. an agent), the inherited
    # CLAUDE_CODE_* / ANTHROPIC_BASE_URL vars hijack auth and force a 401.
    # claude_child_env() strips them so the child authenticates purely with
    # CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`).
    child_env = claude_child_env()

    cmd = [
        CLAUDE_BIN, "-p",
        "--model", model,
        "--output-format", "json",
        "--system-prompt", system_prompt or "You are a helpful assistant.",
        "--settings", "{}",
        "--strict-mcp-config",
        "--mcp-config", '{"mcpServers":{}}',
        "--exclude-dynamic-system-prompt-sections",
    ]
    try:
        proc = subprocess.run(
            cmd, input=prompt, capture_output=True, text=True,
            timeout=timeout, cwd=str(_CLAUDE_CWD), env=child_env,
        )
    except subprocess.TimeoutExpired:
        print(f"[router/claude] timeout on tier={tier!r} model={model}", file=sys.stderr)
        return None
    except OSError as e:
        # e.g. FileNotFoundError when the claude binary is not on PATH (the
        # 2026-06→07 outage crashed callers with an uncaught traceback here).
        # Degrade to None so call_llm() can auto-failover instead of dying.
        print(f"[router/claude] cannot exec {CLAUDE_BIN!r}: {e} "
              f"(set CLAUDE_BIN to the absolute path)", file=sys.stderr)
        return None
    finally:
        for p in tmps:
            try:
                os.unlink(p)
            except OSError:
                pass

    if proc.returncode != 0 and not proc.stdout.strip():
        print(f"[router/claude] CLI exit {proc.returncode} tier={tier!r}: {proc.stderr[:300]}", file=sys.stderr)
        return None
    try:
        data = json.loads(proc.stdout)
    except Exception as e:
        print(f"[router/claude] non-JSON output tier={tier!r}: {e}; {proc.stdout[:200]}", file=sys.stderr)
        return None

    if data.get("is_error") or data.get("subtype") != "success":
        status = data.get("api_error_status")
        result = str(data.get("result", ""))[:200]
        hint = ""
        if status == 401:
            hint = "  → run `claude setup-token` once to authenticate headless subscription calls."
        print(f"[router/claude] error tier={tier!r} status={status}: {result}{hint}", file=sys.stderr)
        return None

    content = (data.get("result") or "").strip()
    if not content:
        print(f"[router/claude] empty result on tier={tier!r}", file=sys.stderr)
        return None

    usage = data.get("usage") or {}
    prompt_tokens = int(usage.get("input_tokens", 0))
    completion_tokens = int(usage.get("output_tokens", 0))
    # Subscription calls are not metered per-token; cost is the plan, not the call.
    cost = float(data.get("total_cost_usd") or 0.0)
    _increment_tier_call_count(tier, f"claude/{model}", prompt_tokens, completion_tokens, cost)
    return content


# ─────────────────────────────────────────────────────────────────────
# Core call
# ─────────────────────────────────────────────────────────────────────

def call_llm(
    tier: str,
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 2500,
    temperature: float = 0.2,
    timeout: int = 180,
    fallback_tier: str | None = None,
    response_format: dict | None = None,
    images: list[dict] | None = None,
) -> str | None:
    """Single tier-routed LLM call via OpenRouter.

    Args:
      tier: One of "fast", "balanced", "reasoning", "vision".
      system_prompt, user_prompt: The two messages.
      max_tokens, temperature, timeout: Standard generation params.
      fallback_tier: If set, when this call fails the router will retry once
        on the next-cheapest tier. (Within a tier, OpenRouter handles the
        provider-level fallback itself.)
      response_format: Optional {"type": "json_object"} for OpenRouter to
        enforce JSON output.
      images: Optional list of OpenAI-style image content dicts for multimodal
        calls. Each dict is {"type": "image_url", "image_url": {"url": "data:..."}}.
        The router forwards them verbatim.

    Returns:
      The raw content string, or None on hard failure (after fallbacks exhausted).
    """
    if tier not in TIERS:
        print(f"[router] unknown tier: {tier!r} (valid: {list(TIERS)})", file=sys.stderr)
        return None

    # Budget guard: if cap hit, try fallback (or fail). Applies to every backend.
    if not check_budget(tier):
        msg = (f"[router] tier={tier!r} daily cap hit "
               f"({get_tier_call_count(tier)}/{TIER_CAPS[tier]}). ")
        if fallback_tier and fallback_tier in TIERS and fallback_tier != tier:
            print(msg + f"Falling back to {fallback_tier!r}.", file=sys.stderr)
            return call_llm(fallback_tier, system_prompt, user_prompt,
                            max_tokens=max_tokens, temperature=temperature,
                            timeout=timeout, fallback_tier=None,
                            response_format=response_format, images=images)
        print(msg + "No fallback configured.", file=sys.stderr)
        return None

    # Backend: Claude Max subscription (default). No OpenRouter API key needed.
    if LLM_BACKEND == "claude":
        result = _call_claude_cli(tier, system_prompt, user_prompt, timeout, images)
        if result is not None:
            return result
        # AUTO-FAILOVER: the claude backend just failed (dead CLI path, expired
        # token, network). If an OpenRouter key exists, fall through to the
        # OpenRouter path below instead of silently returning None — the
        # 2026-06-10→07-09 outage happened because there was no such net.
        if not os.environ.get("OPENROUTER_API_KEY"):
            print(f"[router] claude backend failed on tier={tier!r} and no "
                  f"OPENROUTER_API_KEY for auto-failover — giving up",
                  file=sys.stderr)
            return None
        print(f"[router] claude backend failed on tier={tier!r} — "
              f"auto-failover to OpenRouter", file=sys.stderr)

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print(f"[router] OPENROUTER_API_KEY not set — call to tier={tier!r} cannot proceed", file=sys.stderr)
        return None

    # Build OpenRouter payload
    models_str = TIERS[tier]
    model_list = [m.strip() for m in models_str.split(",") if m.strip()]
    user_content: Any = user_prompt
    if images:
        # Multimodal: prepend image parts to the user message
        user_content = [{"type": "text", "text": user_prompt}] + images
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    payload: dict[str, Any] = {
        "models": model_list,           # OpenRouter auto-fallback chain
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if response_format:
        payload["response_format"] = response_format

    try:
        req = urllib.request.Request(
            OPENROUTER_URL,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                # OpenRouter best-practice headers (helps the public leaderboard
                # attribute traffic to the right app — not required for calls)
                "HTTP-Referer": "https://github.com/you/xai-agent",
                "X-Title": "xai-agent",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")[:300]
        print(f"[router] OpenRouter HTTP {e.code} on tier={tier!r}: {body}", file=sys.stderr)
        if fallback_tier and fallback_tier in TIERS and fallback_tier != tier:
            return call_llm(fallback_tier, system_prompt, user_prompt,
                            max_tokens=max_tokens, temperature=temperature,
                            timeout=timeout, fallback_tier=None,
                            response_format=response_format, images=images)
        return None
    except Exception as e:
        print(f"[router] OpenRouter error on tier={tier!r}: {e}", file=sys.stderr)
        if fallback_tier and fallback_tier in TIERS and fallback_tier != tier:
            return call_llm(fallback_tier, system_prompt, user_prompt,
                            max_tokens=max_tokens, temperature=temperature,
                            timeout=timeout, fallback_tier=None,
                            response_format=response_format, images=images)
        return None

    # Extract the content
    try:
        choice = data["choices"][0]
        raw_content = (choice.get("message") or {}).get("content", "")
        # Some models (often M3) return None for content on edge cases
        # (refused prompts, empty generation, or reasoning-only output).
        if raw_content is None:
            finish = choice.get("finish_reason", "unknown")
            print(f"[router] content=None on tier={tier!r} (finish_reason={finish}); falling back",
                  file=sys.stderr)
            if fallback_tier and fallback_tier in TIERS and fallback_tier != tier:
                return call_llm(fallback_tier, system_prompt, user_prompt,
                                max_tokens=max_tokens, temperature=temperature,
                                timeout=timeout, fallback_tier=None,
                                response_format=response_format, images=images)
            return None
        content = raw_content.strip()
        actual_model = data.get("model", model_list[0])  # resolved alias
    except (KeyError, IndexError) as e:
        print(f"[router] malformed OpenRouter response: {e}; body={str(data)[:300]}", file=sys.stderr)
        return None

    # Track usage
    usage_block = data.get("usage") or {}
    prompt_tokens = int(usage_block.get("prompt_tokens", 0))
    completion_tokens = int(usage_block.get("completion_tokens", 0))
    cost = _estimate_cost(actual_model, prompt_tokens, completion_tokens)
    _increment_tier_call_count(tier, actual_model, prompt_tokens, completion_tokens, cost)

    return content


def _estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate USD cost from prompt/completion tokens. Uses DEFAULT_PRICING."""
    pricing = DEFAULT_PRICING.get(model)
    if pricing is None:
        # Unknown model — assume balanced pricing. Better than 0.
        pricing = DEFAULT_PRICING["deepseek/deepseek-chat-v3.1"]
    p_in, p_out = pricing
    return round((prompt_tokens / 1_000_000) * p_in + (completion_tokens / 1_000_000) * p_out, 6)


# ─────────────────────────────────────────────────────────────────────
# CLI for ad-hoc testing
# ─────────────────────────────────────────────────────────────────────

def main():
    """Tiny CLI: `python3 llm_router.py --tier fast --ping` returns the response."""
    import argparse
    ap = argparse.ArgumentParser(description="Test the LLM router.")
    ap.add_argument("--tier", default="fast", choices=list(TIERS))
    ap.add_argument("--ping", action="store_true", help="send a 1-token ping and print the response")
    ap.add_argument("--status", action="store_true", help="print today's usage + caps and exit")
    args = ap.parse_args()

    if args.status:
        print(f"Today: {_today_key()}  |  backend: {LLM_BACKEND}")
        for tier in TIERS:
            cap = TIER_CAPS.get(tier)
            cap_str = f"{get_tier_call_count(tier)}/{cap}" if cap is not None else f"{get_tier_call_count(tier)}/unlimited"
            model = CLAUDE_TIER_MODELS.get(tier) if LLM_BACKEND == "claude" else TIERS[tier]
            print(f"  {tier:10s}  {cap_str:18s}  model: {model}")
        return

    if args.ping:
        content = call_llm(
            args.tier,
            "You are a helpful assistant. Reply in 5 words or fewer.",
            "What model are you?",
            max_tokens=30,
        )
        if content is None:
            print("[router] ping failed", file=sys.stderr)
            sys.exit(1)
        print(f"[router] tier={args.tier} response: {content!r}")
        return

    ap.print_help()


if __name__ == "__main__":
    main()
