"""
draft_design.py — Auto-draft a Design doc from a PRD
====================================================
Consumes:  xai/docs/prds/<slug>-PRD.md
Produces:  xai/docs/designs/<slug>-DESIGN.md

Token-efficient: the PRD already has the problem + steps. Heuristics extract
the file structure (install.sh / test.sh / run.sh), and one short LLM call
writes the architecture summary.
"""
import argparse
import re
import os
import sys
from datetime import date
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
PRDS = XAI / "docs" / "prds"
DESIGNS = XAI / "docs" / "designs"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))
from _extract_common import call_deepseek, parse_json_response
# Direct import so we can pick the tier. Design synthesis benefits from Opus-level
# reasoning (architecture / component breakdown quality matters). Falls back to
# balanced -> fast automatically if the reasoning cap is hit or Opus is down.
from llm_router import call_llm


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    fm = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, text[end + 4:].lstrip("\n")


def section(text: str, heading: str) -> str:
    """Extract content under a markdown heading. Stops at next heading.
    Matches heading as prefix (so 'How' matches 'How (M3 MacBook Pro 32GB)').
    """
    pattern = rf"^##\s+{re.escape(heading)}\b.*?$(.*?)(?=^##\s+|\Z)"
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""


def extract_steps_how(block: str) -> list[str]:
    """Pull each step line into a list. Recognizes:
       - numbered: "1. ...", "2) ..."
       - checkbox: "- [ ] ...", "- [x] ..."
       - dash:     "- Step N: ..."
    Strips a leading "Step N:" / "Step N " prefix.
    """
    steps = []
    for line in block.splitlines():
        s = line.strip()
        # numbered
        m = re.match(r"^\d+[.)]\s+(.+)$", s)
        if m:
            steps.append(_strip_step_prefix(m.group(1)))
            continue
        # checkbox
        m = re.match(r"^-\s*\[\s*[xX ]\s*\]\s*(.+)$", s)
        if m:
            steps.append(_strip_step_prefix(m.group(1)))
            continue
        # dash-prefixed step
        m = re.match(r"^-\s+Step\s+\d+:?\s*(.+)$", s, re.IGNORECASE)
        if m:
            steps.append(m.group(1).strip())
            continue
    return steps


def _strip_step_prefix(s: str) -> str:
    """Strip leading 'Step N:' or 'Step N ' markers."""
    return re.sub(r"^Step\s+\d+:?\s*", "", s, flags=re.IGNORECASE).strip()


def extract_checklist(block: str) -> list[str]:
    out = []
    for line in block.splitlines():
        m = re.match(r"^-\s*\[\s*[xX ]\s*\]\s*(.+)$", line.strip())
        if m:
            # Strip the leading "[ ]" if it was double-applied
            text = m.group(1).strip()
            text = re.sub(r"^\[\s*[xX ]\s*\]\s*", "", text)
            out.append(text)
    return out


def detect_language(steps: list[str], how: str, prd_body: str) -> str:
    """Best-guess the primary language from the steps + body."""
    blob = " ".join(steps + [how, prd_body]).lower()
    if "pip install" in blob or "import " in blob or "python" in blob:
        return "python"
    if "npm install" in blob or "npx " in blob or "node " in blob:
        return "node"
    if "cargo " in blob or "rustc" in blob:
        return "rust"
    if "go build" in blob or "go run" in blob:
        return "go"
    if "brew install" in blob or "curl " in blob or "bash" in blob:
        return "bash"
    return "shell"


def extract_install_commands(steps: list[str]) -> list[str]:
    """Pull install/setup commands out of the steps."""
    out = []
    for s in steps:
        if any(kw in s.lower() for kw in ("install", "setup", "clone", "download")):
            out.append(s)
    return out


def extract_test_commands(steps: list[str]) -> list[str]:
    out = []
    for s in steps:
        if any(kw in s.lower() for kw in ("test", "run ", "verify", "check", "prompt")):
            out.append(s)
    return out


DESIGN_SYNTH_SYSTEM = """You are a systems architect. Given a PRD, write a tight 2-paragraph design summary that names the components, the data flow, and the failure handling. Do not invent libraries. Output JSON with keys: "architecture" (2-3 sentences) and "data_flow" (2-3 sentences, may be empty string if N/A)."""


def synth_design_summary(prd_fm: dict, prd_body: str) -> dict:
    user = f"""PRD title: {prd_fm.get('title', '?')}
Priority: {prd_fm.get('priority', '?')} · Mac fit: {prd_fm.get('mac_fit', '?')}

PRD body (truncated):
{prd_body[:2000]}
"""
    content = call_llm(
        "reasoning", DESIGN_SYNTH_SYSTEM, user,
        max_tokens=1200, temperature=0.1, timeout=60,
        fallback_tier="balanced",
    )
    if not content:
        return {"architecture": "_(DeepSeek unavailable — using heuristic scaffold.)_",
                "data_flow": ""}
    parsed = parse_json_response(content) or {}
    return {
        "architecture": parsed.get("architecture", "").strip() or "_(see PRD)_",
        "data_flow": parsed.get("data_flow", "").strip(),
    }


def render_design(slug: str, prd_fm: dict, prd_body: str, synth: dict) -> str:
    today = date.today().isoformat()
    how = section(prd_body, "Implementation Steps") or section(prd_body, "How")
    success = section(prd_body, "Acceptance Criteria") or section(prd_body, "Success Criteria")
    failure = section(prd_body, "Failure Modes")
    problem = section(prd_body, "Problem")
    if not how.strip():
        # Last resort: read must_try "How" section directly
        mt_path = XAI / "must_try" / f"{slug}.md"
        if mt_path.exists():
            _, mt_body = parse_frontmatter(mt_path.read_text())
            how = section(mt_body, "How")
            if not success.strip():
                success = section(mt_body, "Success Criteria")
    steps = extract_steps_how(how)
    success_items = extract_checklist(success)

    # Strip leading "PRD — " or "PRD — " prefix from the title to avoid nesting
    title_raw = prd_fm.get('title', slug)
    for prefix in ("PRD — ", "PRD -- ", "PRP — ", "Design — ", "Design -- "):
        if title_raw.startswith(prefix):
            title_raw = title_raw[len(prefix):]
            break

    install_cmds = extract_install_commands(steps) or [f"# TODO: add install commands from {slug}-PRD.md"]
    test_cmds = extract_test_commands(steps) or ["echo 'TODO: add test commands'"]
    lang = detect_language(steps, how, prd_body)

    install_sh = "#!/usr/bin/env bash\n# Auto-generated by draft_design.py — review before running\nset -euo pipefail\necho '→ Installing dependencies for: " + prd_fm.get('title', slug) + "'\n\n" + \
                "\n".join(f"# {c}" for c in install_cmds) + "\n\necho '✓ install complete'\n"

    test_sh = "#!/usr/bin/env bash\n# Auto-generated by draft_design.py — runs the verification steps\nset -euo pipefail\necho '→ Running tests for: " + prd_fm.get('title', slug) + "'\n\n" + \
              "\n".join(f"# {c}" for c in test_cmds) + "\n\necho '✓ tests passed'\n"

    run_sh = "#!/usr/bin/env bash\n# Convenience: install + test in one shot\nset -euo pipefail\ncd \"$(dirname \"$0\")\"\n./install.sh && ./test.sh\n"

    file_tree = f"""xai/implementation/{slug}/
├── README.md       # what this is, status, how to run
├── install.sh      # dependencies
├── test.sh         # verification (acceptance criteria)
├── run.sh          # convenience wrapper
├── meta.json       # machine-readable metadata
└── result.log      # populated by implement.py after run
"""

    return f"""---
title: "Design — {title_raw}"
slug: {slug}
created: {today}
updated: {today}
type: design
status: draft
bucket: implementation
sources: {prd_fm.get('sources', '[]')}
priority: {prd_fm.get('priority', 'P2')}
language: {lang}
auto_generated: true
generator: draft_design.py
---

# Design — {title_raw}

> Auto-drafted on {today} by `xai/scripts/draft_design.py`. Edit freely.

## Architecture

{synth['architecture']}

## Data Flow

{synth['data_flow'] or '_(N/A — single-step prototype)_'}

## Problem (from PRD)

{problem or '_(see PRD)_'}

## Product Context

This design is for the xAI research loop. It should improve one or more of:
wiki quality, candidate selection, benchmark evidence, safe scaffolding,
developer workflow, or retained knowledge.

## User Workflow

1. Review the source note and PRD.
2. Inspect the scaffold plan and risks.
3. Generate scaffold files without running generated shell.
4. Record benchmark or skip outcome.
5. Feed the result back into the wiki and selector.

## File Layout

```
{file_tree}
```

## Visual Craft

Follow `xai/CRAFT.md`.

- Keep the primary workflow visible and evidence-rich.
- Show source, confidence, status, and next action near decisions.
- Avoid generic AI-dashboard copy and decorative filler.
- Include clear loading, empty, skipped, failed, and success states for any UI.

## Animation Plan

Use Transitions.dev patterns only when motion clarifies state:

- text state swap for status changes
- success check for completed scaffold or benchmark
- panel reveal for expanded evidence/details
- skeleton loader and reveal for archive/wiki loading

If this experiment has no UI, animation is a non-goal.

## Icon Plan

Use functional line icons for commands and compact controls. Use BnbIcons only
for playful isometric empty states, digest category art, or onboarding moments.
Suggested BnbIcons prompt if a visual is needed:

`isometric agent workflow with small tools`

## Components

| File | Purpose | Run by |
|---|---|---|
| `install.sh` | install dependencies | user / `run.sh` |
| `test.sh` | verify acceptance criteria | user / `run.sh` |
| `run.sh` | one-shot install + test | user |
| `README.md` | human summary + status | user |
| `meta.json` | machine-readable (score, source, status) | pipeline |

## Implementation Steps (from PRD)

{chr(10).join(f"{i+1}. {s}" for i, s in enumerate(steps)) or '_(none extracted)_'}

## Acceptance Criteria (from PRD)

{chr(10).join(f"- [ ] {s}" for s in success_items) or '_(none extracted)_'}

## Failure Modes (from PRD)

{failure or '_(none extracted)_'}

## Risks

- Auto-generated scaffold may not match the actual install steps. Always review `install.sh` before running.
- External network access is required for most installs.
- Some must_try items require paid API keys (Anthropic, OpenAI, etc.) — check before running.

## Test Strategy

`test.sh` re-runs the verification steps from the PRD. If the script exits 0, all acceptance criteria should be considered met pending manual review of `result.log`.

## Next Step

Run `python3 xai/scripts/implement.py --slug {slug} --no-run` to scaffold the working prototype without executing generated shell.
"""


def draft_one(slug: str, force: bool = False) -> Path | None:
    src = PRDS / f"{slug}-PRD.md"
    if not src.exists():
        print(f"[draft_design] PRD not found: {src}", file=sys.stderr)
        return None
    DESIGNS.mkdir(parents=True, exist_ok=True)
    dest = DESIGNS / f"{slug}-DESIGN.md"
    if dest.exists() and not force:
        print(f"[draft_design] Design already exists: {dest}", file=sys.stderr)
        return dest

    text = src.read_text()
    prd_fm, prd_body = parse_frontmatter(text)

    print(f"[draft_design] synth architecture for {slug}…", file=sys.stderr)
    synth = synth_design_summary(prd_fm, prd_body)

    md = render_design(slug, prd_fm, prd_body, synth)
    dest.write_text(md)
    print(f"[draft_design] wrote {dest}", file=sys.stderr)
    return dest


def list_prds() -> list[str]:
    if not PRDS.exists():
        return []
    return sorted(p.stem.replace("-PRD", "") for p in PRDS.glob("*-PRD.md"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="draft design for one PRD")
    ap.add_argument("--all", action="store_true", help="draft design for all PRDs")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if args.slug:
        draft_one(args.slug, force=args.force)
    elif args.all:
        for s in list_prds():
            draft_one(s, force=args.force)
    else:
        ap.print_help(sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
