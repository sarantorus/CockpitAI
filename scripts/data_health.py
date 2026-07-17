#!/usr/bin/env python3
"""
data_health.py — Data health and "don't let the vault rot" dashboard for xAI
===========================================================================

Per DATA_MAINTENANCE.md:
1. Duplicate notes (similar titles or overlapping sources)
2. Stale drafts (low confidence or draft notes not updated recently)
3. Unlinked pages (orphans, dead ends, isolated nodes)
4. Missing state summaries (JSON state files vs Markdown summaries, scaffold discrepancies)
5. Lifecycle-stuck items (P0 backlog, stagnant in-progress, or scaffolds without runs)

Output: clean console report + JSON output for agent automation.
"""
import argparse
import difflib
import json
import re
import os
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

# Paths
WIKI = Path(__file__).resolve().parents[1]
KNOWLEDGE = WIKI / "knowledge"
IMPLEMENTATION = WIKI / "implementation"
MUST_TRY = WIKI / "must_try"
DESIGNS = WIKI / "docs" / "designs"
PRDS = WIKI / "docs" / "prds"
PLANNING = WIKI / "docs" / "planning"

BENCHMARKS_JSON = KNOWLEDGE / "_benchmarks.json"
LEADERBOARD_MD = KNOWLEDGE / "leaderboard.md"

TRENDS_JSON = KNOWLEDGE / "_trends.json"
TRENDS_MD = KNOWLEDGE / "trends.md"

SKIPS_JSON = KNOWLEDGE / "_skips.json"
SKIPS_MD = KNOWLEDGE / "skips.md"

# Scaffold file contract: single source of truth shared with
# implement.py, check.py, and bench.py. Imported from
# scaffold_contract so all consumers stay in sync by construction.
# See scripts/scaffold_contract.py for the rationale and the
# canonical list.
try:
    from scaffold_contract import REQUIRED_SCAFFOLD_FILES  # noqa: F401
except Exception:
    # Fallback for environments where scaffold_contract cannot be
    # imported (should not happen in normal xai runs since
    # data_health.py and scaffold_contract.py are siblings in scripts/).
    REQUIRED_SCAFFOLD_FILES = {
        "README.md", "install.sh", "test.sh", "run.sh",
        "meta.json", "result.log", "manifest.json", "skip.json",
        "REVIEW.md", "DIFF.md",
    }


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Extract YAML-ish frontmatter as a dict and return body."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    fm_text = text[3:end]
    body = text[end + 4:].lstrip()
    fm = {}
    current_key = None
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
            current_key = key
    return fm, body


def collect_pages() -> list[tuple[Path, dict, str]]:
    """Return [(path, frontmatter, body), ...] for all knowledge, implementation, must_try pages."""
    pages = []
    for sub in ["knowledge", "implementation", "must_try"]:
        d = WIKI / sub
        if not d.exists():
            continue
        for p in sorted(d.glob("*.md")):
            # Skip hidden state or generated indices if needed
            if p.name.startswith("_"):
                continue
            try:
                text = p.read_text()
                fm, body = parse_frontmatter(text)
                pages.append((p, fm, body))
            except Exception as e:
                print(f"[data_health] WARN: Failed to read {p}: {e}", file=sys.stderr)
    return pages


def parse_date(date_str: str) -> date | None:
    """Parse date from YYYY-MM-DD string."""
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def get_file_date(path: Path, fm_key: str, fm: dict) -> date:
    """Get date from frontmatter or fall back to system mtime."""
    val = fm.get(fm_key, "")
    parsed = parse_date(val)
    if parsed:
        return parsed
    # Fallback to system modification time
    try:
        mtime = path.stat().st_mtime
        return datetime.fromtimestamp(mtime).date()
    except Exception:
        return date.today()


def check_duplicates(pages: list[tuple[Path, dict, str]], sim_threshold: float) -> list[dict]:
    """Find duplicates based on sources or high title similarity."""
    duplicates = []
    
    # 1. Source overlap
    source_map = defaultdict(list)
    for path, fm, _ in pages:
        sources = fm.get("sources", [])
        if isinstance(sources, str):
            sources = [s.strip() for s in sources.strip("[]").split(",")]
        for s in sources:
            if s and s.strip():
                source_map[s.strip()].append(path)
                
    for source_id, paths in sorted(source_map.items()):
        if len(paths) > 1:
            rel_paths = [str(p.relative_to(WIKI)) for p in paths]
            duplicates.append({
                "type": "source_overlap",
                "source": source_id,
                "pages": rel_paths,
                "message": f"Source '{source_id}' is referenced in multiple pages: {', '.join(rel_paths)}"
            })
            
    # 2. Title similarity
    clean_titles = []
    for path, fm, _ in pages:
        title = fm.get("title") or path.stem
        clean = re.sub(r"[^a-z0-9]", "", title.lower())
        clean_titles.append((path, title, clean))
        
    for i in range(len(clean_titles)):
        for j in range(i + 1, len(clean_titles)):
            p1, t1, c1 = clean_titles[i]
            p2, t2, c2 = clean_titles[j]
            
            # Avoid comparing a page to itself or pages with identical paths
            if p1 == p2:
                continue
                
            # If stems or clean titles are exactly identical, or highly similar
            ratio = difflib.SequenceMatcher(None, c1, c2).ratio()
            if ratio >= sim_threshold:
                duplicates.append({
                    "type": "title_similarity",
                    "similarity": round(ratio, 2),
                    "pages": [str(p1.relative_to(WIKI)), str(p2.relative_to(WIKI))],
                    "message": f"Titles are {round(ratio*100)}% similar: '{t1}' and '{t2}'"
                })
                
    return duplicates


def check_stale_drafts(pages: list[tuple[Path, dict, str]], stale_days: int) -> list[dict]:
    """Find stale drafts (confidence low, auto-draft tags, or *-draft.md)."""
    stale_drafts = []
    today = date.today()
    
    for path, fm, _ in pages:
        is_draft = False
        # Heuristics for drafts
        if path.name.endswith("-draft.md"):
            is_draft = True
        elif str(fm.get("confidence")).lower() == "low":
            is_draft = True
        else:
            tags = fm.get("tags", [])
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.strip("[]").split(",")]
            if any(t in tags for t in ["auto-draft", "needs-review", "draft"]):
                is_draft = True
                
        if is_draft:
            updated = get_file_date(path, "updated", fm)
            age = (today - updated).days
            if age > stale_days:
                stale_drafts.append({
                    "page": str(path.relative_to(WIKI)),
                    "age_days": age,
                    "updated": updated.isoformat(),
                    "title": fm.get("title", path.stem),
                    "message": f"Draft page '{path.name}' has not been updated for {age} days (last updated {updated})"
                })
                
    return stale_drafts


def check_unlinked_pages(pages: list[tuple[Path, dict, str]]) -> list[dict]:
    """Find orphans (0 inbound), dead ends (0 outbound), and isolated pages (<2 total)."""
    unlinked = []
    
    # Map valid targets
    valid_targets = {}
    for path, _, _ in pages:
        valid_targets[path.stem] = path
        rel = path.relative_to(WIKI).with_suffix("").as_posix()
        valid_targets[rel] = path
        
    # Build graph
    inbound = defaultdict(set)
    outbound_count = defaultdict(int)
    
    # We parse extra documents for inbound links, but exclude index.md and log.md
    extra_sources = [
        WIKI / "DESIGN.md",
        WIKI / "RUNBOOK.md",
        WIKI / "SAFETY.md",
        WIKI / "EVALS.md",
        WIKI / "PROGRESS.md",
        WIKI / "ROADMAP.md"
    ]
    # Scan docs folder recursively for markdown sources
    docs_dir = WIKI / "docs"
    if docs_dir.exists():
        for p in docs_dir.rglob("*.md"):
            extra_sources.append(p)
    
    def extract_links(text: str) -> set[str]:
        return set(re.findall(r"\[\[([^\]\|]+)(?:\|[^\]]+)?\]\]", text))
        
    # Collect links from wiki pages
    for path, _, body in pages:
        rel_key = path.relative_to(WIKI).with_suffix("").as_posix()
        links = extract_links(body)
        outbound_count[rel_key] = len(links)
        
        for link in links:
            target = link.strip().split("#", 1)[0].strip()
            resolved = valid_targets.get(target)
            if resolved:
                res_key = resolved.relative_to(WIKI).with_suffix("").as_posix()
                if res_key != rel_key:
                    inbound[res_key].add(rel_key)
                    
    # Collect links from extra sources
    for path in extra_sources:
        if path.exists():
            links = extract_links(path.read_text())
            for link in links:
                target = link.strip().split("#", 1)[0].strip()
                resolved = valid_targets.get(target)
                if resolved:
                    res_key = resolved.relative_to(WIKI).with_suffix("").as_posix()
                    inbound[res_key].add(str(path.relative_to(WIKI)))
                    
    # Evaluate nodes
    for path, fm, _ in pages:
        rel_key = path.relative_to(WIKI).with_suffix("").as_posix()
        
        in_count = len(inbound[rel_key])
        out_count = outbound_count[rel_key]
        total_links = in_count + out_count
        
        # 1. Orphan (0 inbound)
        if in_count == 0:
            unlinked.append({
                "page": str(path.relative_to(WIKI)),
                "type": "orphan",
                "message": f"Orphan page: '{path.relative_to(WIKI)}' has 0 inbound links."
            })
        # 2. Dead end (0 outbound)
        elif out_count == 0:
            unlinked.append({
                "page": str(path.relative_to(WIKI)),
                "type": "dead_end",
                "message": f"Dead end page: '{path.relative_to(WIKI)}' has 0 outbound links."
            })
        # 3. Isolated (total < 2)
        elif total_links < 2:
            unlinked.append({
                "page": str(path.relative_to(WIKI)),
                "type": "isolated",
                "message": f"Isolated page: '{path.relative_to(WIKI)}' has only {total_links} total link(s)."
            })
            
    return unlinked


def check_state_summaries() -> list[dict]:
    """Verify JSON state files vs Markdown summaries and verify scaffold structure consistency."""
    issues = []
    
    # 1. Benchmarks vs Leaderboard
    if BENCHMARKS_JSON.exists():
        if not LEADERBOARD_MD.exists():
            issues.append({
                "type": "missing_summary",
                "file": "knowledge/leaderboard.md",
                "message": "_benchmarks.json exists but knowledge/leaderboard.md is missing."
            })
        else:
            try:
                b_data = json.loads(BENCHMARKS_JSON.read_text())
                l_text = LEADERBOARD_MD.read_text()
                records = b_data.get("records", [])
                for r in records:
                    slug = r.get("slug")
                    if slug and slug not in l_text:
                        issues.append({
                            "type": "summary_mismatch",
                            "file": "knowledge/leaderboard.md",
                            "slug": slug,
                            "message": f"Benchmark record for '{slug}' is missing from leaderboard.md."
                        })
            except Exception as e:
                issues.append({
                    "type": "json_corrupted",
                    "file": "_benchmarks.json",
                    "message": f"_benchmarks.json failed to parse: {e}"
                })
                
    # 2. Trends JSON vs Trends MD
    if TRENDS_JSON.exists():
        if not TRENDS_MD.exists():
            issues.append({
                "type": "missing_summary",
                "file": "knowledge/trends.md",
                "message": "_trends.json exists but knowledge/trends.md is missing."
            })
        else:
            try:
                t_data = json.loads(TRENDS_JSON.read_text())
                t_text = TRENDS_MD.read_text()
                # Check for trend slugs/topics mismatch
                # Expecting a list or dict in _trends.json
                trends = t_data if isinstance(t_data, list) else t_data.get("trends", [])
                for trend in trends:
                    slug = trend.get("slug") if isinstance(trend, dict) else trend
                    if slug and slug not in t_text:
                        issues.append({
                            "type": "summary_mismatch",
                            "file": "knowledge/trends.md",
                            "slug": slug,
                            "message": f"Trend record '{slug}' is missing from trends.md."
                        })
            except Exception as e:
                issues.append({
                    "type": "json_corrupted",
                    "file": "_trends.json",
                    "message": f"_trends.json failed to parse: {e}"
                })

    # 3. Skips JSON vs Skips MD
    if SKIPS_JSON.exists():
        if not SKIPS_MD.exists():
            issues.append({
                "type": "missing_summary",
                "file": "knowledge/skips.md",
                "message": "_skips.json exists but knowledge/skips.md is missing."
            })
        else:
            try:
                s_data = json.loads(SKIPS_JSON.read_text())
                s_text = SKIPS_MD.read_text()
                skips = s_data if isinstance(s_data, list) else s_data.get("skips", [])
                for skip in skips:
                    slug = skip.get("slug") if isinstance(skip, dict) else skip
                    if slug and slug not in s_text:
                        issues.append({
                            "type": "summary_mismatch",
                            "file": "knowledge/skips.md",
                            "slug": slug,
                            "message": f"Skip record '{slug}' is missing from skips.md."
                        })
            except Exception as e:
                issues.append({
                    "type": "json_corrupted",
                    "file": "_skips.json",
                    "message": f"_skips.json failed to parse: {e}"
                })

    # 4. Implementation folders vs benchmarks
    if IMPLEMENTATION.exists():
        impl_slugs = {p.name for p in IMPLEMENTATION.iterdir() if p.is_dir() and not p.name.startswith(".")}
        
        # Check files inside implementation folder
        for slug in sorted(impl_slugs):
            path = IMPLEMENTATION / slug
            present = {p.name for p in path.iterdir() if p.is_file()}
            missing = REQUIRED_SCAFFOLD_FILES - present
            if missing:
                issues.append({
                    "type": "scaffold_incomplete",
                    "slug": slug,
                    "message": f"Scaffold implementation/{slug} is missing files: {', '.join(sorted(missing))}"
                })
                
        # Compare with _benchmarks.json records
        if BENCHMARKS_JSON.exists():
            try:
                b_data = json.loads(BENCHMARKS_JSON.read_text())
                bench_slugs = {r.get("slug") for r in b_data.get("records", []) if r.get("slug")}
                
                missing_in_bench = impl_slugs - bench_slugs
                for slug in sorted(missing_in_bench):
                    issues.append({
                        "type": "state_drift",
                        "slug": slug,
                        "message": f"Implementation folder '{slug}' exists but is not registered in _benchmarks.json."
                    })
                    
                missing_in_impl = bench_slugs - impl_slugs
                for slug in sorted(missing_in_impl):
                    issues.append({
                        "type": "state_drift",
                        "slug": slug,
                        "message": f"Benchmark record '{slug}' exists but implementation folder is missing."
                    })
            except Exception:
                pass
                
    return issues


def check_lifecycle_stuck(pages: list[tuple[Path, dict, str]]) -> list[dict]:
    """Detect items that are stuck in a lifecycle phase without updates."""
    stuck_items = []
    today = date.today()
    
    # Load benchmarks to inspect scaffold runs
    benchmarks = {}
    if BENCHMARKS_JSON.exists():
        try:
            b_data = json.loads(BENCHMARKS_JSON.read_text())
            for record in b_data.get("records", []):
                if record.get("slug"):
                    benchmarks[record.get("slug")] = record
        except Exception:
            pass
            
    # Scan pages
    for path, fm, _ in pages:
        slug = path.stem
        bucket = fm.get("bucket")
        updated = get_file_date(path, "updated", fm)
        created = get_file_date(path, "created", fm)
        age_updated = (today - updated).days
        age_created = (today - created).days
        
        # 1. Drafts stuck in 'low confidence'
        is_draft = path.name.endswith("-draft.md") or str(fm.get("confidence")).lower() == "low"
        if is_draft and bucket == "knowledge":
            if age_updated > 14:
                stuck_items.append({
                    "page": str(path.relative_to(WIKI)),
                    "type": "stuck_draft",
                    "age_days": age_updated,
                    "message": f"Draft note '{path.name}' stuck in low confidence for {age_updated} days without updates."
                })
                
        # 2. Candidate Experiments (must_try) stuck
        if bucket == "must_try":
            status = str(fm.get("status", "")).lower()
            priority = str(fm.get("priority", "P3")).upper()
            
            # Stuck in progress
            if status == "in_progress" and age_updated > 7:
                stuck_items.append({
                    "page": str(path.relative_to(WIKI)),
                    "type": "stuck_in_progress",
                    "age_days": age_updated,
                    "message": f"Experiment '{slug}' stuck in 'in_progress' status for {age_updated} days."
                })
            # Stuck in backlog
            elif status == "backlog" and age_created > 30:
                stuck_items.append({
                    "page": str(path.relative_to(WIKI)),
                    "type": "stuck_backlog",
                    "age_days": age_created,
                    "message": f"Experiment '{slug}' stuck in backlog for {age_created} days since creation."
                })
            # Stuck approved but no plan or scaffold
            elif status == "approved":
                has_plan = (PLANNING / f"{slug}-IMPL.md").exists() or (PLANNING / f"{slug}-plan.md").exists()
                has_scaffold = (IMPLEMENTATION / slug).exists()
                if not (has_plan or has_scaffold) and age_updated > 5:
                    stuck_items.append({
                        "page": str(path.relative_to(WIKI)),
                        "type": "stuck_approved",
                        "age_days": age_updated,
                        "message": f"Experiment '{slug}' approved {age_updated} days ago, but planning/scaffold has not started."
                    })
            # High priority stuck
            if priority == "P0" and status in {"backlog", "in_progress"} and age_updated > 3:
                stuck_items.append({
                    "page": str(path.relative_to(WIKI)),
                    "type": "stuck_p0",
                    "age_days": age_updated,
                    "message": f"Critical P0 experiment '{slug}' is in '{status}' status and has not been updated in {age_updated} days."
                })
                
    # 3. Scaffolds stuck on "not_run" without skip logic
    if IMPLEMENTATION.exists():
        for path in sorted(IMPLEMENTATION.iterdir()):
            if path.is_dir() and not path.name.startswith("."):
                slug = path.name
                benchmark = benchmarks.get(slug)
                
                # Check when it was scaffolded (meta.json or directory updated)
                meta_file = path / "meta.json"
                mtime_date = today
                if meta_file.exists():
                    try:
                        meta_data = json.loads(meta_file.read_text())
                        mtime_date = parse_date(meta_data.get("updated")) or get_file_date(meta_file, "updated", meta_data)
                    except Exception:
                        pass
                else:
                    try:
                        mtime_date = datetime.fromtimestamp(path.stat().st_mtime).date()
                    except Exception:
                        pass
                        
                age_scaffold = (today - mtime_date).days
                
                if benchmark:
                    res = benchmark.get("verification_result", "not_run")
                    skip = benchmark.get("skip_recorded", False)
                    if res == "not_run" and not skip and age_scaffold > 7:
                        stuck_items.append({
                            "page": f"implementation/{slug}",
                            "type": "stuck_scaffold_not_run",
                            "age_days": age_scaffold,
                            "message": f"Scaffold for '{slug}' has been in 'not_run' state for {age_scaffold} days with no skip record."
                        })
                        
    return stuck_items


def run_checks(sim_threshold: float, stale_days: int) -> dict:
    """Run all data health checks and gather structured results."""
    pages = collect_pages()
    
    report = {
        "timestamp": datetime.now().isoformat(),
        "stats": {
            "total_pages": len(pages),
            "knowledge_pages": sum(1 for _, fm, _ in pages if fm.get("bucket") == "knowledge"),
            "implementation_pages": sum(1 for _, fm, _ in pages if fm.get("bucket") == "implementation"),
            "must_try_pages": sum(1 for _, fm, _ in pages if fm.get("bucket") == "must_try"),
        },
        "issues": {
            "duplicates": check_duplicates(pages, sim_threshold),
            "stale_drafts": check_stale_drafts(pages, stale_days),
            "unlinked": check_unlinked_pages(pages),
            "state_summaries": check_state_summaries(),
            "lifecycle_stuck": check_lifecycle_stuck(pages)
        }
    }
    
    total_issues = sum(len(v) for v in report["issues"].values())
    report["stats"]["total_issues"] = total_issues
    report["ok"] = total_issues == 0
    
    return report


def render_console_report(report: dict) -> str:
    """Format report into clean markdown-friendly console report."""
    stats = report["stats"]
    out = [
        "🩹 **xAI Vault Data Health Dashboard**",
        "=" * 45,
        f"Total Analyzed Pages: {stats['total_pages']}",
        f"  • Knowledge: {stats['knowledge_pages']}",
        f"  • Implementation: {stats['implementation_pages']}",
        f"  • Must Try: {stats['must_try_pages']}",
        f"Total Health Issues Found: {stats['total_issues']}",
        ""
    ]
    
    issues = report["issues"]
    
    # 1. Duplicates
    dup = issues.get("duplicates", [])
    out.append(f"👥 **Duplicate Note Candidates** ({len(dup)})")
    if dup:
        for item in dup:
            out.append(f"  - {item['message']}")
    else:
        out.append("  ✅ No duplicates or overlapping sources detected.")
    out.append("")
    
    # 2. Stale Drafts
    stale = issues.get("stale_drafts", [])
    out.append(f"⏳ **Stale Drafts** ({len(stale)})")
    if stale:
        for item in stale:
            out.append(f"  - {item['message']}")
    else:
        out.append("  ✅ No stale drafts pending review.")
    out.append("")
    
    # 3. Unlinked Pages
    unlinked = issues.get("unlinked", [])
    out.append(f"🕸️ **Unlinked & Isolated Graph Nodes** ({len(unlinked)})")
    if unlinked:
        orphans = [i for i in unlinked if i["type"] == "orphan"]
        dead_ends = [i for i in unlinked if i["type"] == "dead_end"]
        isolated = [i for i in unlinked if i["type"] == "isolated"]
        
        if orphans:
            out.append("  *Orphans (0 inbound):*")
            for item in orphans:
                out.append(f"    - `{item['page']}`")
        if dead_ends:
            out.append("  *Dead Ends (0 outbound):*")
            for item in dead_ends:
                out.append(f"    - `{item['page']}`")
        if isolated:
            out.append("  *Isolated (total links < 2):*")
            for item in isolated:
                out.append(f"    - `{item['page']}`")
    else:
        out.append("  ✅ Wiki page link graph is fully integrated.")
    out.append("")
    
    # 4. State Summaries
    state = issues.get("state_summaries", [])
    out.append(f"🗃️ **State Summary & Scaffold Mismatches** ({len(state)})")
    if state:
        for item in state:
            out.append(f"  - {item['message']}")
    else:
        out.append("  ✅ All state files and summaries are in sync.")
    out.append("")
    
    # 5. Lifecycle-Stuck
    stuck = issues.get("lifecycle_stuck", [])
    out.append(f"🛑 **Lifecycle-Stuck Items** ({len(stuck)})")
    if stuck:
        for item in stuck:
            out.append(f"  - {item['message']}")
    else:
        out.append("  ✅ No items are currently stuck in the lifecycle pipeline.")
    out.append("")
    
    out.append("=" * 45)
    if report["ok"]:
        out.append("🎉 **Vault is in PERFECT health!**")
    else:
        out.append("⚠️ **Data hygiene issues need attention to prevent vault rot!**")
        
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description="xAI Vault Data Health Checker")
    parser.add_argument("--json", action="store_true", help="Print output in JSON format")
    parser.add_argument("--sim-threshold", type=float, default=0.85, 
                        help="Similarity ratio threshold for duplicate titles (0.0 to 1.0, default 0.85)")
    parser.add_argument("--stale-draft-days", type=int, default=7,
                        help="Days before a low-confidence draft is considered stale (default 7)")
    args = parser.parse_args()
    
    report = run_checks(args.sim_threshold, args.stale_draft_days)
    
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_console_report(report))
        
    # Return exit code 0 even if issues are found, to act as warnings rather than build failures,
    # unless a JSON state file is completely corrupted.
    for issue in report["issues"].get("state_summaries", []):
        if issue["type"] == "json_corrupted":
            return 1
            
    return 0


if __name__ == "__main__":
    sys.exit(main())
