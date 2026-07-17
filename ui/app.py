#!/usr/bin/env python3
"""
xAI local cockpit backend.

Local-only owner workflow:
- serve the cockpit frontend from /ui-redesign/ (predecessor /ui-preview/ archived)
- expose actual trend/tweet/bookmark inbox data from _trends.json
- let the owner promote a selected item into must_try
- let the owner prepare PRD/design/plan docs
- let the owner prepare an implementation scaffold task without generated shell

No generated shell execution is exposed here.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from html import unescape
from datetime import date, datetime
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

XAI = Path(__file__).resolve().parents[1]
TRENDS_JSON = XAI / "knowledge" / "_trends.json"
SCORED_BOOKMARKS_JSON = XAI / "knowledge" / "_scored_bookmarks.json"
SKIPS_JSON = XAI / "knowledge" / "_skips.json"
BENCHMARKS_JSON = XAI / "knowledge" / "_benchmarks.json"
MUST_TRY = XAI / "must_try"
LOG = XAI / "log.md"
SCRIPTS = XAI / "scripts"


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:80] or "owner-selected-experiment"


def tweet_id(url: str) -> str:
    match = re.search(r"/status/(\d+)", url or "")
    return match.group(1) if match else ""


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _load_script(name: str):
    """Fresh-load a scripts/<name>.py module (same pattern as prepare_task)."""
    import importlib.util as _ilu
    spec = _ilu.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def trend_inbox(limit: int = 1000) -> list[dict]:
    """Return the inbox candidates (tweets + trend_context + bookmarks) from
    the trends sidecar. Sorted by trend_score desc, then by date desc. Capped
    only to keep the response sane; default 1000 covers the entire corpus for
    any vault < ~1500 items, so the UI never silently drops user bookmarks.
    """
    data = read_json(TRENDS_JSON, {"trends": []})
    seen: set[str] = set()
    items: list[dict] = []

    for trend in data.get("trends", []):
        keyword = trend.get("keyword", "trend")
        trend_score = trend.get("trend_score", 0)
        stats = trend.get("stats", {})
        for ctx in trend.get("context", []):
            url = ctx.get("url", "")
            text = unescape(re.sub(r"\s+", " ", ctx.get("text", "")).strip())
            identity = url or f"{keyword}:{text[:80]}"
            if not text or identity in seen:
                continue
            seen.add(identity)
            title_seed = text[:72].rstrip(" .")
            url_id = tweet_id(url)
            item_id = url_id or slugify(f"{keyword}-{ctx.get('label', '')}-{title_seed}")
            items.append({
                "id": item_id,
                "title": title_seed,
                "source": ctx.get("source", "unknown"),
                "label": unescape(ctx.get("label", "")),
                "type": "tweet" if "x.com/" in url else "trend_context",
                "trend": keyword,
                "trend_score": trend_score,
                "score": f"{round(float(trend_score), 2)} trend score",
                "stats": stats,
                "date": ctx.get("date", ""),
                "url": url,
                "summary": text,
                "mustTrySlug": slugify(title_seed),
            })

    # Sort by trend_score desc, then by date desc (newer first on tie). This
    # keeps the highest-signal items at the top of the inbox regardless of
    # fetch order, which is what the user expects to see first.
    items.sort(key=lambda it: (-float(it.get("trend_score") or 0), -(int(it.get("date", "1970-01-01").replace("-", "")) if it.get("date") else 0)))
    return items[:limit]


def scored_bookmarks_feed(limit: int = 500) -> list[dict]:
    """Return scored bookmarks from knowledge/_scored_bookmarks.json.
    Preserves all fields including media_urls, thumbnail, og_image, _og_image,
    classification, and score components for the UI image layer.
    Returns empty list if file missing (pipeline hasn't run yet).
    """
    if not SCORED_BOOKMARKS_JSON.exists():
        return []
    raw = read_json(SCORED_BOOKMARKS_JSON, [])
    items: list[dict] = []
    for item in raw:
        sc = item.get("score", {})
        cls = item.get("classification", {})
        items.append({
            "id": item.get("id", ""),
            "text": item.get("text", ""),
            "handle": item.get("handle", ""),
            "name": item.get("name", ""),
            "url": item.get("url", ""),
            "media_urls": item.get("media_urls") or [],
            "thumbnail": item.get("thumbnail") or item.get("_og_image") or item.get("og_image") or "",
            "classification": cls,
            "score": sc,
            "score_total": sc.get("total", 0),
            "relevance": sc.get("relevance", 0),
            "mac_fit": sc.get("mac_fit", 0),
            "engagement": sc.get("engagement", 0),
            "gh_stars": sc.get("gh_stars", 0),
            "trending_boost": sc.get("trending_boost", 0),
            "bucket": cls.get("bucket", "knowledge"),
            "bucket_confidence": cls.get("confidence", 0),
            "bucket_reasoning": cls.get("reasoning", ""),
        })
    items.sort(key=lambda x: -x["score_total"])
    return items[:limit]


def must_try_index() -> list[dict]:
    items = []
    for path in sorted(MUST_TRY.glob("*.md")):
        text = path.read_text(errors="replace")
        title_match = re.search(r"^title:\s*[\"']?(.*?)[\"']?\s*$", text, re.M)
        status_match = re.search(r"^status:\s*(.*?)\s*$", text, re.M)
        priority_match = re.search(r"^priority:\s*(.*?)\s*$", text, re.M)
        score_match = re.search(r"^score:\s*(.*?)\s*$", text, re.M)
        mac_fit_match = re.search(r"^mac_fit:\s*(.*?)\s*$", text, re.M)
        created_match = re.search(r"^created:\s*(.*?)\s*$", text, re.M)
        updated_match = re.search(r"^updated:\s*(.*?)\s*$", text, re.M)
        sources_match = re.search(r"^sources:\s*\[(.*?)\]\s*$", text, re.M)
        sources = ([s.strip().strip('"').strip("'") for s in sources_match.group(1).split(",") if s.strip()]
                   if sources_match else [])
        items.append({
            "slug": path.stem,
            "title": title_match.group(1) if title_match else path.stem,
            "status": status_match.group(1) if status_match else "unknown",
            "priority": priority_match.group(1) if priority_match else "unknown",
            "score": score_match.group(1) if score_match else "unknown",
            "mac_fit": mac_fit_match.group(1) if mac_fit_match else "unknown",
            "created": created_match.group(1) if created_match else "",
            "updated": updated_match.group(1) if updated_match else "",
            "sources": sources,
            "path": str(path.relative_to(XAI)),
            "artifacts": artifact_status(path.stem),
        })
    return items


def artifact_status(slug: str) -> dict:
    paths = {
        "prd": XAI / "docs" / "prds" / f"{slug}-PRD.md",
        "design": XAI / "docs" / "designs" / f"{slug}-DESIGN.md",
        "plan": XAI / "docs" / "planning" / f"{slug}-IMPL.md",
        "implementation": XAI / "implementation" / slug,
    }
    return {
        key: {
            "exists": path.exists(),
            "path": str(path.relative_to(XAI)),
        }
        for key, path in paths.items()
    }


def render_must_try_page(item: dict, slug: str) -> str:
    today = date.today().isoformat()
    title = item.get("title") or slug.replace("-", " ").title()
    url = item.get("url", "")
    source_id = tweet_id(url)
    source = f"tweet:{source_id}" if source_id else "owner:manual-curation"
    trend = item.get("trend", "owner-selected")
    summary = item.get("summary", "").strip()
    label = item.get("label", "")
    score = item.get("trend_score", 60)

    return f"""---
title: "{title}"
created: {today}
updated: {today}
type: experiment
bucket: must_try
tags: [must_try, ai, agents, tooling]
sources: [{source}]
confidence: medium
score: {score}
priority: P1
time_estimate: 2h
mac_fit: 80/100
status: backlog
---

# {title}

> Source: [{label or item.get('source', 'source')}]({url}) · owner-promoted {today}

## Verbatim Source

> {summary}

## Why

The owner selected this from the cockpit inbox because it appeared under the
`{trend}` trend and may improve the xAI research loop, agent/software workflow,
automation safety, or implementation quality.

## How

- [ ] Resolve the source URL and any linked project/repository.
- [ ] Identify the smallest useful local experiment.
- [ ] Draft PRD, design, and implementation plan before scaffold work.
- [ ] Keep generated shell execution disabled unless separately reviewed.

## Success Criteria

- [ ] Clear implementation target exists.
- [ ] PRD, design, and implementation plan are generated.
- [ ] Risk and resource fit are documented.
- [ ] Owner can decide whether to scaffold or skip.

## Status

- [x] Backlog (owner-promoted from cockpit)
- [ ] PRD drafted in `docs/prds/`
- [ ] Design drafted in `docs/designs/`
- [ ] Planning drafted in `docs/planning/`
- [ ] Implementation scaffold reviewed
- [ ] Executed

## Related Pages

- [[trends]]
- [[selection-policy]]
- [[agents]]
"""


def append_log(action: str, subject: str, bullets: list[str]):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [f"\n## [{stamp}] {action} | {subject}"]
    lines.extend(f"- {b}" for b in bullets)
    LOG.write_text(LOG.read_text() + "\n".join(lines) + "\n")


def promote_to_must_try(item: dict) -> dict:
    MUST_TRY.mkdir(exist_ok=True)
    slug = slugify(item.get("mustTrySlug") or item.get("title", "owner-selected-experiment"))
    path = MUST_TRY / f"{slug}.md"
    created = False
    if not path.exists():
        path.write_text(render_must_try_page(item, slug))
        created = True

    append_log("create" if created else "update", f"Owner promoted must_try candidate {slug}", [
        f"Source: {item.get('url', 'manual')}",
        f"Path: must_try/{slug}.md",
        "Promotion came from local cockpit owner action",
    ])

    update_index = SCRIPTS / "update_index.py"
    if update_index.exists():
        subprocess.run([sys.executable, str(update_index)], cwd=XAI, check=False)

    return {
        "ok": True,
        "created": created,
        "slug": slug,
        "path": f"must_try/{slug}.md",
    }


def prepare_docs(slug: str) -> dict:
    must_try_page = MUST_TRY / f"{slug}.md"
    if not must_try_page.exists():
        return {
            "ok": False,
            "slug": slug,
            "error": f"must_try page not found: must_try/{slug}.md",
        }

    auto_loop = SCRIPTS / "auto_loop.py"
    result = subprocess.run(
        [sys.executable, str(auto_loop), "--slug", slug, "--no-implement"],
        cwd=XAI,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=240,
        check=False,
    )
    artifacts = {
        "prd": f"docs/prds/{slug}-PRD.md",
        "design": f"docs/designs/{slug}-DESIGN.md",
        "plan": f"docs/planning/{slug}-IMPL.md",
    }
    artifact_paths = {name: XAI / rel for name, rel in artifacts.items()}
    artifacts_exist = all(path.exists() for path in artifact_paths.values())
    return {
        "ok": result.returncode == 0 and artifacts_exist,
        "slug": slug,
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
        "artifacts": artifacts,
        "artifacts_exist": artifacts_exist,
    }


def prepare_implementation(slug: str) -> dict:
    must_try_page = MUST_TRY / f"{slug}.md"
    if not must_try_page.exists():
        return {
            "ok": False,
            "slug": slug,
            "error": f"must_try page not found: must_try/{slug}.md",
        }

    auto_loop = SCRIPTS / "auto_loop.py"
    result = subprocess.run(
        [sys.executable, str(auto_loop), "--slug", slug],
        cwd=XAI,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
        check=False,
    )
    artifacts = artifact_status(slug)
    required = ["prd", "design", "plan", "implementation"]
    artifacts_exist = all(artifacts[name]["exists"] for name in required)
    return {
        "ok": result.returncode == 0 and artifacts_exist,
        "slug": slug,
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
        "artifacts": artifacts,
        "artifacts_exist": artifacts_exist,
        "shell_execution": "disabled",
    }


# ---------------------------------------------------------------------------
# Wikilink graph (powers the redesign Knowledge view) — cached by mtime sig.
# ---------------------------------------------------------------------------
_GRAPH_CACHE = {"sig": None, "data": None}


def _graph_signature() -> tuple:
    """Cheap (count, latest-mtime) fingerprint of the three content buckets."""
    latest = 0.0
    count = 0
    for bucket in ("knowledge", "implementation", "must_try"):
        d = XAI / bucket
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            if p.name.startswith("_"):
                continue
            count += 1
            mt = p.stat().st_mtime
            if mt > latest:
                latest = mt
    return (count, round(latest, 3))


def get_graph_data() -> dict:
    sig = _graph_signature()
    if _GRAPH_CACHE["sig"] == sig and _GRAPH_CACHE["data"] is not None:
        return _GRAPH_CACHE["data"]
    sys.path.insert(0, str(SCRIPTS))
    from build_graph import build_graph
    data = build_graph(XAI)
    _GRAPH_CACHE["sig"] = sig
    _GRAPH_CACHE["data"] = data
    return data


def _update_frontmatter_fields(text: str, updates: dict) -> str:
    """Set fields in the YAML frontmatter, replacing existing keys in place
    and appending new ones. Preserves the rest of the block and the body."""
    if not text.startswith("---"):
        block = "\n".join(f"{k}: {v}" for k, v in updates.items())
        return f"---\n{block}\n---\n\n{text}"
    end = text.find("\n---", 3)
    if end == -1:
        return text
    fm_block = text[3:end]   # leading "\n" included
    rest = text[end:]        # starts at "\n---"
    lines = fm_block.splitlines()
    seen = set()
    for i, line in enumerate(lines):
        m = re.match(r"^(\w+):\s*(.*)$", line)
        if m and m.group(1) in updates:
            key = m.group(1)
            lines[i] = f"{key}: {updates[key]}"
            seen.add(key)
    for k, v in updates.items():
        if k not in seen:
            lines.append(f"{k}: {v}")
    return "---" + "\n".join(lines) + rest


def approve_doc(slug: str, doc: str, decision: str) -> dict:
    """Owner approval of a must_try document. Bumps frontmatter, logs to
    log.md, refreshes the index. Never triggers implementation — approval
    only unlocks the existing Prepare-implementation action."""
    doc = (doc or "design").lower()
    if doc not in ("design", "plan", "prd"):
        return {"ok": False, "slug": slug, "error": f"invalid doc type: {doc}"}
    decision = (decision or "approved").lower()
    if decision not in ("approved", "reviewed"):
        return {"ok": False, "slug": slug, "error": f"invalid decision: {decision}"}
    page = MUST_TRY / f"{slug}.md"
    if not page.exists():
        return {"ok": False, "slug": slug, "error": f"must_try page not found: must_try/{slug}.md"}

    text = page.read_text(errors="replace")
    fm, _ = parse_frontmatter(text)

    def _as_list(v):
        if isinstance(v, list):
            return list(v)
        return [v] if v else []

    if decision == "approved":
        approved = _as_list(fm.get("approved_docs"))
        if doc not in approved:
            approved.append(doc)
        updates = {"approved_docs": "[" + ", ".join(approved) + "]", "status": "approved"}
        result_list = approved
    else:
        reviewed = _as_list(fm.get("reviewed_docs"))
        if doc not in reviewed:
            reviewed.append(doc)
        updates = {"reviewed_docs": "[" + ", ".join(reviewed) + "]"}
        result_list = reviewed

    page.write_text(_update_frontmatter_fields(text, updates))
    append_log(decision, f"Owner {decision} {doc} for must_try {slug}", [
        f"Doc: {doc}",
        f"Path: must_try/{slug}.md",
        f"Decision: {decision} (from cockpit document reader)",
        "No implementation triggered — approval only unlocks Prepare implementation.",
    ])
    update_index = SCRIPTS / "update_index.py"
    if update_index.exists():
        subprocess.run([sys.executable, str(update_index)], cwd=XAI, check=False)

    return {"ok": True, "slug": slug, "doc": doc, "decision": decision, "docs": result_list}


import threading

REFRESH_LOCK = threading.Lock()
REFRESHING = False

def run_background_check():
    global REFRESHING
    try:
        check_script = XAI / "scripts" / "check.py"
        subprocess.run([sys.executable, str(check_script)], cwd=XAI, check=False)
    finally:
        with REFRESH_LOCK:
            REFRESHING = False


# ── Owner-triggered pipeline run (daily_process) ──────────────────────────────
PIPELINE_LOCK = threading.Lock()
PIPELINE_STATE = {"running": False, "started": None, "finished": None,
                  "ok": None, "tail": ""}


def run_pipeline_job(count: int = 25, with_assess: bool = True):
    """Run the daily pipeline in the background (owner-triggered from the cockpit).
    Mirrors cron/run_daily.sh's daily_process call. LLM calls go through the
    Claude subscription. Captures a short output tail for the UI."""
    global PIPELINE_STATE
    try:
        cmd = [sys.executable, str(XAI / "scripts" / "daily_process.py"),
               "--count", str(count)]
        if with_assess:
            cmd.append("--with-assess")
        proc = subprocess.run(cmd, cwd=XAI, capture_output=True, text=True,
                              timeout=1800, check=False)
        tail = (proc.stdout or "")[-1500:] + (proc.stderr or "")[-1500:]
        with PIPELINE_LOCK:
            PIPELINE_STATE.update(ok=(proc.returncode == 0), tail=tail[-2000:])
    except Exception as e:
        with PIPELINE_LOCK:
            PIPELINE_STATE.update(ok=False, tail=f"error: {e}")
    finally:
        with PIPELINE_LOCK:
            PIPELINE_STATE["running"] = False
            PIPELINE_STATE["finished"] = datetime.now().isoformat(timespec="seconds")


# ── Owner-triggered single-item assessment (assess_source) ────────────────────
ASSESS_LOCK = threading.Lock()
ASSESS_STATE = {"running": False, "slug": None, "started": None,
                "finished": None, "ok": None, "error": ""}


def run_assess_job(slug: str, page_rel: str):
    """Assess one must_try page for project fit in the background, so the cockpit
    can show live progress (assess_source runs a headless Claude agent, ~2-3min)."""
    global ASSESS_STATE
    try:
        import importlib.util as _ilu
        spec = _ilu.spec_from_file_location("assess_source", SCRIPTS / "assess_source.py")
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        page_path = XAI / page_rel
        src = mod._load_page(page_path)
        if not src:
            with ASSESS_LOCK:
                ASSESS_STATE.update(ok=False, error=f"could not load {page_rel}")
            return
        mod.assess(src)
        with ASSESS_LOCK:
            ASSESS_STATE.update(ok=True, error="")
    except Exception as e:
        with ASSESS_LOCK:
            ASSESS_STATE.update(ok=False, error=str(e))
    finally:
        with ASSESS_LOCK:
            ASSESS_STATE["running"] = False
            ASSESS_STATE["finished"] = datetime.now().isoformat(timespec="seconds")


def check_git_dirty() -> bool:
    try:
        res = subprocess.run(["git", "status", "--porcelain"], cwd=XAI, capture_output=True, text=True, check=False)
        return len(res.stdout.strip()) > 0
    except Exception:
        return False


def run_data_health() -> dict:
    try:
        dh_script = XAI / "scripts" / "data_health.py"
        res = subprocess.run([sys.executable, str(dh_script), "--json"], cwd=XAI, capture_output=True, text=True, check=False)
        if res.returncode == 0:
            return json.loads(res.stdout)
    except Exception:
        pass
    return {"ok": False, "issues": {}}


def get_summary_data() -> dict:
    status_doc = XAI / "knowledge" / "_PROJECT_STATUS.md"
    tldr = ""
    current_state = ""
    if status_doc.exists():
        text = status_doc.read_text(errors="replace")
        tldr_match = re.search(r"## TLDR for the next agent\s*\n\n(.*?)(?=\n##|$)", text, re.S)
        if tldr_match:
            tldr = tldr_match.group(1).strip()
        # Extract the FIRST versioned entry's HEADER LINE only (e.g. "v<date> — <label>").
        # We deliberately do NOT include the body bullets — the LLM-context doc
        # holds commit-level detail, but the user-facing card wants a 1-line summary.
        # The full body is available to LLMs via _extract_common::context_block().
        state_match = re.search(
            r"## Current State \(versioned — newest first\)\s*\n(.*?)(?=\n##|$)",
            text, re.S,
        )
        if state_match:
            state_text = state_match.group(1).strip()
            first_block = re.split(r"\n(?=### )", state_text)[0]
            # Take only the first line (the "### v<date> — <label>" header) and
            # strip the leading "### " so the card shows plain text.
            header_line = first_block.splitlines()[0] if first_block else ""
            current_state = re.sub(r"^#{1,6}\s*", "", header_line).strip()

    k_pages = len([p for p in (XAI / "knowledge").glob("*.md") if not p.name.startswith("_")])
    i_pages = len([p for p in (XAI / "implementation").glob("*.md") if not p.name.startswith("_")])
    m_pages = len([p for p in (XAI / "must_try").glob("*.md") if not p.name.startswith("_")])

    cache_file = XAI / "knowledge" / "_check_cache.json"
    cache_data = read_json(cache_file, {})
    gate_ok = cache_data.get("ok", False)
    gate_status = "green" if gate_ok else "amber"
    
    soft_lint = cache_data.get("soft_lint", {})
    dh_issues = soft_lint.get("data_health_issues", 0)
    pending_links = soft_lint.get("pending_wikilinks", 0)
    low_confidence = soft_lint.get("low_confidence", 0)
    timestamp = cache_data.get("timestamp", "")

    next_target = "Confirm cockpit layout and density"
    target_priority = "P8"
    target_state = "preview"
    
    must_tries = must_try_index()
    backlog_or_ip = [m for m in must_tries if m.get("status") in ("backlog", "in_progress", "unknown")]
    if backlog_or_ip:
        def sort_key(mt):
            prio = mt.get("priority", "P3").upper()
            prio_val = 0 if prio == "P0" else (1 if prio == "P1" else (2 if prio == "P2" else 3))
            status_val = 0 if mt.get("status") == "in_progress" else 1
            score_val = -float(mt.get("score") or 0) if str(mt.get("score") or "").replace(".","").isdigit() else 0
            return (status_val, prio_val, score_val)
        backlog_or_ip.sort(key=sort_key)
        next_target = backlog_or_ip[0]["title"]
        target_priority = backlog_or_ip[0]["priority"]
        target_state = backlog_or_ip[0]["status"]

    is_dirty = check_git_dirty()

    readiness = 100
    if not gate_ok:
        readiness -= 15
    readiness -= min(25, dh_issues // 5)
    readiness -= min(15, pending_links // 100)
    readiness = max(10, readiness)

    total_pages = k_pages + i_pages + m_pages
    # Real data-funnel health (replaces the old static 80/60/25 fallback in the UI):
    #   ingested = bookmarks turned into vault pages
    #   assessed = pages with a type/project-fit verdict
    #   prepared = tasks with an adoption package ready
    n_bookmarks = len(read_json(SCORED_BOOKMARKS_JSON, []))
    assessments = read_json(XAI / "knowledge" / "_assessments.json", {})
    n_assessed = len(assessments) if isinstance(assessments, dict) else 0
    tasks = read_json(XAI / "tasks" / "_tasks.json", {})
    n_tasks = len(tasks) if isinstance(tasks, dict) else 0
    n_prepared = sum(1 for t in tasks.values() if t.get("prepared")) if isinstance(tasks, dict) else 0

    # "Latest" stat counters for the dashboard.
    _SYS_PAGES = {"leaderboard", "trends", "skips", "index"}
    def _newest(glob_dir, n=1):
        try:
            files = [p for p in (XAI / glob_dir).glob("*.md")
                     if not p.name.startswith("_") and p.stem not in _SYS_PAGES]
            files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return files[:n]
        except Exception:
            return []
    def _title_of(p):
        try:
            m = re.search(r"^title:\s*[\"']?(.*?)[\"']?\s*$", p.read_text(errors="replace"), re.M)
            return (m.group(1) if m else p.stem)[:70]
        except Exception:
            return p.stem
    latest_mt = _newest("must_try", 1)
    latest_any = sorted(
        [p for d in ("knowledge", "implementation", "must_try") for p in _newest(d, 1)],
        key=lambda p: p.stat().st_mtime, reverse=True)[:1]
    import time as _time
    def _age(p):
        try:
            days = (_time.time() - p.stat().st_mtime) / 86400
            return "today" if days < 1 else ("1d ago" if days < 2 else f"{int(days)}d ago")
        except Exception:
            return ""
    stats = {
        "latest_must_try": ({"title": _title_of(latest_mt[0]), "slug": latest_mt[0].stem,
                             "age": _age(latest_mt[0])} if latest_mt else None),
        "latest_added": ({"title": _title_of(latest_any[0]), "slug": latest_any[0].stem,
                          "bucket": latest_any[0].parent.name, "age": _age(latest_any[0])} if latest_any else None),
        "assessed_total": n_assessed,
        "prepared_total": n_prepared,
        "bookmarks_total": n_bookmarks,
    }

    # Last unattended pipeline run, straight from cron.log — the cockpit must
    # PROVE the pipeline ran (or say plainly that it didn't), not imply it.
    last_run = {"status": "unknown", "at": ""}
    cron_log = XAI / "cron" / "cron.log"
    if cron_log.exists():
        try:
            for line in reversed(cron_log.read_text(errors="ignore").splitlines()[-400:]):
                if "run_daily.sh done" in line:
                    last_run = {"status": "ok", "at": line[1:20]}
                    break
                if "FAILED" in line:
                    last_run = {"status": "failed", "at": line[1:20]}
                    break
        except Exception:
            pass

    return {
        "ok": True,
        "stats": stats,
        "tldr": tldr,
        "current_state": current_state,
        "last_run": last_run,
        "k_pages": k_pages,
        "i_pages": i_pages,
        "m_pages": m_pages,
        "total_pages": total_pages,
        "gate_status": gate_status,
        "gate_ok": gate_ok,
        "timestamp": timestamp,
        "dh_issues": dh_issues,
        "pending_links": pending_links,
        "low_confidence": low_confidence,
        "is_dirty": is_dirty,
        "readiness_score": readiness,
        "health": {
            "total_bookmarks": n_bookmarks,
            "ingested_today": total_pages,
            "total_pages": total_pages,
            "assessed": n_assessed,
            "total_tasks": n_tasks,
            "prepared": n_prepared,
        },
        "next_target": {
            "title": next_target,
            "priority": target_priority,
            "state": target_state,
        }
    }


def get_trends_data() -> dict:
    data = read_json(TRENDS_JSON, {"trends": []})
    trends_list = data.get("trends", [])
    
    skips_data = read_json(SKIPS_JSON, {"skips": []})
    skipped_slugs = {s.get("slug") for s in skips_data.get("skips", [])}

    rising = []
    fresh = []
    durable = []
    skipped = []

    wiki_pages = [p.stem for p in (XAI / "knowledge").glob("*.md")]
    
    for trend in trends_list:
        kw = trend.get("keyword", "")
        if not kw:
            continue
        
        score = trend.get("trend_score", 0)
        first_seen = trend.get("first_seen", "")
        last_seen = trend.get("last_seen", "")
        stats = trend.get("stats", {})
        total_mentions = stats.get("total_mentions", 0)
        kw_slug = slugify(kw)
        
        item = {
            "keyword": kw,
            "score": score,
            "total_mentions": total_mentions,
            "stats": stats,
            "relevance": trend.get("relevance", "High source fit"),
            "source_mix": stats,
            "related_pages": trend.get("related_pages", []),
            "first_seen": first_seen,
            "last_seen": last_seen,
        }
        
        if kw_slug in skipped_slugs or kw in skipped_slugs:
            skipped.append(item)
        elif kw_slug in wiki_pages or kw in wiki_pages or len(trend.get("related_pages", [])) > 2:
            durable.append(item)
        elif first_seen == last_seen or (last_seen >= "2026-06-04" and first_seen >= "2026-06-03" and total_mentions < 15):
            fresh.append(item)
        else:
            rising.append(item)

    rising.sort(key=lambda x: x["score"], reverse=True)
    fresh.sort(key=lambda x: x["score"], reverse=True)
    durable.sort(key=lambda x: x["score"], reverse=True)
    skipped.sort(key=lambda x: x["score"], reverse=True)

    return {
        "ok": True,
        "columns": {
            "rising": rising,
            "fresh": fresh,
            "durable": durable,
            "skipped": skipped
        }
    }


def get_experiments_data() -> dict:
    must_tries = must_try_index()
    skips_data = read_json(SKIPS_JSON, {"skips": []})
    benchmarks_data = read_json(BENCHMARKS_JSON, {"records": []})

    candidates = []
    ready = []
    needs_bench = []
    skipped_valuable = []
    completed = []

    for skip in skips_data.get("skips", []):
        skipped_valuable.append({
            "slug": skip.get("slug"),
            "title": skip.get("title"),
            "fit": "Low",
            "risk": "Low",
            "score": skip.get("adaptive_score", 0),
            "reason": skip.get("suggested_next_action", "Skipped"),
            "type": "skip",
        })

    for bench in benchmarks_data.get("records", []):
        if bench.get("verification_result") != "not_run" or bench.get("skip_recorded"):
            completed.append({
                "slug": bench.get("slug"),
                "title": bench.get("title"),
                "fit": "High",
                "risk": "Low",
                "score": bench.get("score", 0),
                "type": "benchmark",
                "result": bench.get("verification_result"),
                "reason": bench.get("skip_reason") or "Completed",
            })

    for mt in must_tries:
        status = mt.get("status", "").lower()
        item = {
            "slug": mt.get("slug"),
            "title": mt.get("title"),
            "fit": "High",
            "risk": "Medium",
            "score": mt.get("score"),
            "type": "must_try",
            "status": status,
            "priority": mt.get("priority"),
            "mac_fit": mt.get("mac_fit"),
            "path": mt.get("path"),
        }
        
        art = mt.get("artifacts", {})
        has_docs = art.get("prd", {}).get("exists") and art.get("design", {}).get("exists")
        has_scaffold = art.get("implementation", {}).get("exists")
        
        if has_scaffold:
            bench_match = next((b for b in benchmarks_data.get("records", []) if b.get("slug") == mt.get("slug")), None)
            if bench_match and bench_match.get("verification_result") == "not_run" and not bench_match.get("skip_recorded"):
                needs_bench.append(item)
            else:
                completed.append(item)
        elif has_docs:
            ready.append(item)
        else:
            candidates.append(item)

    return {
        "ok": True,
        "columns": {
            "candidate": candidates,
            "ready": ready,
            "needs_bench": needs_bench,
            "skipped": skipped_valuable,
            "completed": completed
        }
    }


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm_text = text[3:end]
    body = text[end + 4:].lstrip()
    fm = {}
    for line in fm_text.splitlines():
        if not line.strip():
            continue
        m = re.match(r"^(\w+):\s*(.*)$", line.strip())
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1]
            if not inner.strip():
                fm[key] = []
            else:
                fm[key] = [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()]
        else:
            fm[key] = val.strip('"').strip("'")
    return fm, body


def search_vault(query: str, bucket: str = None, status: str = None) -> list[dict]:
    query_clean = query.lower().strip() if query else ""
    results = []
    
    for sub in ["knowledge", "implementation", "must_try"]:
        d = XAI / sub
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            if p.name.startswith("_"):
                continue
            try:
                text = p.read_text(errors="replace")
                fm, body = parse_frontmatter(text)
                
                title = fm.get("title") or p.stem
                tags = fm.get("tags", [])
                if isinstance(tags, str):
                    tags = [t.strip() for t in tags.strip("[]").split(",")]
                
                matches = False
                if not query_clean:
                    matches = True
                else:
                    if (query_clean in title.lower() or 
                        query_clean in p.name.lower() or
                        any(query_clean in t.lower() for t in tags) or
                        query_clean in body.lower()):
                        matches = True
                
                if bucket and fm.get("bucket") != bucket:
                    matches = False
                if status and fm.get("status") != status:
                    matches = False
                    
                if matches:
                    results.append({
                        "slug": p.stem,
                        "title": title,
                        "bucket": fm.get("bucket", sub),
                        "tags": tags,
                        "confidence": fm.get("confidence", "medium"),
                        "status": fm.get("status", "draft"),
                        "path": str(p.relative_to(XAI)),
                        "snippet": body[:120].strip().replace("\n", " ") + "...",
                    })
            except Exception:
                pass
    return results


def parse_logs(limit: int = 30) -> list[dict]:
    if not LOG.exists():
        return []
    
    text = LOG.read_text(errors="replace")
    entries = re.split(r"\n(?=## \[)", text)
    results = []
    for entry in entries:
        entry = entry.strip()
        if not entry.startswith("## ["):
            continue
        lines = entry.splitlines()
        header = lines[0]
        m = re.match(r"^##\s*\[(.*?)\]\s*(\w+)\s*\|\s*(.*)$", header)
        if m:
            ts = m.group(1)
            action = m.group(2)
            subject = m.group(3)
            bullets = []
            for line in lines[1:]:
                line_strip = line.strip()
                if line_strip.startswith("-"):
                    bullets.append(line_strip[1:].strip())
            
            results.append({
                "timestamp": ts,
                "action": action,
                "subject": subject,
                "bullets": bullets,
            })
            if len(results) >= limit:
                break
    return results


def get_designs_metadata() -> list[dict]:
    designs = []
    
    cockpit_path = XAI / "docs" / "designs" / "read-only-local-research-cockpit-DESIGN.md"
    if cockpit_path.exists():
        text = cockpit_path.read_text(errors="replace")
        fm, body = parse_frontmatter(text)
        designs.append({
            "key": "cockpit-design",
            "title": fm.get("title", "Read-only cockpit"),
            "meta": "docs/designs · draft · implementation",
            "path": "docs/designs/read-only-local-research-cockpit-DESIGN.md",
            "summary": "Local read-only cockpit for Today, Trends, Experiments, Health, and an Evidence Rail...",
            "points": ["Top status strip", "Evidence rail", "Local file readers", "Screenshot verification"]
        })
        
    insp_dir = XAI / "docs" / "design-inspiration"
    if insp_dir.exists():
        for p in sorted(insp_dir.glob("*.md")):
            if p.name == "README.md":
                continue
            text = p.read_text(errors="replace")
            fm, body = parse_frontmatter(text)
            
            key = p.stem
            if "-" in key:
                key = key.split("-", 1)[1]
            
            summary = ""
            first_p = re.search(r"\n\n([^#\n]+)", body)
            if first_p:
                summary = first_p.group(1).strip()
            
            points = re.findall(r"## Slide \d+:\s*(.*)", body)
            if not points:
                points = [fm.get("title", p.stem)]
            
            designs.append({
                "key": p.stem,
                "title": fm.get("title", p.stem),
                "meta": f"inspiration deck · {p.stem.replace('-', ' ').title()}",
                "path": str(p.relative_to(XAI)),
                "summary": summary[:200],
                "points": points[:4]
            })
            
    return designs


class CockpitHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(XAI), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def write_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK):
        body = json.dumps(payload, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length))

    def do_GET(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        
        from urllib.parse import parse_qs
        params = parse_qs(parsed_url.query)

        if path == "/" or path == "/index.html":
            # Serve the cockpit at the tailnet root (no /ui-redesign/ in the URL).
            # Assets are relative (styles.css, app.js) so a <base> makes them
            # resolve under /ui-redesign/; API calls use absolute /api/... paths
            # and are unaffected by <base>.
            index_html = (XAI / "ui-redesign" / "index.html").read_text(encoding="utf-8")
            if "<base" not in index_html:
                index_html = index_html.replace(
                    "<head>", '<head>\n    <base href="/ui-redesign/">', 1
                )
            body = index_html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/user-state":
            state_path = Path(os.environ.get("XAI_STATE") or (Path(__file__).resolve().parents[1] / ".xai_user_state.json"))
            if state_path.exists():
                try:
                    state = json.loads(state_path.read_text())
                    fresh = False
                    import sys
                    scripts_dir = str(XAI / "scripts")
                    if scripts_dir not in sys.path:
                        sys.path.append(scripts_dir)
                    try:
                        import morning_state
                        fresh = morning_state.is_fresh(state)
                    except Exception:
                        if "updated_at" in state:
                            try:
                                ts = datetime.fromisoformat(state["updated_at"].rstrip("Z"))
                                age_h = (datetime.utcnow() - ts).total_seconds() / 3600
                                fresh = age_h < 18.0
                            except ValueError:
                                pass
                    return self.write_json({
                        "ok": True,
                        "state": state,
                        "fresh": fresh
                    })
                except Exception as e:
                    return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return self.write_json({"ok": True, "state": {}, "fresh": False})

        if path == "/api/inbox":
            return self.write_json({
                "ok": True,
                "items": trend_inbox(),
                "must_try": must_try_index(),
            })
        if path == "/api/bookmarks":
            return self.write_json({
                "ok": True,
                "items": scored_bookmarks_feed(),
            })
        if path == "/api/must-try":
            return self.write_json({
                "ok": True,
                "items": must_try_index(),
            })
        if path == "/api/summary":
            return self.write_json(get_summary_data())
        if path == "/api/run-status":
            with PIPELINE_LOCK:
                return self.write_json({"ok": True, **PIPELINE_STATE})
        if path == "/api/assess-status":
            with ASSESS_LOCK:
                return self.write_json({"ok": True, **ASSESS_STATE})
        if path == "/api/trends":
            return self.write_json(get_trends_data())
        if path == "/api/experiments":
            return self.write_json(get_experiments_data())
        if path == "/api/health":
            dh_data = run_data_health()
            cache_file = XAI / "knowledge" / "_check_cache.json"
            cache_data = read_json(cache_file, {})
            global REFRESHING
            return self.write_json({
                "ok": True,
                "data_health": dh_data,
                "check_cache": cache_data,
                "refreshing": REFRESHING,
            })
        if path == "/api/wiki/search":
            q = params.get("q", [""])[0]
            bucket = params.get("bucket", [None])[0]
            status = params.get("status", [None])[0]
            return self.write_json({
                "ok": True,
                "results": search_vault(q, bucket, status),
            })
        if path == "/api/activity":
            return self.write_json({
                "ok": True,
                "activity": parse_logs(),
            })
        if path == "/api/file":
            rel_path = params.get("path", [""])[0].strip()
            if not rel_path:
                return self.write_json({"ok": False, "error": "missing path parameter"}, HTTPStatus.BAD_REQUEST)
            # Security boundary containment check
            abs_path = (XAI / rel_path).resolve()
            if not str(abs_path).startswith(str(XAI.resolve())):
                return self.write_json({"ok": False, "error": "access denied: directory traversal blocked"}, HTTPStatus.FORBIDDEN)
            if not abs_path.exists() or not abs_path.is_file():
                return self.write_json({"ok": False, "error": f"file not found: {rel_path}"}, HTTPStatus.NOT_FOUND)
            try:
                text = abs_path.read_text(errors="replace")
                return self.write_json({"ok": True, "path": rel_path, "content": text})
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
        if path == "/api/designs":
            return self.write_json({
                "ok": True,
                "designs": get_designs_metadata(),
            })
        if path == "/api/graph":
            return self.write_json(get_graph_data())
        if path == "/api/quiz":
            rel_path = params.get("path", [""])[0].strip()
            if not rel_path:
                return self.write_json({"ok": False, "error": "missing path parameter"}, HTTPStatus.BAD_REQUEST)
            # Security boundary containment check (same as /api/file)
            abs_path = (XAI / rel_path).resolve()
            if not str(abs_path).startswith(str(XAI.resolve())):
                return self.write_json({"ok": False, "error": "access denied: directory traversal blocked"}, HTTPStatus.FORBIDDEN)
            if not abs_path.exists() or not abs_path.is_file():
                return self.write_json({"ok": False, "error": f"file not found: {rel_path}"}, HTTPStatus.NOT_FOUND)
            slug = abs_path.stem
            quiz_path = XAI / "knowledge" / "_quizzes" / f"{slug}.json"
            fail_marker = XAI / "knowledge" / "_quizzes" / f"{slug}.FAILED"
            if not quiz_path.exists():
                return self.write_json({
                    "ok": False,
                    "error": "no quiz cached for this page",
                    "slug": slug,
                    "failed": fail_marker.exists(),
                    "hint": "run: python3 scripts/extract_quiz.py --page " + rel_path,
                }, HTTPStatus.NOT_FOUND)
            try:
                quiz = json.loads(quiz_path.read_text())
                return self.write_json({"ok": True, "quiz": quiz, "slug": slug})
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        if path == "/api/projects":
            try:
                import sys as _sys
                _sys.path.insert(0, str(SCRIPTS))
                from scan_projects import load_registry
                reg = load_registry()
                projects = reg.get("projects") or {}
                # Sort by last_active descending (empty string sorts last)
                items = sorted(
                    projects.values(),
                    key=lambda p: p.get("last_active") or "",
                    reverse=True,
                )
                return self.write_json({"ok": True, "projects": items})
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        if path == "/api/tasks":
            try:
                tasks_json = XAI / "tasks" / "_tasks.json"
                tasks_dir = XAI / "tasks"
                raw = read_json(tasks_json, {})
                enriched = []
                for task_key, entry in raw.items():
                    item = dict(entry)
                    item["slug"] = task_key
                    item["path"] = f"tasks/{task_key}.md"
                    # Enrich from the task's .md frontmatter if it exists
                    md_path = tasks_dir / f"{task_key}.md"
                    if md_path.exists():
                        try:
                            fm, body = parse_frontmatter(md_path.read_text(errors="replace"))
                            for field in ("title", "type", "subtype", "top_intervention",
                                         "owner_relevance", "source_url", "target_projects"):
                                if field in fm:
                                    item[field] = fm[field]
                            # Extract the recommended line from the body (first blockquote)
                            rec_m = re.search(r">\s*\*\*Recommended:\*\*\s*(.+)", body)
                            if rec_m:
                                item["recommended"] = rec_m.group(1).strip()
                            # Extract per-project fits from the Fits table
                            fits = []
                            for row in re.finditer(
                                r"\|\s*\[\[([^\]]+)\]\]\s*\|\s*(\d+)\s*\|\s*`([^`]+)`\s*\|\s*(\w+)\s*\|\s*([^|]+)\|",
                                body
                            ):
                                fits.append({
                                    "project": row.group(1),
                                    "fit_score": int(row.group(2)),
                                    "intervention": row.group(3),
                                    "effort": row.group(4),
                                    "why": row.group(5).strip(),
                                })
                            if fits:
                                item["fits"] = fits
                        except Exception:
                            pass
                    enriched.append(item)
                # Sort by owner_relevance descending (treat missing as 0)
                enriched.sort(key=lambda x: int(x.get("owner_relevance") or 0), reverse=True)
                return self.write_json({"ok": True, "tasks": enriched})
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        if path == "/api/assessments":
            try:
                assessments_path = XAI / "knowledge" / "_assessments.json"
                data = read_json(assessments_path, {})
                return self.write_json({"ok": True, "assessments": data})
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        if path == "/api/checkin":
            # Daily questionnaire: today's questions + answered state + durable
            # history (checkins/_checkins.json — survives restarts/sessions).
            try:
                ck = _load_script("checkin")
                today = date.today().isoformat()
                hist = ck.history(30)
                answered = next((h for h in hist if h["date"] == today), None)
                return self.write_json({
                    "ok": True,
                    "date": today,
                    "questions": ck.generate_questions(),
                    "answered": answered,
                    "history": hist,
                    "streak": ck.streak(),
                    "latest_digest": ck.latest_digest(),
                })
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        if path == "/api/rerank":
            # Cached "top picks for you now" (tasks/_rerank.json). POST regenerates.
            return self.write_json({"ok": True, "rerank": read_json(XAI / "tasks" / "_rerank.json", None)})

        if path == "/api/master-prompt":
            # One copy-paste prompt for Claude Code bundling all generated docs.
            raw_slug = params.get("slug", [""])[0].strip()
            project = params.get("project", [""])[0].strip() or None
            if not raw_slug:
                return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
            try:
                mp = _load_script("master_prompt")
                return self.write_json(mp.build(raw_slug, project))
            except Exception as e:
                return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = self.read_body()
            if path == "/api/must-try":
                return self.write_json(promote_to_must_try(payload.get("item", payload)))
            if path == "/api/prepare-docs":
                raw_slug = str(payload.get("slug", "")).strip()
                if not raw_slug:
                    return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
                slug = slugify(raw_slug)
                return self.write_json(prepare_docs(slug))
            if path == "/api/prepare-implementation":
                raw_slug = str(payload.get("slug", "")).strip()
                if not raw_slug:
                    return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
                slug = slugify(raw_slug)
                return self.write_json(prepare_implementation(slug))
            if path == "/api/prepare-task":
                raw_slug = str(payload.get("slug", "")).strip()
                if not raw_slug:
                    return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
                override_project = str(payload.get("project", "")).strip() or None
                try:
                    import importlib.util as _ilu
                    _pt_spec = _ilu.spec_from_file_location("prepare_task", SCRIPTS / "prepare_task.py")
                    _pt_mod = _ilu.module_from_spec(_pt_spec)
                    _pt_spec.loader.exec_module(_pt_mod)
                    return self.write_json(_pt_mod.prepare(raw_slug, override_project))
                except Exception as _e:
                    return self.write_json({"ok": False, "error": str(_e)})
            if path == "/api/launch-project":
                # Greenfield launcher: must_try slug → real ~/projects/<slug>/ folder.
                # Owner-triggered, prep-only (no autonomous shell, no auto-execute).
                raw_slug = str(payload.get("slug", "")).strip()
                if not raw_slug:
                    return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
                slug = slugify(raw_slug)
                try:
                    import importlib.util as _ilu
                    _lp_spec = _ilu.spec_from_file_location("launch_project", SCRIPTS / "launch_project.py")
                    _lp_mod = _ilu.module_from_spec(_lp_spec)
                    _lp_spec.loader.exec_module(_lp_mod)
                    return self.write_json(_lp_mod.launch(slug))
                except Exception as _e:
                    return self.write_json({"ok": False, "error": str(_e)})
            if path == "/api/task-feedback":
                # Phase 5: record owner outcome on a task → assessments learn.
                raw_slug = str(payload.get("slug", "")).strip()
                outcome = str(payload.get("outcome", "")).strip()
                if not raw_slug or not outcome:
                    return self.write_json({"ok": False, "error": "missing slug or outcome"}, HTTPStatus.BAD_REQUEST)
                note = str(payload.get("note", "")).strip() or None
                project = str(payload.get("project", "")).strip() or None
                try:
                    import importlib.util as _ilu
                    _rf_spec = _ilu.spec_from_file_location("record_feedback", SCRIPTS / "record_feedback.py")
                    _rf_mod = _ilu.module_from_spec(_rf_spec)
                    _rf_spec.loader.exec_module(_rf_mod)
                    return self.write_json(_rf_mod.record(raw_slug, outcome, note, project))
                except Exception as _e:
                    return self.write_json({"ok": False, "error": str(_e)})
            if path == "/api/approve":
                raw_slug = str(payload.get("slug", "")).strip()
                if not raw_slug:
                    return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
                slug = slugify(raw_slug)
                doc = str(payload.get("doc", "design")).strip()
                decision = str(payload.get("decision", "approved")).strip()
                return self.write_json(approve_doc(slug, doc, decision))
            if path == "/api/health/refresh":
                global REFRESHING
                with REFRESH_LOCK:
                    if REFRESHING:
                        return self.write_json({"ok": True, "status": "already running"})
                    REFRESHING = True
                t = threading.Thread(target=run_background_check)
                t.daemon = True
                t.start()
                return self.write_json({"ok": True, "status": "started"})
            if path == "/api/run-pipeline":
                # Owner-triggered end-to-end daily pipeline run (background thread).
                with PIPELINE_LOCK:
                    if PIPELINE_STATE["running"]:
                        return self.write_json({"ok": True, "status": "already running"})
                    PIPELINE_STATE.update(running=True, started=datetime.now().isoformat(timespec="seconds"),
                                          finished=None, ok=None, tail="")
                count = int(payload.get("count", 25)) if isinstance(payload, dict) else 25
                t = threading.Thread(target=run_pipeline_job, kwargs={"count": count})
                t.daemon = True
                t.start()
                return self.write_json({"ok": True, "status": "started"})
            if path == "/api/assess":
                # Owner-triggered single-item project-fit assessment (background).
                raw_slug = str(payload.get("slug", "")).strip()
                if not raw_slug:
                    return self.write_json({"ok": False, "error": "missing slug"}, HTTPStatus.BAD_REQUEST)
                slug = slugify(raw_slug)
                page_rel = f"must_try/{slug}.md"
                if not (XAI / page_rel).exists():
                    page_rel = f"knowledge/{slug}.md"
                if not (XAI / page_rel).exists():
                    return self.write_json({"ok": False, "error": f"page not found for {slug}"}, HTTPStatus.NOT_FOUND)
                with ASSESS_LOCK:
                    if ASSESS_STATE["running"]:
                        return self.write_json({"ok": True, "status": "already running", "slug": ASSESS_STATE["slug"]})
                    ASSESS_STATE.update(running=True, slug=slug,
                                        started=datetime.now().isoformat(timespec="seconds"),
                                        finished=None, ok=None, error="")
                t = threading.Thread(target=run_assess_job, kwargs={"slug": slug, "page_rel": page_rel})
                t.daemon = True
                t.start()
                return self.write_json({"ok": True, "status": "started", "slug": slug})
            if path == "/api/quiz/grade":
                # Grade a free-text answer against the quiz's rubric. Uses the
                # fast tier (M3) — see tools/model_routing.md for tier rationale.
                required = ("question", "rubric", "model_answer", "learner_answer")
                missing = [k for k in required if not payload.get(k)]
                if missing:
                    return self.write_json(
                        {"ok": False, "error": f"missing fields: {missing}"},
                        HTTPStatus.BAD_REQUEST,
                    )
                try:
                    # Lazy import: keeps the OpenRouter dep off the import path
                    # for the rest of the cockpit when no quiz call is made.
                    sys.path.insert(0, str(SCRIPTS))
                    from extract_quiz import grade_free_text
                    result = grade_free_text(
                        question=str(payload["question"]),
                        rubric=str(payload["rubric"]),
                        model_answer=str(payload["model_answer"]),
                        learner_answer=str(payload["learner_answer"]),
                    )
                except Exception as e:
                    return self.write_json(
                        {"ok": False, "error": f"grader failed: {e}"},
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                if result is None:
                    return self.write_json(
                        {"ok": False, "error": "grader returned no verdict"},
                        HTTPStatus.SERVICE_UNAVAILABLE,
                    )
                return self.write_json({"ok": True, "result": result})
            if path == "/api/quiz/generate":
                # On-demand quiz generation when the cache misses. Runs the
                # 3-stage extract_quiz pipeline synchronously (1-2 min typical
                # on Opus) and writes the result to knowledge/_quizzes/<slug>.json.
                # Caller (the Quiz me button in ui-preview/app.js) can poll
                # /api/quiz?path=... after this returns to fetch the result.
                rel_path = (payload.get("path") or "").strip()
                if not rel_path:
                    return self.write_json(
                        {"ok": False, "error": "missing path field"},
                        HTTPStatus.BAD_REQUEST,
                    )
                # Security boundary check (same as /api/file)
                abs_path = (XAI / rel_path).resolve()
                if not str(abs_path).startswith(str(XAI.resolve())):
                    return self.write_json(
                        {"ok": False, "error": "access denied: directory traversal blocked"},
                        HTTPStatus.FORBIDDEN,
                    )
                if not abs_path.exists() or not abs_path.is_file():
                    return self.write_json(
                        {"ok": False, "error": f"file not found: {rel_path}"},
                        HTTPStatus.NOT_FOUND,
                    )
                try:
                    sys.path.insert(0, str(SCRIPTS))
                    from extract_quiz import generate_quiz
                    force = bool(payload.get("force", False))
                    quiz = generate_quiz(abs_path, force=force)
                    if quiz is None:
                        return self.write_json(
                            {"ok": False, "error": "quiz generation failed (check caps, source page, or .FAILED marker)"},
                            HTTPStatus.INTERNAL_SERVER_ERROR,
                        )
                    return self.write_json({"ok": True, "quiz": quiz, "slug": abs_path.stem})
                except Exception as e:
                    return self.write_json(
                        {"ok": False, "error": f"quiz generation raised: {e}"},
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
            if path == "/api/checkin":
                # Record today's questionnaire answers (durable: disk ledger +
                # user-state / project-memory / feedback bridges).
                answers = payload.get("answers")
                if not isinstance(answers, list):
                    return self.write_json({"ok": False, "error": "missing answers list"}, HTTPStatus.BAD_REQUEST)
                try:
                    ck = _load_script("checkin")
                    return self.write_json(ck.record(answers))
                except Exception as e:
                    return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            if path == "/api/assign-fit":
                # Owner pins a bookmark to a project the assessment missed —
                # adds an owner-assigned fit so Adopt/package/master-prompt
                # work for that project, and records the override in project
                # memory (learning signal).
                raw_slug = str(payload.get("slug", "")).strip()
                project = str(payload.get("project", "")).strip()
                if not raw_slug or not project:
                    return self.write_json({"ok": False, "error": "missing slug or project"}, HTTPStatus.BAD_REQUEST)
                try:
                    af = _load_script("assign_fit")
                    return self.write_json(af.assign(
                        raw_slug, project,
                        intervention=str(payload.get("intervention", "upgrade-component")).strip(),
                        note=str(payload.get("note", "")).strip()))
                except Exception as e:
                    return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            if path == "/api/rerank":
                # Re-rank the open backlog against the freshest owner state.
                # One fast-tier call (~10-30s); falls back to local scoring.
                try:
                    rb = _load_script("rerank_backlog")
                    return self.write_json(rb.rerank(top=int(payload.get("top", 5))))
                except Exception as e:
                    return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            if path == "/api/checkin/digest":
                # Generate (or fetch cached) weekly digest. Synchronous: one
                # balanced-tier call, ~20-60s — the UI shows the op banner.
                try:
                    wd = _load_script("weekly_digest")
                    return self.write_json(wd.build(force=bool(payload.get("force"))))
                except Exception as e:
                    return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            if path == "/api/projects/update":
                name = str(payload.get("name") or "").strip()
                if not name:
                    return self.write_json({"ok": False, "error": "missing name"}, HTTPStatus.BAD_REQUEST)
                try:
                    sys.path.insert(0, str(SCRIPTS))
                    from scan_projects import load_registry, REGISTRY_PATH, PROJECTS_DIR
                    reg = load_registry()
                    projects = reg.get("projects") or {}
                    if name not in projects:
                        return self.write_json({"ok": False, "error": f"project not found: {name}"}, HTTPStatus.NOT_FOUND)
                    proj = projects[name]
                    # Apply owner edits
                    if "purpose" in payload:
                        proj["purpose"] = str(payload["purpose"]).strip()
                    if "current_needs" in payload:
                        cn = payload["current_needs"]
                        proj["current_needs"] = list(cn) if isinstance(cn, list) else [str(cn)]
                    proj["owner_edited"] = True
                    reg["projects"] = projects
                    from datetime import datetime as _dt
                    reg["updated"] = _dt.now().isoformat()
                    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
                    REGISTRY_PATH.write_text(json.dumps(reg, indent=2))
                    return self.write_json({"ok": True, "project": proj})
                except Exception as e:
                    return self.write_json({"ok": False, "error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return self.write_json({"ok": False, "error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            return self.write_json({"ok": False, "error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)


def main():
    host = "127.0.0.1"
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5179
    server = ThreadingHTTPServer((host, port), CockpitHandler)
    print(f"xAI cockpit running at http://{host}:{port}/")
    server.serve_forever()


if __name__ == "__main__":
    main()
