#!/usr/bin/env python3
"""
push_digest.py — push the morning digest to the owner's Telegram.

The delivery layer the pipeline never had: after daily_process.py succeeds,
send ONE message — top N fresh assessments, each with a hook line, the
owner_relevance sentence ("why this matters to YOUR projects"), and the source
link — plus a one-line system pulse. 2-minute phone read; no cockpit required.

Zero LLM calls (local heuristics tier, AGENTS.md §3). Reads:
  knowledge/_assessments.json   (newest verdicts: summary, owner_relevance, fits)
  must_try/<slug>.md / knowledge/<slug>.md  (frontmatter source URL, best-effort)
  cron/cron.log                 (pipeline pulse)

Usage:
  python3 scripts/push_digest.py            # send to Telegram
  python3 scripts/push_digest.py --dry-run  # print to stdout, no send
  python3 scripts/push_digest.py --top 5
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

XAI = Path(__file__).resolve().parent.parent
ASSESSMENTS = XAI / "knowledge" / "_assessments.json"
CRON_LOG = XAI / "cron" / "cron.log"
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))

TELEGRAM_LIMIT = 4096


def _load_env() -> None:
    """Defensive KEY=VALUE loader for ~/.hermes/.env (same rules as llm_router)."""
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text().splitlines():
        if not line or line.startswith("#") or line.startswith("export"):
            continue
        if re.match(r'^[A-Za-z_][A-Za-z0-9_]*=[^`$\\"]*$', line):
            key, _, val = line.partition("=")
            os.environ.setdefault(key, val)


def _source_url(slug: str) -> str | None:
    """Best-effort: first http(s) link in the note's frontmatter sources."""
    for bucket in ("must_try", "knowledge", "implementation"):
        page = XAI / bucket / f"{slug}.md"
        if not page.exists():
            continue
        head = page.read_text(errors="ignore")[:2000]
        m = re.search(r"https?://[^\s\]\)\"',]+", head)
        if m:
            return m.group(0)
    return None


def _pulse() -> str:
    """One-line pipeline status from the tail of cron.log."""
    if not CRON_LOG.exists():
        return "pulse: no cron log"
    tail = CRON_LOG.read_text(errors="ignore").splitlines()[-400:]
    status, when = "unknown", ""
    for line in reversed(tail):
        if "run_daily.sh done" in line:
            status = "OK"
            when = line[1:20]
            break
        if "FAILED" in line:
            status = "FAILED — see cron.log"
            when = line[1:20]
            break
    return f"pipeline {status} ({when})" if when else f"pipeline {status}"


def _delivery_streak(window: int = 7) -> str:
    """'delivered N of last 7 days' from Step 1d OK markers in cron.log.
    Days the Mac was asleep count against the window, not as failures."""
    if not CRON_LOG.exists():
        return ""
    days: set[str] = set()
    for line in CRON_LOG.read_text(errors="ignore").splitlines()[-4000:]:
        if "Step 1d: OK" in line and len(line) > 12:
            days.add(line[1:11])  # YYYY-MM-DD
    recent = sorted(days)[-window:]
    return f"delivered {len(recent)} of last {window} days" if recent else ""


def _cockpit_url() -> str | None:
    """Owner's tailnet cockpit URL: env override, else live MagicDNS lookup."""
    if os.environ.get("XAI_COCKPIT_URL"):
        return os.environ["XAI_COCKPIT_URL"]
    ts = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    try:
        import subprocess
        out = subprocess.run([ts, "status", "--json"], capture_output=True,
                             text=True, timeout=5)
        dns = (json.loads(out.stdout).get("Self") or {}).get("DNSName", "")
        if dns:
            return f"https://{dns.rstrip('.')}/"
    except Exception:
        pass
    return None


def _bar(relevance) -> str:
    """▰▰▰▰▱ five-block relevance bar for a 0-100 score."""
    if not isinstance(relevance, (int, float)):
        return ""
    filled = max(0, min(5, round(relevance / 20)))
    return "▰" * filled + "▱" * (5 - filled)


def build_digest(top: int) -> str:
    data = json.loads(ASSESSMENTS.read_text()) if ASSESSMENTS.exists() else {}
    # Newest 3× window, then rank by owner_relevance so the digest leads with
    # what matters to the owner, not merely what arrived last.
    # Exclude items the owner already ruled on (adopted/skipped/…) — the
    # digest pitches OPEN decisions, it never re-litigates recorded verdicts.
    undecided = {k: v for k, v in data.items() if not v.get("feedback")}
    newest = sorted(
        undecided.items(),
        key=lambda kv: kv[1].get("assessed_at", ""),
        reverse=True,
    )[:top * 3]
    entries = sorted(
        newest,
        key=lambda kv: (kv[1].get("verdict") or {}).get("owner_relevance", 0)
        if isinstance((kv[1].get("verdict") or {}).get("owner_relevance"), (int, float))
        else 0,
        reverse=True,
    )[:top]

    from datetime import datetime
    lines: list[str] = [f"<b>⚡ xAI digest</b> · {datetime.now().strftime('%a %-d %b')}"]
    best = None  # (relevance, hook) — the one adopt callout in the footer
    for i, (slug, entry) in enumerate(entries, 1):
        v = entry.get("verdict") or {}
        summary = str(v.get("summary") or slug.replace("-", " ")).strip()
        hook = summary.split(". ")[0][:110]
        action = str(v.get("recommended") or "").strip()[:130]
        relevance = v.get("owner_relevance")
        url = v.get("source_link") or _source_url(slug)

        # Two tight lines per item: linked hook, then bar + action.
        head = html.escape(hook)
        if url:
            head = f'<a href="{html.escape(str(url))}">{head}</a>'
        item = f"\n<b>{i}.</b> {head}"
        meta = " ".join(x for x in (_bar(relevance),
                                    html.escape(action) if action else "") if x)
        if meta:
            item += f"\n     {meta}"
        lines.append(item)
        actionable = action.lower().startswith(("adopt", "add", "apply", "wire",
                                                "integrate", "prototype", "create task"))
        if isinstance(relevance, (int, float)) and actionable:
            if best is None or relevance > best[0]:
                best = (relevance, hook)

    if len(lines) == 1:
        lines.append("\n(no fresh assessments — pipeline may not have run)")
    if best:
        lines.append(f"\n📦 <b>worth adopting:</b> {html.escape(best[1][:90])}")
    footer = " · ".join(x for x in (_delivery_streak(), _pulse()) if x)
    lines.append(f"\n<i>{html.escape(footer)}</i>")
    text = "\n".join(lines)
    return text[:TELEGRAM_LIMIT - 20]


def send_telegram(text: str) -> bool:
    bot = (os.environ.get("TELEGRAM_BOT_TOKEN")
           or os.environ.get("HERMES_BOT_TOKEN")
           or os.environ.get("TELEGRAM_BOT"))
    chat = (os.environ.get("TELEGRAM_HOME_CHANNEL")
            or os.environ.get("HERMES_TELEGRAM_CHAT_ID")
            or os.environ.get("TELEGRAM_CHAT_ID"))
    if not bot or not chat:
        print("[push_digest] telegram vars missing in env/.env", file=sys.stderr)
        return False
    fields = {
        "chat_id": chat,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }
    cockpit = _cockpit_url()
    if cockpit:
        fields["reply_markup"] = json.dumps({"inline_keyboard": [[
            {"text": "🎛 Open cockpit", "url": cockpit},
        ]]})
    payload = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{bot}/sendMessage", data=payload)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            ok = json.loads(resp.read().decode()).get("ok", False)
    except Exception as exc:  # noqa: BLE001 — report, don't crash the cron
        print(f"[push_digest] send failed: {exc}", file=sys.stderr)
        return False
    return bool(ok)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Push the morning digest to the owner's Telegram.")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    _load_env()
    text = build_digest(args.top)
    if args.dry_run:
        print(text)
        return
    if send_telegram(text):
        print("[push_digest] sent")
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
