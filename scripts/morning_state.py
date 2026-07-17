"""
morning_state.py — read/write ~/.xai_user_state.json (the user's morning state).

The morning questionnaire (cron/ask_morning.sh) sends a Telegram message at 6:55am;
the response parser (cron/parse_morning.sh) polls for the reply and calls parse_reply();
the daily pipeline (scripts/daily_process.py) calls load_state() at step 2/3/3.5 to
inject the state into prompts and to bias the must_try promotion.

Schema (deliberately small so it can be hand-edited and survive):
{
  "date": "2026-06-06",
  "focus": "free text — what Saran is pushing this week",
  "mood": "explore|build|stuck|done",
  "avoid": ["topic1", "handle2", ...] or [],
  "raw_reply": "the verbatim Telegram reply, for debugging",
  "updated_at": "2026-06-06T06:58:00Z"
}

Fallback philosophy: if the file is missing, stale, or malformed, all readers
return None / empty so the pipeline silently behaves like before. A missed
morning must never break the run.
"""
from __future__ import annotations

import json
from datetime import date, datetime
import os
from pathlib import Path

STATE_PATH = Path(os.environ.get("XAI_STATE") or (Path(__file__).resolve().parents[1] / ".xai_user_state.json"))
VALID_MOODS = {"explore", "build", "stuck", "done"}


def load_state() -> dict | None:
    """Load the most recent state, or None if missing/malformed."""
    if not STATE_PATH.exists():
        return None
    try:
        return json.loads(STATE_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def save_state(state: dict) -> Path:
    """Write state to disk with the canonical updated_at timestamp. Returns the path."""
    state = {**state, "updated_at": datetime.utcnow().isoformat() + "Z"}
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2))
    return STATE_PATH


def parse_reply(text: str) -> dict:
    """Parse a free-text Telegram reply into a state dict.

    Expected format (tolerant — missing fields become empty):
        1. focus: ...
        2. mood: explore|build|stuck|done
        3. avoid: topic1, topic2
    """
    out: dict = {"date": date.today().isoformat(), "raw_reply": text.strip()}
    focus = ""
    mood = ""
    avoid: list[str] = []
    for line in text.splitlines():
        line_strip = line.strip()
        if not line_strip:
            continue
        low = line_strip.lower()
        # Strip "1." / "1)" / "1 -" / "1:" prefixes (any reasonable prefix)
        for prefix in ("1.", "2.", "3.", "1)", "2)", "3)", "1 -", "2 -", "3 -", "1:", "2:", "3:"):
            if low.startswith(prefix):
                line_strip = line_strip[len(prefix):].strip()
                low = line_strip.lower()
                break
        if low.startswith("focus:") or low.startswith("focus "):
            focus = line_strip.split(":", 1)[1].strip() if ":" in line_strip else line_strip[5:].strip()
        elif low.startswith("mood:") or low.startswith("mood "):
            payload = line_strip.split(":", 1)[1].strip() if ":" in line_strip else line_strip[4:].strip()
            mood = payload.lower()
        elif low.startswith("avoid:") or low.startswith("avoid "):
            payload = line_strip.split(":", 1)[1].strip() if ":" in line_strip else line_strip[5:].strip()
            if payload.lower() in ("", "none", "n/a", "no", "nothing", "-"):
                avoid = []
            else:
                avoid = [t.strip().lstrip("@") for t in payload.split(",") if t.strip()]
    if mood and mood not in VALID_MOODS:
        mood = ""  # invalid mood — treat as unset, don't crash
    out["focus"] = focus
    out["mood"] = mood
    out["avoid"] = avoid
    return out


def is_fresh(state: dict | None, max_age_hours: float = 18.0) -> bool:
    """Return True if state exists, is from today, and was updated recently.

    18h default covers the 7am run: if you filled out the questionnaire at
    6:58am, the run at 7am is 2 minutes old; if you skip a day, the next
    7am run is ~24h old and is_fresh() returns False (which means the
    pipeline silently falls back to no-state behavior).
    """
    if not state:
        return False
    updated = state.get("updated_at")
    if not updated:
        return False
    try:
        ts = datetime.fromisoformat(updated.rstrip("Z"))
        age_h = (datetime.utcnow() - ts).total_seconds() / 3600
        return age_h < max_age_hours
    except ValueError:
        return False


def to_prompt_block(state: dict) -> str:
    """Render state as a USER CONTEXT block for LLM prompts.

    Returns an empty string if any field is missing/empty (so the prompt
    stays clean when the user didn't fill out the questionnaire).
    """
    focus = state.get("focus", "").strip()
    mood = state.get("mood", "").strip()
    avoid = state.get("avoid", []) or []
    if not (focus or mood or avoid):
        return ""
    lines = ["USER CONTEXT (from this morning's questionnaire):"]
    if focus:
        lines.append(f"- Focus this week: {focus}")
    if mood:
        lines.append(f"- Mood: {mood}")
    if avoid:
        lines.append(f"- Avoid: {', '.join('@' + a if not a.startswith('@') else a for a in avoid)}")
    lines.append("")
    lines.append("Use this to bias the bucket:")
    lines.append("- Items matching the focus should lean toward `must_try` or `implementation`")
    lines.append("- Items matching the avoid list should be demoted or skipped")
    return "\n".join(lines)


def matches_avoid(item: dict, avoid_list: list[str]) -> bool:
    """Return True if the item text/url/source matches any avoid keyword.

    Case-insensitive substring match against: item text, item URL, item source
    label, and the handle (if any). Avoid keywords starting with '@' are matched
    against the handle only (so '@openai' blocks all OpenAI handles).
    """
    if not avoid_list:
        return False
    haystacks = [
        (item.get("text") or "").lower(),
        (item.get("url") or "").lower(),
        (item.get("source") or "").lower(),
    ]
    handle = (item.get("handle") or "").lower()
    for kw in avoid_list:
        kw_l = kw.lower().lstrip("@")
        if not kw_l:
            continue
        if kw.startswith("@"):
            # Handle match
            if kw_l in handle:
                return True
        else:
            if any(kw_l in h for h in haystacks):
                return True
    return False


if __name__ == "__main__":
    # CLI: echo the current state, or parse a reply from stdin
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "show":
        s = load_state()
        print(json.dumps(s, indent=2) if s else "(no state)")
    elif len(sys.argv) > 1 and sys.argv[1] == "parse":
        # Read reply from stdin
        text = sys.stdin.read()
        parsed = parse_reply(text)
        print(json.dumps(parsed, indent=2))
    elif len(sys.argv) > 1 and sys.argv[1] == "save":
        text = sys.stdin.read()
        s = save_state(parse_reply(text))
        print(f"saved: {s}")
    else:
        print(__doc__)
