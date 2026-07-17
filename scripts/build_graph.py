#!/usr/bin/env python3.11
"""Build the [[wikilink]] graph across the vault.

Ports the client-side graph computation from the cockpit prototype to the
server so the Knowledge view reads a real backlink graph instead of an
embedded snapshot. Read-only: globs the three content buckets, parses
frontmatter, resolves wikilinks to local slugs, and computes backlinks.

Used by ui/app.py (`GET /api/graph`). Also runnable standalone:
    python3.11 scripts/build_graph.py            # prints summary
    python3.11 scripts/build_graph.py --json     # dumps the full graph
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
BUCKETS = ("knowledge", "implementation", "must_try")
WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")


def _parse_frontmatter(text: str) -> dict:
    """Minimal frontmatter parser — mirrors ui/app.py.parse_frontmatter."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    fm: dict = {}
    for line in text[3:end].splitlines():
        if not line.strip():
            continue
        m = re.match(r"^(\w+):\s*(.*)$", line.strip())
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1]
            fm[key] = (
                [x.strip().strip('"').strip("'") for x in inner.split(",") if x.strip()]
                if inner.strip()
                else []
            )
        else:
            fm[key] = val.strip('"').strip("'")
    return fm


def build_graph(xai: Path = XAI) -> dict:
    pages: dict = {}
    for bucket in BUCKETS:
        d = xai / bucket
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            if p.name.startswith("_"):
                continue
            text = p.read_text(errors="replace")
            fm = _parse_frontmatter(text)
            # wikilink target -> bare slug (drop alias and any path prefix)
            all_wikilinks = WIKILINK.findall(text)
            out = [
                link.split("|")[0].split("/")[-1].strip()
                for link in all_wikilinks
            ]
            fm_type = fm.get("type", "")
            fm_bucket = fm.get("bucket", bucket)
            # Map frontmatter type / bucket → graph type token for colour coding
            _GTYPE_MAP = {
                "skill": "skill", "tool": "tool", "workflow": "workflow",
                "library": "library", "technique": "technique",
                "local-model": "local-model", "local_model": "local-model",
                "research": "research", "product": "product",
                "concept": "research", "reference": "research",
                "meta": "product",
            }
            _BUCKET_GTYPE = {
                "must_try": "skill", "implementation": "tool", "knowledge": "research",
            }
            gtype = _GTYPE_MAP.get(fm_type, _BUCKET_GTYPE.get(fm_bucket, "research"))
            pages[p.stem] = {
                "slug": p.stem,
                "bucket": fm_bucket,
                "title": fm.get("title", p.stem),
                "tags": fm.get("tags", []),
                "confidence": fm.get("confidence", ""),
                "score": fm.get("score", ""),
                "status": fm.get("status", ""),
                "created": fm.get("created", ""),
                "updated": fm.get("updated", ""),
                "sources": fm.get("sources", []),  # provenance: tweet:/repo:/article:/...
                "out": sorted(set(out)),
                "_pending": len(all_wikilinks),  # total wikilinks before resolution
                "_gtype": gtype,
            }

    back: dict = {k: [] for k in pages}
    for s, pg in pages.items():
        for o in pg["out"]:
            if o in back and o != s:
                back[o].append(s)

    for s, pg in pages.items():
        # keep only outbound links that resolve to a real local page
        pg["out"] = [o for o in pg["out"] if o in pages]
        pg["backlinks"] = sorted(set(back[s]))
        pg["n_out"] = len(pg["out"])
        pg["n_back"] = len(pg["backlinks"])
        # pending_wikilinks = total written [[links]] minus resolved ones
        pg["pending_wikilinks"] = pg.get("_pending", 0) - pg["n_out"]

    return {"ok": True, "pages": pages}


if __name__ == "__main__":
    g = build_graph()
    if "--json" in sys.argv:
        print(json.dumps(g, indent=2))
    else:
        pages = g["pages"]
        orphans = sum(1 for p in pages.values() if p["n_out"] == 0 and p["n_back"] == 0)
        linked = len(pages) - orphans
        print(f"pages={len(pages)} linked={linked} orphans={orphans}")
