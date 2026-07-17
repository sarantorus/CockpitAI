#!/usr/bin/env python3
"""
review_drafts.py — Promote, reject, or list auto-generated low-confidence drafts
================================================================================

Commands:
  --list             List all pending drafts with details (age, size, source tweets)
  --publish <slug>   Promote a draft note to a durable high-confidence wiki page
  --reject <slug>    Reject a draft note and archive it to _archive/knowledge/
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

# Paths
WIKI = Path(__file__).resolve().parents[1]
KNOWLEDGE = WIKI / "knowledge"
ARCHIVE_KNOWLEDGE = WIKI / "_archive" / "knowledge"
LOG = WIKI / "log.md"
PENDING_JSON = KNOWLEDGE / "_drafts_pending.json"


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Extract YAML frontmatter and body."""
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
                fm[key] = [
                    x.strip().strip('"').strip("'")
                    for x in inner.split(",")
                    if x.strip()
                ]
        else:
            fm[key] = val.strip('"').strip("'")
    return fm, body


def serialize_frontmatter(fm: dict) -> str:
    """Format frontmatter dict to YAML."""
    lines = ["---"]
    for k, v in fm.items():
        if isinstance(v, list):
            lines.append(f"{k}: [{', '.join(v)}]")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines)


def get_draft_files() -> list[Path]:
    """Find all *-draft.md files in knowledge/."""
    if not KNOWLEDGE.exists():
        return []
    return sorted(KNOWLEDGE.glob("*-draft.md"))


def load_pending_json() -> list[str]:
    """Load pending drafts list."""
    if not PENDING_JSON.exists():
        return []
    try:
        return json.loads(PENDING_JSON.read_text())
    except Exception:
        return []


def save_pending_json(pending: list[str]) -> None:
    """Save pending drafts list."""
    PENDING_JSON.write_text(json.dumps(sorted(list(set(pending))), indent=2))


def rebuild_wiki_index() -> None:
    """Helper to run update_index.py logic."""
    sys.path.insert(0, str(WIKI / "scripts"))
    try:
        from update_index import build_index, INDEX
        INDEX.write_text(build_index())
        print(f"  ✓ Rebuilt index: {INDEX.name}")
    except Exception as e:
        print(f"  ⚠ Failed to rebuild index: {e}", file=sys.stderr)


def append_to_log(action: str, subject: str, files: list[str]) -> None:
    """Append action to log.md."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"\n## [{timestamp}] {action} | {subject}\n"
    for f in files:
        entry += f"- {f}\n"
    with LOG.open("a") as f_log:
        f_log.write(entry)


def list_drafts(as_json: bool = False) -> int:
    """List all pending drafts."""
    drafts = get_draft_files()
    pending = load_pending_json()
    today = date.today()

    draft_records = []
    for d in drafts:
        slug = d.name.replace("-draft.md", "")
        size = d.stat().st_size
        text = d.read_text()
        fm, _ = parse_frontmatter(text)

        created_str = fm.get("created", "")
        try:
            created_date = datetime.strptime(created_str, "%Y-%m-%d").date()
            age_days = (today - created_date).days
        except Exception:
            age_days = 0

        title = fm.get("title", d.stem)
        sources = fm.get("sources", [])

        draft_records.append({
            "slug": slug,
            "title": title,
            "file": d.name,
            "created": created_str,
            "age_days": age_days,
            "size_bytes": size,
            "sources": sources,
            "in_pending_json": slug in pending
        })

    if as_json:
        print(json.dumps(draft_records, indent=2))
        return 0

    print("📝 **Pending Wiki Drafts**")
    print("=" * 65)
    if not draft_records:
        print("✅ No pending drafts found.")
        return 0

    for idx, r in enumerate(draft_records, 1):
        status_flag = "" if r["in_pending_json"] else " ⚠ not in _drafts_pending.json"
        print(f"{idx}. [{r['slug']}] {r['title']}{status_flag}")
        print(f"   File: {r['file']} ({r['size_bytes']} bytes) · Created: {r['created']} ({r['age_days']} days ago)")
    print("=" * 65)
    return 0


def publish_draft_slug(slug: str) -> int:
    """Promote a draft note to a durable wiki page."""
    draft_file = KNOWLEDGE / f"{slug}-draft.md"
    published_file = KNOWLEDGE / f"{slug}.md"

    if not draft_file.exists():
        if published_file.exists():
            print(f"✅ Note '{slug}.md' is already published.")
            return 0
        print(f"❌ Draft file not found: {draft_file.name}", file=sys.stderr)
        return 1

    print(f"🚀 Promoting draft '{slug}' to wiki page...")
    text = draft_file.read_text()
    fm, body = parse_frontmatter(text)

    # 1. Clean title: strip the (DRAFT...) suffix
    title = fm.get("title", slug.capitalize())
    title_clean = re.sub(r"\s*\(DRAFT.*?\)", "", title).strip()
    fm["title"] = title_clean

    # 2. Update frontmatter flags
    tags = fm.get("tags", [])
    fm["tags"] = [t for t in tags if t not in ("auto-draft", "needs-review")]
    fm["confidence"] = "high"
    fm["updated"] = date.today().isoformat()

    # Write out the promoted note
    new_content = serialize_frontmatter(fm) + "\n\n" + body
    published_file.write_text(new_content)

    # 3. Clean up the draft file
    draft_file.unlink()

    # 4. Remove from pending JSON list
    pending = load_pending_json()
    if slug in pending:
        pending.remove(slug)
        save_pending_json(pending)

    # 5. Rebuild wiki index
    rebuild_wiki_index()

    # 6. Log the update
    append_to_log(
        action="update",
        subject=f"promoted {slug} draft to wiki",
        files=[f"knowledge/{slug}.md"]
    )
    print(f"✅ Successfully published: knowledge/{slug}.md")
    return 0


def reject_draft_slug(slug: str) -> int:
    """Reject and archive a draft note."""
    draft_file = KNOWLEDGE / f"{slug}-draft.md"

    if not draft_file.exists():
        print(f"❌ Draft file not found: {draft_file.name}", file=sys.stderr)
        return 1

    print(f"📦 Archiving rejected draft '{slug}'...")
    if not ARCHIVE_KNOWLEDGE.exists():
        ARCHIVE_KNOWLEDGE.mkdir(parents=True, exist_ok=True)

    archived_file = ARCHIVE_KNOWLEDGE / f"{slug}-draft.md"
    text = draft_file.read_text()
    fm, body = parse_frontmatter(text)

    # Update frontmatter flags for archiving
    tags = fm.get("tags", [])
    fm["tags"] = [t for t in tags if t != "needs-review"] + ["archived"]
    fm["updated"] = date.today().isoformat()

    # Write out the archived file
    new_content = serialize_frontmatter(fm) + "\n\n" + body
    archived_file.write_text(new_content)

    # Clean up the draft file
    draft_file.unlink()

    # Remove from pending JSON list
    pending = load_pending_json()
    if slug in pending:
        pending.remove(slug)
        save_pending_json(pending)

    # Rebuild wiki index
    rebuild_wiki_index()

    # Log the archive
    append_to_log(
        action="archive",
        subject=f"rejected {slug} draft",
        files=[f"_archive/knowledge/{slug}-draft.md"]
    )
    print(f"✅ Successfully archived to: _archive/knowledge/{slug}-draft.md")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="xAI Draft Review Tool")
    parser.add_argument("--list", action="store_true", help="List pending drafts")
    parser.add_argument("--json", action="store_true", help="Output list in JSON format (use with --list)")
    parser.add_argument("--publish", metavar="SLUG", help="Publish the specified draft slug")
    parser.add_argument("--reject", metavar="SLUG", help="Reject/archive the specified draft slug")
    args = parser.parse_args()

    if args.list:
        return list_drafts(as_json=args.json)
    elif args.publish:
        return publish_draft_slug(args.publish)
    elif args.reject:
        return reject_draft_slug(args.reject)
    else:
        parser.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
