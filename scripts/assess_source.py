"""
assess_source.py — Phase 3 Assessment Layer: bookmark-driven, web-enriched verdict
====================================================================================

For a high-signal source, invoke a headless agentic claude call that reads the
candidate project directories live AND follows web links (WebFetch/WebSearch) to
the real repo/skill before judging, then writes:
  - knowledge/_assessments.json  (one record per assessed source)
  - tasks/<slug>.md              (if max fit_score >= task_threshold)
  - tasks/_tasks.json            (upsert slug → {type, top_project, ...})

The agentic call uses `claude -p --allowedTools "Read Grep Glob WebFetch WebSearch"`
with `--add-dir` pointing at the candidate projects + the xAI vault so the agent
can cite actual file state in its verdict AND resolve real repo links.

CLI
---
  # Assess by knowledge page path:
  python3 assess_source.py --page knowledge/some-page.md

  # Assess by raw text + URL (no existing page required):
  python3 assess_source.py --text "…" --url "https://…"

  # Assess by slug (knowledge/<slug>.md):
  python3 assess_source.py --slug some-page

  # Assess inbox (bookmark-driven, reads knowledge/_trends.json):
  python3 assess_source.py --inbox                  # skill-only, top-20
  python3 assess_source.py --inbox --limit 5        # top-5 skill items
  python3 assess_source.py --inbox --all            # every inbox item
  python3 assess_source.py --inbox --skill-only     # default, explicit
  python3 assess_source.py --inbox --refresh        # re-assess already-assessed

  # Dry run (print verdict, write nothing):
  python3 assess_source.py --page knowledge/foo.md --dry-run
  python3 assess_source.py --inbox --limit 3 --dry-run

  # Control project fan-out and task threshold:
  python3 assess_source.py --page knowledge/foo.md --top-n 2 --task-threshold 70

Module API
----------
  from assess_source import assess
  result = assess(source, top_n=3, task_threshold=60, dry_run=False)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

# ── Paths ──────────────────────────────────────────────────────────────────────
XAI = Path(__file__).resolve().parent.parent
SCRIPTS = XAI / "scripts"
KNOWLEDGE = XAI / "knowledge"
TASKS_DIR = XAI / "tasks"
SKILL_PATH = XAI / ".claude" / "skills" / "assess-source" / "SKILL.md"
ASSESSMENTS_PATH = KNOWLEDGE / "_assessments.json"
TASKS_JSON = TASKS_DIR / "_tasks.json"
PROJECT_STATUS_PATH = KNOWLEDGE / "_PROJECT_STATUS.md"
PROJECTS_DIR = XAI / "projects"
REGISTRY_PATH = PROJECTS_DIR / "_registry.json"

# Ensure scripts/ is on sys.path for relative imports.
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

# Load .env (same pattern as every other xai script).
_ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if _ENV_PATH.exists():
    for _line in _ENV_PATH.read_text().splitlines():
        if "=" in _line and not _line.strip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

# Valid types from the skill rubric.
VALID_TYPES = {"skill", "tool", "local-model", "workflow", "library", "technique", "research", "product"}
# Valid interventions.
VALID_INTERVENTIONS = {
    "introduce-loop", "add-skill", "add-agent", "add-subagent", "add-orchestrator",
    "add-validation", "upgrade-component", "integrate-tool", "try-experiment",
}

# Stable scratch cwd shared with llm_router (keeps the headless agent out of the repo tree).
_CLAUDE_CWD = Path(tempfile.gettempdir()) / "xai_llm_sandbox"

CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")


# ── Reasoning-tier routing + budget accounting (P0) ───────────────────────────
# The assessment is the highest-stakes reasoning call in the pipeline. It used to
# shell `claude -p --model sonnet` once per source AND never touch check_budget /
# _increment_tier_call_count — so it ran on the balanced model and escaped the
# daily reasoning cap entirely. These helpers route it to Opus (per
# tools/model_routing.md), gate it on the cap, and record it. Fail-open if
# llm_router is unavailable so a single-module test still runs.

def _reasoning_model() -> str:
    """Model for the assessment tier (reasoning → Opus per model_routing.md)."""
    try:
        from llm_router import CLAUDE_TIER_MODELS
        return CLAUDE_TIER_MODELS.get("reasoning", "opus")
    except Exception:
        return "opus"


def _reasoning_budget_ok() -> bool:
    """True if today's reasoning cap still has headroom (fail-open if router absent)."""
    try:
        from llm_router import check_budget
        return check_budget("reasoning")
    except Exception:
        return True


def _record_reasoning_usage(model: str, envelope: dict) -> None:
    """Count this assessment against the daily reasoning cap (it historically escaped it)."""
    try:
        from llm_router import _increment_tier_call_count
        usage = envelope.get("usage") or {}
        _increment_tier_call_count(
            "reasoning", f"claude/{model}",
            int(usage.get("input_tokens") or 0),
            int(usage.get("output_tokens") or 0),
            float(envelope.get("total_cost_usd") or 0.0),
        )
    except Exception as e:
        print(f"[assess] usage increment skipped: {e}", file=sys.stderr)


# ── Env helper (extracted from llm_router._call_claude_cli) ───────────────────
# NOTE: llm_router.claude_child_env() is the canonical source; this import
# is done lazily below so we can test just this module without llm_router.


def _get_child_env() -> dict:
    """Build a clean subprocess env for headless claude calls.

    Strips session-local CLAUDE_CODE_* / ANTHROPIC_* vars that would hijack
    auth when invoked from inside another Claude Code session.
    Imported from llm_router.claude_child_env() when available; falls back to
    the inline copy here so assess_source is self-contained.
    """
    try:
        from llm_router import claude_child_env
        return claude_child_env()
    except (ImportError, AttributeError):
        child_env = dict(os.environ)
        for var in (
            "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID",
            "CLAUDE_CODE_EXECPATH", "CLAUDE_AGENT_SDK_VERSION",
            "CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH", "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH",
            "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY",
        ):
            child_env.pop(var, None)
        return child_env


# ── Registry helpers ───────────────────────────────────────────────────────────

def _load_registry() -> dict:
    try:
        return json.loads(REGISTRY_PATH.read_text())
    except Exception:
        return {"projects": {}}


def _project_paths(names: list[str]) -> dict[str, str]:
    """Map project names to absolute paths from the registry."""
    reg = _load_registry()
    projects = reg.get("projects") or {}
    result: dict[str, str] = {}
    for name in names:
        entry = projects.get(name)
        if entry and entry.get("path"):
            result[name] = entry["path"]
    return result


def _has_profile(name: str) -> bool:
    """True if a distilled projects/<name>/profile.md exists (ADR-0002 LENS)."""
    try:
        from project_intel import profile_path
        return profile_path(name).exists()
    except Exception:
        return False


def _project_profile(name: str) -> str:
    """Return a text profile of a project for the user prompt.

    Prefers the distilled projects/<name>/profile.md (ADR-0002) + recent per-project
    memory, so the assessor reasons from a cached digest instead of live-reading repo
    files every bookmark (the per-bookmark token win). Falls back to the registry blob.
    """
    try:
        from project_intel import read_profile, recent_memory
        body = read_profile(name)
        if body:
            mem = recent_memory(name, limit=8)
            mem_block = (f"\n\n### Prior decisions for {name} (memory — learn from these)\n{mem}"
                         if mem else "")
            return body + mem_block
    except Exception:
        pass
    reg = _load_registry()
    proj = (reg.get("projects") or {}).get(name)
    if not proj:
        return f"[{name}: not in registry]"
    flags = []
    for flag, label in [
        ("has_agents", "has-agents"), ("has_skills", "has-skills"),
        ("has_loops", "has-loops"), ("has_tests", "has-tests"),
        ("has_orchestrator", "has-orchestrator"),
    ]:
        if proj.get(flag):
            flags.append(label)
    non_goals = proj.get("non_goals") or []
    return (
        f"Project: {name}\n"
        f"  Path: {proj.get('path', '?')}\n"
        f"  Purpose: {proj.get('purpose') or '(unknown)'}\n"
        f"  Stack: {', '.join(proj.get('stack') or [])}\n"
        f"  Domains: {', '.join(proj.get('domains') or [])}\n"
        f"  Keywords: {', '.join(proj.get('keywords') or [])}\n"
        f"  Current needs: {'; '.join(proj.get('current_needs') or [])}\n"
        f"  NON-GOALS (hard reject — if the source serves only these, fit_score must be low): "
        f"{'; '.join(non_goals) or '(none stated)'}\n"
        f"  Agentic shape: {', '.join(flags) or 'none'}\n"
        f"  Languages: {', '.join(proj.get('languages') or [])}"
    )


# ── Source loading ─────────────────────────────────────────────────────────────

def _load_page(page_path: Path) -> dict | None:
    """Load a knowledge page into a source dict."""
    try:
        from _extract_common import parse_markdown_note
    except ImportError:
        return None
    try:
        fm, body = parse_markdown_note(page_path)
        srcs = fm.get("sources") or []
        # Derive the tweet id from a "tweet:<id>" source so visual context resolves.
        tweet_id = ""
        for s in srcs:
            mm = re.match(r"tweet:(\d+)", str(s))
            if mm:
                tweet_id = mm.group(1); break
        return {
            "slug": page_path.stem,
            "id": tweet_id,
            "title": fm.get("title") or page_path.stem,
            "url": srcs[0] if srcs else "",
            "text": body[:3000],
            "tags": fm.get("tags") or [],
            "bucket": fm.get("bucket") or "",
            "score": fm.get("score") or 0,
        }
    except Exception as e:
        print(f"[assess] failed to load page {page_path}: {e}", file=sys.stderr)
        return None


def _source_keywords(source: dict) -> list[str]:
    """Extract keywords from source tags + tokenized title/text."""
    kws: set[str] = set()
    for tag in (source.get("tags") or []):
        kws.add(tag.lower().strip())
    title = (source.get("title") or "").lower()
    # simple word tokenization — keep words >= 4 chars, drop common words
    _stop = {"with", "from", "that", "this", "into", "have", "been", "will",
              "using", "your", "their", "about", "would", "through", "which"}
    for word in title.replace("-", " ").split():
        w = word.strip(".,!?:;()[]")
        if len(w) >= 4 and w not in _stop:
            kws.add(w)
    # also tokenize first 200 chars of body
    body_snippet = (source.get("text") or "")[:200].lower()
    for word in body_snippet.replace("-", " ").split():
        w = word.strip(".,!?:;()[]")
        if len(w) >= 4 and w not in _stop:
            kws.add(w)
    return list(kws)


# ── Morning state ──────────────────────────────────────────────────────────────

def _morning_state_block() -> str:
    """Return owner focus/avoid as a prompt block, or '' if unavailable."""
    try:
        from morning_state import is_fresh, load_state, to_prompt_block
        state = load_state()
        if is_fresh(state):
            return to_prompt_block(state)
    except Exception:
        pass
    return ""


def _project_status_block() -> str:
    """Return a compact PROJECT STATUS block, or '' if unavailable."""
    try:
        from _extract_common import project_status_block
        return project_status_block(max_chars=600)
    except Exception:
        pass
    return ""


# ── Inbox helpers (Phase 3) ───────────────────────────────────────────────────

# Keywords that indicate a source is skill/agent/tool-oriented.
_SKILL_KWS = frozenset({
    "skill", "loop", "agent", "mcp", "subagent", "orchestrator",
    "harness", "tool", "repo", "github", "workflow", "library",
    "framework", "sdk", "plugin", "extension", "automation",
})


def _is_skill_item(item: dict) -> bool:
    """Return True if the item text or URL suggests a skill/agent/tool source."""
    text = (item.get("text") or "").lower()
    url = (item.get("url") or "").lower()
    return any(kw in text or kw in url for kw in _SKILL_KWS)


def _inbox_items_from_trends() -> list[dict]:
    """Read inbox items from knowledge/_trends.json (same as trend_inbox() in ui/app.py).

    Returns a list of source dicts {id, text, url, source, handle, date, trend_score}
    deduped by url/id, sorted by bookmark-first then skill-first then trend_score desc.
    """
    import re as _re
    from html import unescape as _unescape

    trends_path = KNOWLEDGE / "_trends.json"
    if not trends_path.exists():
        print(f"[assess] _trends.json not found at {trends_path}", file=sys.stderr)
        return []

    try:
        data = json.loads(trends_path.read_text())
    except Exception as e:
        print(f"[assess] failed to read _trends.json: {e}", file=sys.stderr)
        return []

    seen: set[str] = set()
    items: list[dict] = []

    for trend in data.get("trends", []):
        keyword = trend.get("keyword", "trend")
        trend_score = float(trend.get("trend_score") or 0)
        for ctx in trend.get("context", []):
            url = ctx.get("url", "")
            raw_text = ctx.get("text", "")
            text = _unescape(_re.sub(r"\s+", " ", raw_text)).strip()
            identity = url or f"{keyword}:{text[:80]}"
            if not text or identity in seen:
                continue
            seen.add(identity)

            # tweet_id extraction
            m = _re.search(r"/status/(\d+)", url or "")
            url_id = m.group(1) if m else ""

            # slugify for non-tweet items
            def _slugify(t: str) -> str:
                t = t.lower()
                t = _re.sub(r"https?://\S+", "", t)
                t = _re.sub(r"[^a-z0-9]+", "-", t)
                return t.strip("-")[:80] or "inbox-item"

            item_id = url_id or _slugify(f"{keyword}-{ctx.get('label', '')}-{text[:72]}")
            items.append({
                "id": item_id,
                "text": text,
                "url": url,
                "source": ctx.get("source", "unknown"),
                "handle": ctx.get("label", ""),
                "date": ctx.get("date", ""),
                "trend_score": trend_score,
                "keyword": keyword,
            })

    return items


def _rank_inbox_items(items: list[dict], skill_only: bool = True) -> list[dict]:
    """Sort inbox items: X-bookmark first, then skill-keyword match, then trend_score desc."""
    if skill_only:
        items = [it for it in items if _is_skill_item(it)]

    def _rank_key(it: dict) -> tuple:
        src = (it.get("source") or "").lower()
        is_x = src in ("x", "twitter")
        is_reddit = src == "reddit"
        # Source priority (owner's order): X bookmarks → Reddit → everything else.
        source_tier = 0 if is_x else (1 if is_reddit else 2)
        is_skill = _is_skill_item(it)
        return (
            source_tier,             # X → Reddit → other
            0 if is_skill else 1,    # skill items first
            -float(it.get("trend_score") or 0),  # high trend_score first
        )

    items.sort(key=_rank_key)
    return items


def _already_assessed_keys() -> set[str]:
    """Return the set of ids+urls already in _assessments.json."""
    assessments = _load_assessments()
    keys: set[str] = set()
    for slug, record in assessments.items():
        keys.add(slug)
        src_url = (record.get("source") or {}).get("url", "")
        if src_url:
            keys.add(src_url)
        src_id = (record.get("source") or {}).get("id", "")
        if src_id:
            keys.add(src_id)
    return keys


def _source_from_inbox_item(item: dict) -> dict:
    """Convert an inbox dict to the source dict expected by assess()."""
    from _extract_common import slugify as _slugify_common
    text = item.get("text") or ""
    url = item.get("url") or ""
    item_id = item.get("id") or ""
    title = text[:80].rstrip(" .")
    # Prefer tweet-id slug for stable dedup; fallback to text slug
    slug = item_id if item_id else _slugify_common(title)
    return {
        "slug": slug,
        "id": item_id,
        "title": title,
        "url": url,
        "text": text,
        "tags": [],
        "bucket": "inbox",
        "score": float(item.get("trend_score") or 0),
        "handle": item.get("handle") or "",
        "date": item.get("date") or "",
    }


def _image_for_source(source: dict) -> str | None:
    """Return a vault-relative image path for the source, downloading from
    media_urls if needed. Enables Claude-vision reading during assessment
    (free on the subscription; Read tool + --add-dir XAI already cover it).
    No-ops gracefully when the item has no image.
    """
    tid = str(source.get("id") or source.get("slug") or "").strip()
    if not tid:
        return None
    assets = XAI / "raw" / "assets"
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        p = assets / f"{tid}{ext}"
        if p.exists():
            return str(p.relative_to(XAI))
    # Not downloaded yet — try the first media_url (bookmarks carry these).
    urls = source.get("media_urls") or []
    if not urls:
        return None
    try:
        from fetch_media import fetch_image
        assets.mkdir(parents=True, exist_ok=True)
        url = urls[0]
        ext = ".png" if ".png" in url.lower() else ".jpg"
        dest = assets / f"{tid}{ext}"
        if fetch_image(url, dest):
            return str(dest.relative_to(XAI))
    except Exception:
        pass
    return None


def _trend_corroboration_line(item: dict) -> str:
    """Return a light 'also trending' prompt line if the item's keyword has high trend_score."""
    score = float(item.get("trend_score") or 0)
    keyword = item.get("keyword") or ""
    if score >= 50 and keyword:
        return f"\n> Also trending: keyword='{keyword}' (trend_score={score:.0f}) — durable signal."
    return ""


# ── Agentic claude invocation ──────────────────────────────────────────────────

def _run_agent(
    user_prompt: str,
    add_dirs: list[str],
    skill_text: str,
    timeout: int = 240,
) -> dict | None:
    """Invoke `claude -p` with agentic tools and --add-dir for each project.

    Uses the VERIFIED invocation pattern from the spec:
      claude -p --model sonnet --output-format json
             --allowedTools "Read Grep Glob WebFetch WebSearch"
             --add-dir <proj1> --add-dir <proj2> ... --add-dir <xai vault>
             --append-system-prompt "<rubric>"

    The user prompt is passed on stdin.

    Returns the parsed result dict (from `_extract_common.parse_json_response`),
    or None on any failure.
    """
    _CLAUDE_CWD.mkdir(parents=True, exist_ok=True)
    child_env = _get_child_env()

    # Assessment is the reasoning tier (Opus per model_routing.md). Gate on the
    # daily reasoning cap so this high-stakes call stops escaping the budget; on
    # cap-exhaustion we SKIP the source (never silently downgrade the model).
    model = _reasoning_model()
    if not _reasoning_budget_ok():
        print("[assess] reasoning cap reached for today — skipping source "
              "(no model downgrade)", file=sys.stderr)
        return None

    cmd = [
        CLAUDE_BIN, "-p",
        "--model", model,
        "--output-format", "json",
        "--allowedTools", "Read Glob Grep WebFetch WebSearch",
    ]
    # Add each project dir then the vault itself
    for d in add_dirs:
        cmd += ["--add-dir", d]
    cmd += ["--add-dir", str(XAI)]
    # Append the rubric as a system prompt suffix
    cmd += ["--append-system-prompt", skill_text]

    print(f"[assess] invoking agent with {len(add_dirs)} project dir(s) + vault …", file=sys.stderr)
    print(f"[assess] cmd: {' '.join(cmd[:8])} … --add-dir … --append-system-prompt <rubric>", file=sys.stderr)

    try:
        proc = subprocess.run(
            cmd,
            input=user_prompt,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(_CLAUDE_CWD),
            env=child_env,
        )
    except subprocess.TimeoutExpired:
        print(f"[assess] agent timed out after {timeout}s", file=sys.stderr)
        return None

    if proc.returncode != 0 and not proc.stdout.strip():
        print(f"[assess] agent exit {proc.returncode}: {proc.stderr[:400]}", file=sys.stderr)
        return None

    # Parse the outer claude -p JSON envelope
    try:
        envelope = json.loads(proc.stdout)
    except Exception as e:
        print(f"[assess] non-JSON agent output: {e}; stdout={proc.stdout[:300]}", file=sys.stderr)
        return None

    if envelope.get("is_error") or envelope.get("subtype") != "success":
        status = envelope.get("api_error_status")
        result_text = str(envelope.get("result", ""))[:300]
        hint = ""
        if status == 401:
            hint = "  → run `claude setup-token` once to authenticate."
        print(f"[assess] agent error status={status}: {result_text}{hint}", file=sys.stderr)
        return None

    result_text = (envelope.get("result") or "").strip()
    if not result_text:
        print("[assess] agent returned empty result", file=sys.stderr)
        return None

    # Account this reasoning call against the daily cap — it used to escape it.
    _record_reasoning_usage(model, envelope)

    # Parse the inner JSON verdict using _extract_common
    try:
        from _extract_common import parse_json_response
        verdict = parse_json_response(result_text)
    except ImportError:
        import re
        # fallback: strip fences manually
        text = result_text
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
        text = text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
            text = re.sub(r"\s*```\s*$", "", text, flags=re.MULTILINE)
        m = re.search(r"\{[\s\S]*\}", text)
        if m:
            text = m.group(0)
        try:
            verdict = json.loads(text)
        except Exception:
            verdict = None

    if not isinstance(verdict, dict):
        print(f"[assess] verdict is not a dict: {result_text[:300]}", file=sys.stderr)
        return None

    return verdict


# ── Verdict validation ─────────────────────────────────────────────────────────

def _validate_verdict(verdict: dict) -> dict:
    """Clamp/validate the verdict fields in-place. Returns the (possibly fixed) verdict."""
    if verdict.get("type") not in VALID_TYPES:
        verdict["type"] = "technique"
    # Clamp numeric fields
    verdict["owner_relevance"] = max(0, min(100, int(verdict.get("owner_relevance") or 0)))
    fits = verdict.get("fits")
    if not isinstance(fits, list):
        verdict["fits"] = []
    else:
        for fit in fits:
            if not isinstance(fit, dict):
                continue
            fit["fit_score"] = max(0, min(100, int(fit.get("fit_score") or 0)))
            if fit.get("intervention") not in VALID_INTERVENTIONS:
                fit["intervention"] = "try-experiment"
            if fit.get("effort") not in ("S", "M", "L"):
                fit["effort"] = "M"
            _apply_score_basis(fit)
    if not verdict.get("recommended"):
        verdict["recommended"] = "retain as knowledge"
    # Phase 3 fields: source_link + confidence
    if "source_link" not in verdict:
        verdict["source_link"] = ""
    # P3: observed facts about the real artifact (the adoption doc builds from these).
    if not isinstance(verdict.get("source_facts"), list):
        verdict["source_facts"] = []
    if verdict.get("confidence") not in ("high", "medium", "low"):
        verdict["confidence"] = "medium"
    # Anti-anchor (P1): any fit whose decomposition looks rubber-stamped demotes
    # the whole verdict's confidence — a maxed-out, evidence-free score is noise.
    if any(isinstance(f, dict) and f.get("anchor_suspect")
           for f in (verdict.get("fits") or [])):
        verdict["confidence"] = "low"
    return verdict


# Sub-score band maxima for the anchored rubric (P1). fit_score == sum of these.
_SCORE_BASIS_CAPS = {
    "need_match": 30,      # directly serves a stated current_need
    "surface_named": 30,   # names a real existing file/dir/surface it plugs into
    "effort_inverse": 20,  # lower effort scores higher (S≈20, M≈12, L≈4)
    "non_goal_clear": 20,  # in-domain, no NON-GOAL conflict
}


def _apply_score_basis(fit: dict) -> None:
    """Recompute fit_score from the forced score_basis decomposition (P1).

    The dominant jankiness was anchor-and-adjust: free-floating fit_scores
    snapped to ~30/~65 (terminal digits cluster on 8/2/5; the 50-59 band was
    nearly empty). Forcing the model to emit four evidence-backed sub-scores and
    then DERIVING fit_score = their sum removes the free-floating anchor.

    Each sub-score may be a bare int or a {"score", "evidence"} cell. Anti-anchor
    guard: if all four sit at their band maximum AND any evidence string is
    missing, the decomposition is rubber-stamped → flag anchor_suspect.
    """
    sb = fit.get("score_basis")
    if not isinstance(sb, dict) or not sb:
        fit.setdefault("score_basis", {})
        return
    total = 0
    maxed = 0
    missing_evidence = False
    for key, cap in _SCORE_BASIS_CAPS.items():
        cell = sb.get(key)
        if isinstance(cell, dict):
            score = max(0, min(cap, int(cell.get("score") or 0)))
            evidence = str(cell.get("evidence") or "").strip()
            cell["score"] = score
        else:
            score = max(0, min(cap, int(cell or 0)))
            evidence = ""
            sb[key] = {"score": score, "evidence": ""}
        total += score
        if score >= cap:
            maxed += 1
        if not evidence:
            missing_evidence = True
    # Derive fit_score from the decomposition; this is the de-anchoring step.
    fit["fit_score"] = max(0, min(100, total))
    if maxed == len(_SCORE_BASIS_CAPS) and missing_evidence:
        fit["anchor_suspect"] = True


# ── Persistence helpers ────────────────────────────────────────────────────────

def _load_assessments() -> dict:
    if not ASSESSMENTS_PATH.exists():
        return {}
    try:
        return json.loads(ASSESSMENTS_PATH.read_text())
    except Exception:
        return {}


def _save_assessments(data: dict) -> None:
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)
    ASSESSMENTS_PATH.write_text(json.dumps(data, indent=2) + "\n")


def _load_tasks_json() -> dict:
    if not TASKS_JSON.exists():
        return {}
    try:
        return json.loads(TASKS_JSON.read_text())
    except Exception:
        return {}


def _save_tasks_json(data: dict) -> None:
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    TASKS_JSON.write_text(json.dumps(data, indent=2) + "\n")


def _write_task_page(slug: str, source: dict, verdict: dict) -> Path:
    """Write tasks/task-<slug>.md with correct frontmatter and body.

    The task file uses the prefix "task-" to avoid a duplicate stem with the
    knowledge/<slug>.md page that was the source of the assessment.
    """
    TASKS_DIR.mkdir(parents=True, exist_ok=True)

    task_slug = f"task-{slug}"
    fits = verdict.get("fits") or []
    top_fit = max(fits, key=lambda f: f.get("fit_score", 0)) if fits else {}
    top_intervention = top_fit.get("intervention", "try-experiment")
    target_projects = list({f.get("project") for f in fits if f.get("project")})
    today = datetime.now().date().isoformat()
    # Prefer the verdict's clean subtype (a crafted noun phrase) over raw tweet
    # text, so task/hero titles read like intent ("Parallel Coding-Agent
    # Orchestration") not a slug or a tweet fragment.
    _sub = (verdict.get("subtype") or "").strip()
    if _sub:
        title = _sub[0].upper() + _sub[1:]
    else:
        title = source.get("title") or slug.replace("-", " ").title()

    # Build frontmatter — tags use only taxonomy-valid values: tasks + assessment.
    # The source type is stored in the `type` field, not as a tag.
    fm_lines = [
        "---",
        f'title: "{title}"',
        f"type: {verdict.get('type', 'technique')}",
        f"subtype: {verdict.get('subtype', '')}",
        f"bucket: tasks",
        f"target_projects: [{', '.join(target_projects)}]",
        f"top_intervention: {top_intervention}",
        f"owner_relevance: {verdict.get('owner_relevance', 0)}",
        f"source_url: {source.get('url', '')}",
        f"kind: assessment",
        f"created: {today}",
        f"updated: {today}",
        f"tags: [tasks, assessment]",
        f"sources: []",
        "---",
        "",
    ]

    # Build body — at least 2 wikilinks required by lint (inbound from index.md
    # handles the orphan check; outbound links are: [[trends]] + [[knowledge/<slug>]]).
    recommended = verdict.get("recommended") or "retain as knowledge"
    body_lines = [
        f"# {title}",
        "",
        f"> **Recommended:** {recommended}",
        "",
        f"**Source type:** {verdict.get('type', '?')} — {verdict.get('subtype', '')}",
        "",
        f"**Summary:** {verdict.get('summary', '')}",
        "",
        "## Fits by Project",
        "",
    ]

    if fits:
        body_lines += [
            "| Project | Score | Intervention | Effort | Why |",
            "|---|---|---|---|---|",
        ]
        for fit in sorted(fits, key=lambda f: -f.get("fit_score", 0)):
            proj = fit.get("project", "?")
            score = fit.get("fit_score", 0)
            intervention = fit.get("intervention", "?")
            effort = fit.get("effort", "?")
            why = (fit.get("why") or "").replace("|", "\\|")
            body_lines.append(f"| [[{proj}]] | {score} | `{intervention}` | {effort} | {why} |")
    else:
        body_lines.append("_No project fits identified._")

    # Related section provides outbound wikilinks lint requires.
    # For inbox items (bucket="inbox" or no knowledge page), we use the source URL
    # as a plain reference rather than a broken [[knowledge/<slug>]] wikilink.
    # We still emit [[trends]] + at least one [[project]] wikilink from the fits table
    # (already present above), so lint's 2-wikilink minimum is satisfied.
    knowledge_page = KNOWLEDGE / f"{slug}.md"
    is_inbox_source = source.get("bucket") == "inbox" or not knowledge_page.exists()
    body_lines += ["", "## Related", f"- [[trends]]"]
    if is_inbox_source:
        src_url = source.get("url") or ""
        src_link = verdict.get("source_link") or src_url
        if src_link:
            body_lines.append(f"- Source: {src_link}")
        else:
            body_lines.append("- Source: (inbox item — no knowledge page)")
    else:
        body_lines.append(f"- [[knowledge/{slug}]]")
    body_lines.append("")

    content = "\n".join(fm_lines) + "\n".join(body_lines) + "\n"
    page_path = TASKS_DIR / f"{task_slug}.md"
    page_path.write_text(content)
    return page_path


# ── Dedup by source id ─────────────────────────────────────────────────────────

# Hosts whose URLs identify a concrete artifact (repo/model/package). Used for
# CROSS-SOURCE dedup (P5): the same repo seen via X and via Reddit should
# reconcile to ONE verdict, not two divergent LLM rolls.
_ARTIFACT_HOSTS = {
    "github.com", "gitlab.com", "huggingface.co", "pypi.org",
    "npmjs.com", "bitbucket.org",
}
# Path segments that are NOT a repo root (so we never key on a sub-page).
_NON_REPO_SEGS = {"tree", "blob", "releases", "tags", "issues", "pulls", "wiki", "commits"}


def _canonical_source_key(url: str) -> str:
    """Normalize an artifact URL to 'host/owner/repo', or '' if not an artifact.

    Conservative on purpose — over-merging two distinct repos is the real risk,
    so we key only on known artifact hosts + the first two path segments, and
    return '' for tweets / reddit threads / news so they never collapse together.
    """
    if not url:
        return ""
    m = re.match(r"https?://(?:www\.)?([^/]+)/([^/?#]+)/([^/?#]+)", url.strip())
    if not m:
        return ""
    host, owner, repo = m.group(1).lower(), m.group(2).lower(), m.group(3).lower()
    if host not in _ARTIFACT_HOSTS:
        return ""
    repo = re.sub(r"\.git$", "", repo)
    if owner in _NON_REPO_SEGS or repo in _NON_REPO_SEGS:
        return ""
    return f"{host}/{owner}/{repo}"


def _repo_key_from_text(text: str) -> str:
    """First artifact-host URL embedded in the source text → canonical key, or ''."""
    for m in re.finditer(r"https?://[^\s)\]]+", text or ""):
        k = _canonical_source_key(m.group(0))
        if k:
            return k
    return ""


def _source_repo_key(source: dict) -> str:
    """Best artifact key for a source: its URL first, then any link in its text."""
    return _canonical_source_key(source.get("url") or "") or _repo_key_from_text(source.get("text") or "")


def _source_tweet_id(source: dict) -> str:
    """Tweet/source id for a source dict (url, or its page's sources line)."""
    m = re.search(r"/status/(\d+)", source.get("url") or "")
    if m:
        return m.group(1)
    slug = source.get("slug") or ""
    for bucket in ("must_try", "knowledge", "inbox"):
        p = XAI / bucket / f"{slug}.md"
        if p.exists():
            m = re.search(r"(?:tweet:|/status/)(\d+)", p.read_text(errors="ignore")[:600])
            if m:
                return m.group(1)
    return ""


def _find_assessed_twin(src_id: str, exclude_slug: str, repo_key: str = "") -> str | None:
    """Another assessed slug for the SAME source — by tweet id OR (P5) by the
    same artifact repo key, so a repo seen via X and via Reddit reuses one verdict."""
    assessments = _load_assessments()
    for key, rec in assessments.items():
        if key == exclude_slug:
            continue
        if not rec.get("verdict"):
            continue
        link = (rec["verdict"].get("source_link") or "")
        if src_id and f"/status/{src_id}" in link:
            return key
        # Cross-source artifact match (P5): same host/owner/repo as a prior
        # record's resolved source_link (or its raw source url).
        if repo_key:
            prior_key = (_canonical_source_key(link)
                         or _canonical_source_key((rec.get("source") or {}).get("url") or ""))
            if prior_key and prior_key == repo_key:
                return key
        if src_id:
            for bucket in ("must_try", "knowledge", "tasks"):
                p = XAI / bucket / f"{key}.md"
                if p.exists() and re.search(rf"(?:tweet:|/status/){src_id}\b",
                                            p.read_text(errors="ignore")[:600]):
                    return key
    return None


# ── Main assessment function ───────────────────────────────────────────────────

def assess(
    source: dict,
    top_n: int = 3,
    task_threshold: int = 60,
    dry_run: bool = False,
) -> dict:
    """Assess a source: run the agentic claude call and write outputs.

    Args:
        source: dict with keys: slug, title, url, text, tags, bucket, score.
        top_n: max number of candidate projects to fan-out to.
        task_threshold: min fit_score to trigger task creation.
        dry_run: if True, print verdict but write nothing.

    Returns:
        dict with keys: ok, verdict, task_path (if created).
    """
    slug = source.get("slug") or "unknown"

    # Step 0: Dedup by source — the same tweet ingested under two slugs used
    # to get two divergent LLM verdicts (e.g. the glass technique: 52 vs 62).
    # If another slug with the SAME source id already has a verdict, reuse it.
    src_id = _source_tweet_id(source)
    repo_key = _source_repo_key(source)
    if (src_id or repo_key) and not dry_run:
        twin = _find_assessed_twin(src_id, exclude_slug=slug, repo_key=repo_key)
        if twin:
            print(f"[assess] same source ({src_id or repo_key}) already assessed as "
                  f"'{twin}' — reusing verdict, no LLM call", file=sys.stderr)
            assessments = _load_assessments()
            rec = dict(assessments[twin])
            rec["reused_from"] = twin
            rec["assessed_at"] = datetime.now().isoformat()
            assessments[slug] = rec
            _save_assessments(assessments)
            verdict = rec.get("verdict") or {}
            fits = verdict.get("fits") or []
            return {"ok": True, "verdict": verdict, "task_path": None,
                    "max_fit_score": max((f.get("fit_score", 0) for f in fits), default=0),
                    "reused_from": twin}

    # Step 1: Load supporting context
    try:
        from scan_projects import prefilter_projects, load_registry
    except ImportError as e:
        print(f"[assess] cannot import scan_projects: {e}", file=sys.stderr)
        return {"ok": False}

    # Step 1.5: Refresh project profiles so fits judge against the CURRENT
    # repo state (layout, needs). Pure-Python, respects owner_edited; a stale
    # profile is how packages end up naming files that no longer exist.
    try:
        from scan_projects import write_all_profiles
        write_all_profiles()
    except Exception as e:
        print(f"[assess] profile refresh skipped: {e}", file=sys.stderr)

    # Step 2: Prefilter candidate projects
    keywords = _source_keywords(source)
    candidate_names = prefilter_projects(keywords, top_n=top_n)
    if not candidate_names:
        # Fall back to all registered projects (up to top_n)
        reg = load_registry()
        candidate_names = list((reg.get("projects") or {}).keys())[:top_n]

    # Token optimization (ADR-0002): only --add-dir projects WITHOUT a distilled
    # profile.md. Profiled projects are judged from the injected digest, so the
    # agent doesn't re-Read their repo files every bookmark (the per-bookmark
    # token hog). Profile-less projects keep the live-read fallback.
    candidate_paths_map = _project_paths(candidate_names)
    profiled = [n for n in candidate_names if _has_profile(n)]
    add_dirs = [p for n, p in candidate_paths_map.items() if not _has_profile(n)]

    print(f"[assess] source={slug!r} candidates={candidate_names} "
          f"profiled={profiled} live_read_dirs={len(add_dirs)}", file=sys.stderr)

    # Step 3: Load skill rubric
    if not SKILL_PATH.exists():
        print(f"[assess] SKILL.md not found at {SKILL_PATH}", file=sys.stderr)
        return {"ok": False}
    skill_text = SKILL_PATH.read_text()

    # Step 4: Build user prompt
    morning_block = _morning_state_block()
    status_block = _project_status_block()

    candidate_profiles = "\n\n".join(
        _project_profile(name) for name in candidate_names
    )

    # Optional trending corroboration line (inbox items carry trend_score)
    trending_line = _trend_corroboration_line(source)

    user_prompt_parts = [
        "## Source to assess",
        "",
        f"**Title:** {source.get('title', slug)}",
        f"**URL:** {source.get('url', '(none)')}",
        f"**Handle:** {source.get('handle', '')}",
        f"**Tags:** {', '.join(source.get('tags') or [])}",
        "",
        "**Source text (first 2000 chars):**",
        (source.get("text") or "")[:2000],
        trending_line,
        "",
        "## Candidate projects (read these before judging)",
        "",
        candidate_profiles,
        "",
    ]
    # Visual context: if the tweet has a (downloadable) image, have the agent read it.
    img_rel = _image_for_source(source)
    if img_rel:
        user_prompt_parts += [
            "## Visual context (tweet image)",
            "",
            f"This source has an image at `{img_rel}` (inside the xAI vault, which is in --add-dir).",
            "Use the Read tool on that path — it may be a screenshot, UI, diagram, repo page, or chart.",
            "Factor its visual content into your verdict (what the tool/skill actually looks like or does).",
            "",
        ]
        print(f"[assess] visual context: {img_rel}", file=sys.stderr)
    if status_block:
        user_prompt_parts += ["## Vault system state", "", status_block, ""]
    if morning_block:
        user_prompt_parts += ["## Owner context", "", morning_block, ""]
    try:
        from _extract_common import recent_feedback_block
        fb = recent_feedback_block()
    except Exception:
        fb = ""
    if fb:
        user_prompt_parts += [
            "## Owner feedback history (learn from this)", "", fb, "",
            "Weight projects/interventions the owner has ADOPTED higher; down-weight ones "
            "marked NOT_USEFUL or SKIPPED for similar sources.", "",
        ]

    live_read_note = (
        "THEN: The candidate projects above are PRE-DISTILLED profiles (purpose, stack, "
        "surfaces, current-needs, NON-GOALS, architecture excerpt, and prior decisions). "
        "Judge fit from these digests — do NOT Read repo files unless a profile is clearly "
        "insufficient for a specific call. "
        if profiled else
        "THEN: Read at least one file from each candidate project directory.")
    if add_dirs and profiled:
        live_read_note += (f"Only these projects lack a digest and may be Read if needed: "
                           f"{', '.join(n for n in candidate_names if not _has_profile(n))}. ")
    user_prompt_parts += [
        "## Instructions",
        "",
        "FIRST: If the source text or URL contains any link (including t.co shortlinks,",
        "[link] placeholders, or direct URLs), use WebFetch to resolve it and read the",
        "real repo/skill/project page before judging. Set source_link to the resolved URL.",
        live_read_note,
        "Finally: output ONLY the JSON verdict described in your system prompt.",
        "No prose, no markdown fences.",
    ]
    user_prompt = "\n".join(user_prompt_parts)

    # Step 5: Invoke the agent
    verdict = None
    try:
        verdict = _run_agent(user_prompt, add_dirs, skill_text, timeout=240)
    except Exception as e:
        print(f"[assess] agent invocation error: {e}", file=sys.stderr)

    if not verdict:
        print(f"[assess] agent returned no verdict for {slug!r}", file=sys.stderr)
        return {"ok": False}

    # Step 6: Validate verdict
    verdict = _validate_verdict(verdict)
    print(f"[assess] verdict: type={verdict.get('type')} "
          f"fits={len(verdict.get('fits') or [])} "
          f"owner_relevance={verdict.get('owner_relevance')}",
          file=sys.stderr)

    if dry_run:
        print("[assess] dry-run: verdict follows", file=sys.stderr)
        print(json.dumps(verdict, indent=2))
        return {"ok": True, "verdict": verdict, "dry_run": True}

    # Step 7: Write _assessments.json
    assessments = _load_assessments()
    assessments[slug] = {
        "assessed_at": datetime.now().isoformat(),
        "candidates": candidate_names,
        "model": _reasoning_model(),
        "source": {
            "id": source.get("id", ""),
            "url": source.get("url", ""),
            "handle": source.get("handle", ""),
            "date": source.get("date", ""),
        },
        "source_link": verdict.get("source_link", ""),
        "confidence": verdict.get("confidence", "medium"),
        "verdict": verdict,
    }
    _save_assessments(assessments)
    print(f"[assess] wrote {ASSESSMENTS_PATH}", file=sys.stderr)

    # Append a per-project memory row for each fit (ADR-0002 ledger) so future
    # assessments learn from prior decisions about this project.
    try:
        from project_intel import append_memory
        for f in (verdict.get("fits") or []):
            proj = f.get("project")
            if proj:
                append_memory(proj, idea=slug, fit=f.get("fit_score", 0),
                              intervention=f.get("intervention", "?"),
                              status="assessed", why=f.get("why", ""))
    except Exception as e:
        print(f"[assess] memory append skipped: {e}", file=sys.stderr)

    # Step 8: Task creation if any fit_score >= threshold
    fits = verdict.get("fits") or []
    max_score = max((f.get("fit_score", 0) for f in fits), default=0)
    task_path: Path | None = None

    if max_score >= task_threshold:
        try:
            task_path = _write_task_page(slug, source, verdict)
            print(f"[assess] wrote task page: {task_path}", file=sys.stderr)
        except Exception as e:
            print(f"[assess] failed to write task page: {e}", file=sys.stderr)

        # Upsert _tasks.json — key is task-<slug> to match the file name
        try:
            tasks_data = _load_tasks_json()
            top_fit = max(fits, key=lambda f: f.get("fit_score", 0))
            task_key = f"task-{slug}"
            tasks_data[task_key] = {
                "source_slug": slug,
                "type": verdict.get("type"),
                "top_project": top_fit.get("project"),
                "intervention": top_fit.get("intervention"),
                "owner_relevance": verdict.get("owner_relevance"),
                "status": "open",
                "created": datetime.now().date().isoformat(),
            }
            _save_tasks_json(tasks_data)
            print(f"[assess] upserted {TASKS_JSON}", file=sys.stderr)
        except Exception as e:
            print(f"[assess] failed to update _tasks.json: {e}", file=sys.stderr)

        # P3: build the project-specific adoption doc NOW (upstream), so the
        # must-try page carries a real integration sketch grounded in source_facts
        # BEFORE the owner clicks Adopt. Gated on the reasoning cap (shares the
        # daily budget); on exhaustion we defer — Adopt still prepares on demand.
        top_fit = max(fits, key=lambda f: f.get("fit_score", 0))
        top_proj = top_fit.get("project")
        if top_proj and _reasoning_budget_ok():
            try:
                from prepare_task import prepare as _prepare_task
                pr = _prepare_task(slug, project=top_proj)
                if pr.get("ok"):
                    print(f"[assess] prepared upstream adoption doc → "
                          f"{pr.get('package_path')}", file=sys.stderr)
                else:
                    print(f"[assess] upstream prepare skipped: {pr.get('error')}", file=sys.stderr)
            except Exception as e:
                print(f"[assess] upstream prepare failed (non-fatal): {e}", file=sys.stderr)
        elif top_proj:
            print("[assess] reasoning cap reached — deferring adoption doc to Adopt-time",
                  file=sys.stderr)
    else:
        print(f"[assess] max fit_score={max_score} < threshold={task_threshold} → no task created",
              file=sys.stderr)

    return {
        "ok": True,
        "verdict": verdict,
        "task_path": str(task_path) if task_path else None,
        "max_fit_score": max_score,
    }


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description="Assess a source for project fit (Phase 3 — bookmark-driven)")
    src_group = ap.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--page", metavar="PATH",
                           help="Vault page path relative to xai/ (e.g. knowledge/foo.md)")
    src_group.add_argument("--slug", metavar="SLUG",
                           help="Shorthand for --page knowledge/<slug>.md")
    src_group.add_argument("--text", metavar="TEXT",
                           help="Raw source text (requires --url)")
    src_group.add_argument("--inbox", action="store_true",
                           help="Batch mode: assess inbox items from knowledge/_trends.json")

    # --text companion
    ap.add_argument("--url", metavar="URL", default="",
                    help="Source URL (used with --text)")

    # Shared options
    ap.add_argument("--top-n", type=int, default=3, dest="top_n",
                    help="Max candidate projects to assess against (default: 3)")
    ap.add_argument("--task-threshold", type=int, default=60, dest="task_threshold",
                    help="Minimum fit_score to create a task (default: 60)")
    ap.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="Print verdict without writing any files")

    # --inbox options
    ap.add_argument("--limit", type=int, default=20, metavar="N",
                    help="Max inbox items to assess (default: 20; used with --inbox)")
    ap.add_argument("--all", action="store_true", dest="inbox_all",
                    help="Assess every inbox item, not just skill subset (used with --inbox)")
    ap.add_argument("--skill-only", action="store_true", dest="skill_only",
                    help="Only assess skill/agent/tool items — this is the default (used with --inbox)")
    ap.add_argument("--refresh", action="store_true",
                    help="Re-assess items already in _assessments.json (used with --inbox)")

    args = ap.parse_args()

    # ── Single-source modes (--page, --slug, --text) ──────────────────────────
    source: dict | None = None

    if args.slug:
        page_path = XAI / "knowledge" / f"{args.slug}.md"
        if not page_path.exists():
            print(f"[assess] page not found: {page_path}", file=sys.stderr)
            sys.exit(1)
        source = _load_page(page_path)
        if not source:
            print(f"[assess] failed to load page: {page_path}", file=sys.stderr)
            sys.exit(1)

    elif args.page:
        page_path = XAI / args.page if not Path(args.page).is_absolute() else Path(args.page)
        if not page_path.exists():
            print(f"[assess] page not found: {page_path}", file=sys.stderr)
            sys.exit(1)
        source = _load_page(page_path)
        if not source:
            print(f"[assess] failed to load page: {page_path}", file=sys.stderr)
            sys.exit(1)

    elif args.text:
        from _extract_common import slugify
        title = args.text[:80]
        slug = slugify(title)
        source = {
            "slug": slug,
            "title": title,
            "url": args.url,
            "text": args.text,
            "tags": [],
            "bucket": "",
            "score": 0,
        }

    if source is not None:
        # Single-source path
        result = assess(source, top_n=args.top_n,
                        task_threshold=args.task_threshold,
                        dry_run=args.dry_run)

        if result.get("ok"):
            if not args.dry_run:
                verdict = result.get("verdict") or {}
                print(json.dumps(verdict, indent=2))
                if result.get("task_path"):
                    print(f"\n[assess] task written: {result['task_path']}", file=sys.stderr)
            sys.exit(0)
        else:
            print("[assess] assessment failed (see stderr for details)", file=sys.stderr)
            sys.exit(1)

    # ── --inbox batch mode ─────────────────────────────────────────────────────
    if not args.inbox:
        print("[assess] no source mode selected", file=sys.stderr)
        sys.exit(1)

    skill_only = not args.inbox_all  # default is skill-only unless --all passed
    # --skill-only is explicit but redundant (it's the default); honor --all to override
    if args.inbox_all:
        skill_only = False

    print(f"[assess] --inbox mode: skill_only={skill_only} limit={args.limit} refresh={args.refresh}",
          file=sys.stderr)

    # Read inbox items
    inbox_items = _inbox_items_from_trends()
    if not inbox_items:
        print("[assess] no inbox items found in _trends.json", file=sys.stderr)
        sys.exit(0)

    # Rank: bookmark-first, skill-first, trend_score desc
    ranked = _rank_inbox_items(inbox_items, skill_only=skill_only)

    # Dedup against already-assessed unless --refresh
    if not args.refresh:
        already = _already_assessed_keys()
        before = len(ranked)
        ranked = [
            it for it in ranked
            if it.get("id") not in already
            and it.get("url") not in already
        ]
        print(f"[assess] dedup: {before} → {len(ranked)} (skipping {before - len(ranked)} already assessed)",
              file=sys.stderr)

    # Cap to limit
    ranked = ranked[:args.limit]
    print(f"[assess] will assess {len(ranked)} item(s)", file=sys.stderr)

    n_ok = n_fail = 0
    for item in ranked:
        source = _source_from_inbox_item(item)
        slug = source["slug"]
        url = item.get("url", "")
        print(f"\n[assess] → {slug!r} | {url[:80]}", file=sys.stderr)
        try:
            result = assess(source, top_n=args.top_n,
                            task_threshold=args.task_threshold,
                            dry_run=args.dry_run)
            if result.get("ok"):
                verdict = result.get("verdict") or {}
                typ = verdict.get("type", "?")
                fits = verdict.get("fits") or []
                top_fit = max(fits, key=lambda f: f.get("fit_score", 0)) if fits else {}
                proj_intv = (
                    f"{top_fit.get('project','?')}/{top_fit.get('intervention','?')}"
                    if top_fit else "no task"
                )
                src_link = verdict.get("source_link") or "(not resolved)"
                confidence = verdict.get("confidence", "?")
                task_note = f" → task={result.get('task_path', 'none')}" if result.get("task_path") else ""
                print(f"  {slug} → type={typ} fit={proj_intv} link={src_link} conf={confidence}{task_note}")
                n_ok += 1
            else:
                print(f"  {slug} → FAILED (ok=False)", file=sys.stderr)
                n_fail += 1
        except Exception as e:
            print(f"  {slug} → FAILED: {e}", file=sys.stderr)
            n_fail += 1

    # Rebuild index.md so newly-written task pages aren't orphans or missing_from_index
    if not args.dry_run and n_ok > 0:
        try:
            from update_index import build_index
            index_path = XAI / "index.md"
            index_path.write_text(build_index())
            print(f"[assess] rebuilt index.md", file=sys.stderr)
        except Exception as e:
            print(f"[assess] index rebuild failed (non-fatal): {e}", file=sys.stderr)

    print(f"\n[assess] inbox done: ok={n_ok} failed={n_fail}", file=sys.stderr)
    sys.exit(0 if n_fail == 0 else 1)


if __name__ == "__main__":
    main()
