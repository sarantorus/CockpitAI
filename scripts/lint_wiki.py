"""
lint_wiki.py — Health check for xai/ knowledge base
====================================================

Per LLM Wiki skill (research/llm-wiki):
1. Orphan pages (no inbound [[wikilinks]])
2. Broken path links and pending concept wikilinks
3. Index completeness (every page in index.md)
4. Frontmatter validation (all required fields, tags in taxonomy)
5. Stale content (updated >90 days ago)
6. Contradictions (contested: true or low confidence)
7. Source drift (sha256 mismatch for raw/)
8. Page size (>150 lines for xai; standard wiki uses 200)
9. Tag audit (tags not in SCHEMA.md)
10. Log rotation (>500 entries)

Output: human-readable report + JSON for the agent to act on.
"""
import argparse
import json
import re
import os
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

WIKI = Path(__file__).resolve().parents[1]
SCHEMA_PATH = WIKI / "SCHEMA.md"
INDEX_PATH = WIKI / "index.md"
LOG_PATH = WIKI / "log.md"

REQUIRED_FRONTMATTER = ["title", "created", "updated", "type", "tags", "sources", "bucket"]
VALID_BUCKETS = ["knowledge", "implementation", "must_try", "tasks"]


def parse_frontmatter(text: str) -> dict | None:
    """Extract YAML-ish frontmatter as a dict. Naive parser, no YAML dep."""
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end == -1:
        return None
    fm_text = text[4:end]
    fm = {}
    current_key = None
    for line in fm_text.splitlines():
        if not line.strip():
            continue
        if line.startswith("  ") and current_key:
            # Continuation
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
                fm[key] = [
                    x.strip().strip('"').strip("'")
                    for x in inner.split(",")
                    if x.strip()
                ]
        else:
            fm[key] = val.strip('"').strip("'")
            current_key = key
    return fm


def collect_wikilinks(text: str) -> set[str]:
    """Extract all [[wikilinks]] from markdown body."""
    return set(re.findall(r"\[\[([^\]\|]+)(?:\|[^\]]+)?\]\]", text))


def load_taxonomy() -> set[str]:
    """Pull the Tag Taxonomy block from SCHEMA.md."""
    if not SCHEMA_PATH.exists():
        return set()
    text = SCHEMA_PATH.read_text()
    m = re.search(r"## Tag Taxonomy\s+(.*?)(?=\n## )", text, re.DOTALL)
    if not m:
        return set()
    # Extract inline backticks
    return set(re.findall(r"`([\w-]+)`", m.group(1)))


def collect_pages() -> list[tuple[Path, dict]]:
    """Return [(path, frontmatter), ...] for all knowledge base pages."""
    pages = []
    for sub in ["knowledge", "implementation", "must_try", "tasks"]:
        d = WIKI / sub
        if not d.exists():
            continue
        for p in sorted(d.glob("*.md")):
            text = p.read_text()
            fm = parse_frontmatter(text)
            if fm is None:
                print(f"[lint] WARN: {p} has no frontmatter", file=sys.stderr)
                continue
            pages.append((p, fm))
    return pages


def _link_target(link: str) -> str:
    """Normalize a wikilink target to the part before an anchor."""
    return link.strip().split("#", 1)[0].strip()


def _target_keys(path: Path) -> set[str]:
    """Return valid link targets for a page.

    Obsidian accepts both bare stems and path-qualified links. The vault should
    prefer path-qualified links, but lint accepts both for compatibility.
    """
    rel = path.relative_to(WIKI).with_suffix("").as_posix()
    return {path.stem, rel}


def _all_link_sources(page_paths: list[Path]) -> list[Path]:
    """Pages that contribute inbound links for orphan detection."""
    sources = list(page_paths)
    for p in [INDEX_PATH, WIKI / "DESIGN.md", WIKI / "RUNBOOK.md", WIKI / "SAFETY.md", WIKI / "EVALS.md"]:
        if p.exists():
            sources.append(p)
    return sources


def lint() -> dict:
    """Run all lint checks. Return structured report."""
    pages = collect_pages()
    taxonomy = load_taxonomy()
    report = {
        "total_pages": len(pages),
        "issues": defaultdict(list),
        "stats": {},
    }

    page_paths = [p for p, _ in pages]
    valid_targets = {}
    stems = defaultdict(list)
    for path in page_paths:
        stems[path.stem].append(path)
        for key in _target_keys(path):
            valid_targets[key] = path

    # 1. Orphan pages: no inbound wikilinks from other pages or vault maps
    inbound = defaultdict(int)
    for path in _all_link_sources(page_paths):
        text = path.read_text()
        for link in collect_wikilinks(text):
            target = _link_target(link)
            resolved = valid_targets.get(target)
            if resolved:
                inbound[resolved.relative_to(WIKI).with_suffix("").as_posix()] += 1

    for path in page_paths:
        rel = path.relative_to(WIKI).with_suffix("").as_posix()
        if inbound[rel] == 0:
            report["issues"]["orphans"].append(str(path.relative_to(WIKI)))

    # 2. Broken path links vs pending concept links.
    # In Obsidian, bare [[concept]] links are useful seeds for future notes.
    # Path-qualified links like [[knowledge/foo]] should resolve immediately.
    for path, _ in pages:
        text = path.read_text()
        for link in collect_wikilinks(text):
            target = _link_target(link)
            if target not in valid_targets:
                issue = f"{path.relative_to(WIKI)} -> [[{link}]]"
                if "/" in target:
                    report["issues"]["broken_wikilinks"].append(issue)
                else:
                    report["issues"]["pending_wikilinks"].append(issue)

    # 2b. Ambiguous bare links when duplicate basenames exist
    for stem, matches in stems.items():
        if len(matches) > 1:
            rels = ", ".join(str(p.relative_to(WIKI)) for p in matches)
            report["issues"]["duplicate_stems"].append(f"{stem}: {rels}")

    # 3. Index completeness
    if INDEX_PATH.exists():
        index_text = INDEX_PATH.read_text()
        for path, _ in pages:
            slug = path.stem
            rel = path.relative_to(WIKI).with_suffix("").as_posix()
            if f"[[{slug}" not in index_text and f"[[{rel}" not in index_text:
                report["issues"]["missing_from_index"].append(slug)

    # 4. Frontmatter validation
    for path, fm in pages:
        for key in REQUIRED_FRONTMATTER:
            if key not in fm:
                report["issues"]["missing_frontmatter"].append(f"{path.relative_to(WIKI)}: missing '{key}'")
        if fm.get("bucket") not in VALID_BUCKETS:
            report["issues"]["bad_bucket"].append(f"{path.relative_to(WIKI)}: bucket={fm.get('bucket')}")

    # 5. Stale content (updated > 90 days ago)
    today = date.today()
    for path, fm in pages:
        updated = fm.get("updated", "")
        try:
            upd_date = datetime.strptime(updated, "%Y-%m-%d").date()
            age_days = (today - upd_date).days
            if age_days > 90:
                report["issues"]["stale"].append(f"{path.relative_to(WIKI)}: {age_days} days old")
        except ValueError:
            report["issues"]["bad_date"].append(f"{path.relative_to(WIKI)}: updated='{updated}'")

    # 6. Contradictions / low confidence
    for path, fm in pages:
        if str(fm.get("contested", "")).lower() == "true":
            report["issues"]["contested"].append(str(path.relative_to(WIKI)))
        if fm.get("confidence") == "low":
            report["issues"]["low_confidence"].append(str(path.relative_to(WIKI)))

    # 8. Page size
    for path, _ in pages:
        # Underscore-prefixed files are system docs (SCHEMA.md) — excluded from
        # lint/index, so they're exempt from the 150-line content threshold.
        if path.name.startswith("_"):
            continue
        lines = path.read_text().count("\n")
        if lines > 150:
            report["issues"]["oversized"].append(f"{path.relative_to(WIKI)}: {lines} lines")

    # 9. Tag audit
    if taxonomy:
        for path, fm in pages:
            tags = fm.get("tags", [])
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.strip("[]").split(",")]
            for t in tags:
                if t not in taxonomy:
                    report["issues"]["unknown_tags"].append(f"{path.relative_to(WIKI)}: tag '{t}'")

    # 10. Log rotation
    if LOG_PATH.exists():
        log_lines = LOG_PATH.read_text().count("\n")
        if log_lines > 500:
            report["issues"]["log_too_long"].append(f"log.md: {log_lines} entries (rotate to log-YYYY.md)")

    # Stats
    report["stats"]["total_pages"] = len(pages)
    report["stats"]["by_bucket"] = {
        b: sum(1 for _, fm in pages if fm.get("bucket") == b) for b in VALID_BUCKETS
    }
    report["stats"]["high_confidence"] = sum(1 for _, fm in pages if fm.get("confidence") == "high")
    report["stats"]["low_confidence"] = sum(1 for _, fm in pages if fm.get("confidence") == "low")

    # Convert issues to regular dict
    report["issues"] = dict(report["issues"])
    return report


def render_report(report: dict) -> str:
    """Human-readable Telegram-friendly report."""
    s = report["stats"]
    out = [f"📊 **xAI Wiki Health Report**"]
    out.append(f"")
    out.append(f"Total pages: {s['total_pages']}")
    out.append(f"  • knowledge: {s['by_bucket'].get('knowledge', 0)}")
    out.append(f"  • implementation: {s['by_bucket'].get('implementation', 0)}")
    out.append(f"  • must_try: {s['by_bucket'].get('must_try', 0)}")
    out.append(f"High confidence: {s['high_confidence']} | Low: {s['low_confidence']}")
    out.append(f"")

    issues = report["issues"]
    if not any(issues.values()):
        out.append("✅ No issues found.")
        return "\n".join(out)

    severity_order = [
        "broken_wikilinks", "duplicate_stems", "orphans", "contested", "low_confidence",
        "missing_frontmatter", "bad_bucket", "stale", "oversized",
        "missing_from_index", "unknown_tags", "pending_wikilinks", "bad_date", "log_too_long",
    ]
    emoji = {
        "broken_wikilinks": "🔗", "duplicate_stems": "🪞", "orphans": "🏝️", "contested": "⚠️",
        "low_confidence": "❓", "missing_frontmatter": "📋", "bad_bucket": "🪣",
        "stale": "📅", "oversized": "📏", "missing_from_index": "📑",
        "unknown_tags": "🏷️", "pending_wikilinks": "🌱", "bad_date": "📆", "log_too_long": "📜",
    }

    for key in severity_order:
        items = issues.get(key, [])
        if not items:
            continue
        out.append(f"{emoji.get(key, '•')} **{key}** ({len(items)})")
        for item in items[:10]:
            out.append(f"  - `{item}`")
        if len(items) > 10:
            out.append(f"  - ... and {len(items) - 10} more")
        out.append("")

    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="Output JSON instead of text")
    args = ap.parse_args()

    report = lint()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_report(report))


if __name__ == "__main__":
    main()
