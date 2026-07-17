"""
apply_wikilinks.py — connect the vault graph (orphan reduction)
===============================================================
The loop computes link candidates but never wrote them: 95% of pages were
orphans (0 inbound page-to-page links). This connects them.

For every orphan page, find its top-K most similar pages (non-generic tag
overlap + title-token overlap + same-source family) and add **mutual**
path-qualified links in a `## Related` section on both sides:
  - partner → orphan  (the inbound link that un-orphans it)
  - orphan → partner  (fixes dead-ends, makes the graph navigable)

Safety properties:
  - adds links only; never edits existing content
  - path-qualified `[[bucket/slug]]` links only → never ambiguous, never
    pending; resolves immediately or isn't written
  - idempotent: existing links are never duplicated
  - capped: max links added per page per run

Zero LLM. Owner-approved bulk write (2026-06-09) — this touches many pages.

Module API:  apply(limit=None, dry_run=False) -> dict
CLI:         python3 apply_wikilinks.py [--dry-run] [--limit N] [--top-k 3]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
BUCKETS = ["knowledge", "implementation", "must_try", "tasks"]
LOG = XAI / "log.md"

# Tags so common they carry no similarity signal.
GENERIC_TAGS = {"ai", "agents", "tooling", "must_try", "tasks", "assessment", "knowledge"}
STOPWORDS = {"with", "from", "that", "this", "your", "into", "using", "what",
             "when", "have", "been", "will", "more", "most", "them", "they",
             "than", "then", "over", "just", "like", "make", "made", "makes"}
MAX_ADD_PER_PAGE = 6   # cap on links added to any single page per run


def _parse_frontmatter(text: str) -> tuple[dict, int]:
    """Return (frontmatter dict, end-of-frontmatter offset)."""
    if not text.startswith("---"):
        return {}, 0
    end = text.find("\n---", 4)
    if end < 0:
        return {}, 0
    fm: dict = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm, end + 4


def _tags(fm: dict) -> set[str]:
    raw = fm.get("tags", "")
    return {t.strip().strip("[]'\"") for t in raw.strip("[]").split(",") if t.strip()} - GENERIC_TAGS


def _title_tokens(fm: dict, stem: str) -> set[str]:
    title = fm.get("title", "").strip('"').strip("'") or stem
    toks = {w for w in re.findall(r"[a-z0-9]{4,}", title.lower()) if w not in STOPWORDS}
    toks |= {w for w in re.findall(r"[a-z0-9]{4,}", stem.lower()) if w not in STOPWORDS}
    return toks


def _sources(fm: dict) -> set[str]:
    raw = fm.get("sources", "") + " " + fm.get("source_url", "")
    return set(re.findall(r"(?:tweet:|/status/)(\d+)", raw))


def _wikilinks(text: str) -> set[str]:
    return {m.split("|")[0].strip() for m in re.findall(r"\[\[([^\]]+)\]\]", text)}


def _collect():
    pages = {}
    for bucket in BUCKETS:
        d = XAI / bucket
        if not d.exists():
            continue
        for p in sorted(d.glob("*.md")):
            text = p.read_text(errors="ignore")
            fm, _ = _parse_frontmatter(text)
            rel = f"{bucket}/{p.stem}"
            pages[rel] = {
                "path": p, "rel": rel, "stem": p.stem, "bucket": bucket,
                "title": (fm.get("title", "") or p.stem).strip('"').strip("'"),
                "tags": _tags(fm), "tokens": _title_tokens(fm, p.stem),
                "sources": _sources(fm), "links": _wikilinks(text), "text": text,
            }
    return pages


def _inbound_counts(pages: dict) -> dict:
    inbound = defaultdict(int)
    stem_to_rel = {}
    for rel, pg in pages.items():
        stem_to_rel.setdefault(pg["stem"], rel)
    for rel, pg in pages.items():
        for link in pg["links"]:
            target = link.split("#")[0].strip()
            t_rel = target if target in pages else stem_to_rel.get(target)
            if t_rel and t_rel != rel:
                inbound[t_rel] += 1
    return inbound


def _similarity(a: dict, b: dict) -> float:
    s = 0.0
    s += 3.0 * len(a["sources"] & b["sources"])          # same tweet/source family
    s += 2.0 * len(a["tags"] & b["tags"])                # shared specific tags
    s += 1.0 * len(a["tokens"] & b["tokens"])            # shared title words
    return s


def _append_related(pg: dict, new_rels: list[str], pages: dict) -> bool:
    """Add [[rel|Title]] lines under ## Related (create the section if absent)."""
    add = [r for r in new_rels
           if r not in pg["links"] and pages[r]["stem"] not in pg["links"]]
    if not add:
        return False
    lines = [f"- [[{r}|{pages[r]['title']}]]" for r in add]
    text = pg["text"]
    m = re.search(r"^## Related\s*$", text, re.MULTILINE)
    if m:
        # insert right after the last list item of the existing section
        rest = text[m.end():]
        sec_end = re.search(r"\n## ", rest)
        insert_at = m.end() + (sec_end.start() if sec_end else len(rest))
        block = text[:insert_at].rstrip() + "\n" + "\n".join(lines) + "\n"
        text = block + text[insert_at:].lstrip("\n") if sec_end else block
    else:
        text = text.rstrip() + "\n\n## Related\n" + "\n".join(lines) + "\n"
    pg["path"].write_text(text)
    pg["text"] = text
    pg["links"] |= set(add)
    return True


def apply(limit: int | None = None, top_k: int = 3, min_score: float = 3.0,
          dry_run: bool = False) -> dict:
    pages = _collect()
    inbound = _inbound_counts(pages)
    orphans = [rel for rel in pages if inbound[rel] == 0]
    if limit:
        orphans = orphans[:limit]

    added_per_page = defaultdict(int)
    edits = defaultdict(list)   # rel -> [new link rels]
    plan = []

    for rel in orphans:
        pg = pages[rel]
        scored = []
        for other_rel, other in pages.items():
            if other_rel == rel:
                continue
            s = _similarity(pg, other)
            if s >= min_score:
                scored.append((s, other_rel))
        scored.sort(reverse=True)
        partners = []
        for s, other_rel in scored:
            if len(partners) >= top_k:
                break
            if added_per_page[other_rel] >= MAX_ADD_PER_PAGE:
                continue
            partners.append((s, other_rel))
            added_per_page[other_rel] += 1
            added_per_page[rel] += 1
        if not partners:
            continue
        plan.append({"orphan": rel, "partners": [(round(s, 1), o) for s, o in partners]})
        for _, other_rel in partners:
            edits[other_rel].append(rel)    # partner → orphan (the inbound fix)
            edits[rel].append(other_rel)    # orphan → partner (reciprocal)

    if dry_run:
        return {"ok": True, "dry_run": True, "orphans": len(orphans),
                "linkable": len(plan), "pages_to_edit": len(edits), "plan": plan[:20]}

    edited = 0
    for rel, new_rels in edits.items():
        if _append_related(pages[rel], sorted(set(new_rels)), pages):
            edited += 1

    result = {"ok": True, "orphans_before": len(orphans), "linked": len(plan),
              "pages_edited": edited}
    try:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with LOG.open("a") as fh:
            fh.write(f"\n## [{stamp}] link | apply_wikilinks connected the vault graph\n"
                     f"- Orphans targeted: {len(orphans)}; linked: {len(plan)}; pages edited: {edited}\n"
                     f"- Mutual path-qualified [[bucket/slug]] Related links; content untouched\n")
    except Exception:
        pass
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Connect orphan pages with mutual Related links")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=None, help="max orphans to process")
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--min-score", type=float, default=3.0)
    args = ap.parse_args()
    r = apply(limit=args.limit, top_k=args.top_k, min_score=args.min_score,
              dry_run=args.dry_run)
    print(json.dumps({k: v for k, v in r.items() if k != "plan"}, indent=2))
    if args.dry_run:
        for item in r.get("plan", []):
            print(f"  {item['orphan']}  ←→  {item['partners']}")


if __name__ == "__main__":
    main()
