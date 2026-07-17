"""
daily_process.py — Orchestrator for the xAI knowledge base
============================================================

Unified feed from X + 4 trending sources (HN, GitHub, HF, arXiv). The trending
fetchers are off by default; enable with --trending-hn / --trending-gh /
--trending-hf / --trending-arxiv or --trending-all for all four.

Pipeline:
  1. fetch_x_bookmarks() — uses twitter-openapi-python
  1.5 fetch trending sources — ingest_trending.py (off by default)
  2. classify_bookmarks.py — L1 (heuristic) + L2 (DeepSeek → MiniMax fallback)
                              (system prompt is injected with USER CONTEXT from
                              ~/.xai_user_state.json if fresh, so the LLM knows
                              what you're focusing on this week)
  3. score_bookmarks.py — engagement + GH stars + MiniMax relevance+mac_fit
                           (+30 composite boost for trending-source items)
                           (USER CONTEXT also injected into the relevance prompt)
  3.5 promote_to_must_try — score-based override for items that meet
      relevance>=75 AND mac_fit>=80 thresholds but the classifier missed
      (X-bookmark tiebreaker +5, capped at 5 per run to avoid runaway growth)
      Honors the user's `avoid` list from morning_state (skips matching items)
  4. fetch_media.py — download tweet images for hero treatment
  5. extract_knowledge.py — DeepSeek research → knowledge/<slug>.md
  6. extract_implementation.py — DeepSeek → implementation/<slug>.md
  7. extract_must_try.py — DeepSeek priority → must_try/<slug>.md
                            (USER CONTEXT injected; bias to focus, demote avoid)
  8. update_index.py — refresh xai/index.md with all new pages
  9. auto_loop.py — adaptive must_try → PRD → Design → Plan → Scaffold
  10. log action to xai/log.md
  11. report to stdout (Telegram-friendly)

User state is collected by cron/ask_morning.sh (Telegram questionnaire at
~6:55am) and cron/parse_morning.sh (parses the reply). Both live in
~/.hermes/cron/ and write ~/.xai_user_state.json. The pipeline reads it
lazily and tolerates missing/stale/empty state — a missed morning never
breaks the run.

Usage:
    python3 daily_process.py [--count 25] [--dry-run]
    python3 daily_process.py --auto-loop-top 1  # maximum adaptive picks (default 1)
    python3 daily_process.py --skip-auto-loop   # disable step 9
    python3 daily_process.py --trending-all     # enable HN+GH+HF+arXiv (10 each)
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

# Repo paths
HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
RAW = XAI / "raw" / "assets"
LOG = XAI / "log.md"
INDEX = XAI / "index.md"
CHANGELOG = XAI / "CHANGELOG.md"

# Add xai/ to sys.path so we can import catchup after the vault migration.
sys.path.insert(0, str(XAI))
sys.path.insert(0, str(HERMES / "venv_x" / "lib" / "python3.11" / "site-packages"))

# Load env
ENV_PATH = Path(os.environ.get("XAI_ENV") or (Path(__file__).resolve().parents[1] / ".env"))
if ENV_PATH.exists():
    for line in ENV_PATH.read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def fetch_bookmarks(count: int, incremental: bool = True) -> list[dict]:
    """Step 1: fetch from X via the existing catchup.py helper.

    incremental=True (default): only return bookmarks newer than the last run
    (high-water-mark in knowledge/_bookmark_state.json).
    incremental=False: full fetch, ignores state (used by --full-fetch / --backfill).
    """
    from catchup import fetch_x_bookmarks
    return fetch_x_bookmarks(count, incremental=incremental)


def run_script(name: str, *args) -> int:
    """Run a script in xai/scripts/ and return exit code."""
    cmd = [sys.executable, str(SCRIPTS / name), *args]
    print(f"[daily] $ {' '.join(cmd)}", file=sys.stderr)
    return subprocess.call(cmd)


def update_index() -> int:
    """Refresh xai/index.md with all current pages. Returns count of wiki pages."""
    from update_index import build_index
    INDEX.write_text(build_index())
    total = 0
    for sub in ["knowledge", "implementation", "must_try"]:
        d = XAI / sub
        total += len(list(d.glob("*.md"))) if d.exists() else 0
    return total


# Thresholds for score-based promotion to must_try. The classifier (DeepSeek) can
# miss obvious "this is runnable, do it this week" items — e.g. first-person
# reports like "I just got Gemma 4 12B running on my 24GB MacBook Pro" get
# classified as knowledge because the prompt example "personal experience"
# maps to that bucket. The score formula already captures what we want
# (M3 says relevance is high + mac_fit is high), so we promote on those signals
# when the classifier passed on them.
MUST_TRY_PROMOTE_RELEVANCE = 75   # M3 relevance >= this
MUST_TRY_PROMOTE_MAC_FIT = 80     # M3 mac_fit >= this
MUST_TRY_PROMOTE_MAX_PER_RUN = 5  # hard cap so auto_loop doesn't explode
MUST_TRY_PROMOTE_X_BOOST = 5      # X-bookmark tiebreaker: user explicitly saved = +5
TRENDING_SOURCES_FOR_BOOST = {"hackernews", "github", "huggingface", "arxiv"}


def promote_to_must_try(scored_path: Path, dry_run: bool = False) -> int:
    """Step 3.5: promote high-signal items to must_try based on score thresholds.

    Reads scored.json, mutates classification.bucket for items that meet the
    thresholds (relevance >= MUST_TRY_PROMOTE_RELEVANCE and mac_fit >=
    MUST_TRY_PROMOTE_MAC_FIT) and aren't already must_try, capped at
    MUST_TRY_PROMOTE_MAX_PER_RUN. X-bookmarks get a small tiebreaker boost
    (the user explicitly saved them, which is a stronger signal than
    "trending-source algorithm said this is hot"). Writes the updated JSON
    back to scored_path so downstream extractors (step 7) see the new bucket.

    Returns the number of items promoted.
    """
    with scored_path.open() as f:
        items = json.load(f)

    # Load user state for the avoid filter. Tolerant: silently no-op if missing.
    avoid_list: list[str] = []
    try:
        from morning_state import is_fresh, load_state, matches_avoid
        state = load_state()
        if is_fresh(state):
            avoid_list = state.get("avoid", []) or []
    except ImportError:
        pass

    candidates = []
    skipped_avoid = 0
    for t in items:
        bucket = (t.get("classification") or {}).get("bucket")
        if bucket == "must_try":
            continue
        # Skip items that match the user's avoid list (e.g. "@openai", "saas")
        if avoid_list and matches_avoid(t, avoid_list):
            skipped_avoid += 1
            continue
        score = t.get("score") or {}
        relevance = score.get("relevance", 0)
        mac_fit = score.get("mac_fit", 0)
        if relevance >= MUST_TRY_PROMOTE_RELEVANCE and mac_fit >= MUST_TRY_PROMOTE_MAC_FIT:
            source = t.get("source")
            is_x = source is None or source == "x" or source == "twitter"
            x_boost = MUST_TRY_PROMOTE_X_BOOST if is_x else 0
            # Sort key: combined score + x_boost (desc), then relevance (desc)
            candidates.append(((relevance + mac_fit + x_boost, relevance), t, x_boost))

    # Sort descending by combined score
    candidates.sort(key=lambda x: x[0], reverse=True)
    promoted = []
    for _, t, xb in candidates[:MUST_TRY_PROMOTE_MAX_PER_RUN]:
        old_bucket = t["classification"]["bucket"]
        t["classification"]["bucket"] = "must_try"
        t["classification"]["promoted_from"] = old_bucket
        t["classification"]["promotion_reason"] = (
            f"score>=threshold: relevance={t['score']['relevance']}, "
            f"mac_fit={t['score']['mac_fit']}"
            f"{f' (+{xb} X-bookmark boost)' if xb else ''} "
            f"(max per run={MUST_TRY_PROMOTE_MAX_PER_RUN})"
        )
        promoted.append(t)

    if promoted and not dry_run:
        with scored_path.open("w") as f:
            json.dump(items, f, indent=2, default=str)

    for t in promoted:
        text = (t.get("text") or "")[:60]
        print(f"  promote→must_try: rel={t['score']['relevance']:3.0f} "
              f"mac={t['score']['mac_fit']:3.0f} from {t['classification'].get('promoted_from', '?'):13s} "
              f"{text}", file=sys.stderr)

    if skipped_avoid:
        print(f"  skipped {skipped_avoid} items matching avoid list: {avoid_list}",
              file=sys.stderr)

    return len(promoted)


def append_log(action: str, subject: str, files: list[str] | None = None) -> None:
    """Append an entry to xai/log.md."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    entry = f"\n## [{timestamp}] {action} | {subject}\n"
    if files:
        for f in files[:15]:
            entry += f"- {f}\n"
        if len(files) > 15:
            entry += f"- ... and {len(files) - 15} more\n"
    with LOG.open("a") as f:
        f.write(entry)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=25, help="bookmarks to fetch (default 25)")
    ap.add_argument("--full-fetch", action="store_true",
                    help="ignore incremental state and re-fetch the full count window (for backfills)")
    ap.add_argument("--dry-run", action="store_true", help="don't write files")
    ap.add_argument("--skip-fetch", action="store_true", help="use cached bookmarks.json")
    ap.add_argument("--skip-extract", action="store_true", help="stop after classification+scoring")
    ap.add_argument("--auto-loop-top", type=int, default=1,
                    help="maximum adaptive must_try picks per run (default 1, 0 to disable)")
    ap.add_argument("--auto-loop-min-score", type=float, default=50.0,
                    help="minimum adaptive selection score (default 50)")
    ap.add_argument("--skip-auto-loop", action="store_true",
                    help="skip step 9 (auto_loop)")
    ap.add_argument("--install-timeout", type=int, default=300,
                    help="seconds for install.sh (default 300)")
    ap.add_argument("--execute-generated-shell", action="store_true",
                    help="run generated install.sh during auto_loop scaffolding")
    # Trending sources (step 1.5). All off by default; opt-in individually or via --trending-all.
    ap.add_argument("--trending-hn", action="store_true", help="fetch HN front page")
    ap.add_argument("--trending-gh", action="store_true", help="fetch GitHub trending")
    ap.add_argument("--trending-hf", action="store_true", help="fetch HF trending models")
    ap.add_argument("--trending-arxiv", action="store_true", help="fetch arXiv recent papers")
    ap.add_argument("--trending-hn-count", type=int, default=10, help="max HN items (default 10)")
    ap.add_argument("--trending-gh-count", type=int, default=10, help="max GitHub items (default 10)")
    ap.add_argument("--trending-hf-count", type=int, default=10, help="max HF items (default 10)")
    ap.add_argument("--trending-arxiv-count", type=int, default=10, help="max arXiv items (default 10)")
    ap.add_argument("--trending-all", action="store_true",
                    help="enable all 4 trending sources (convenience for cron)")
    # Quiz generation (step 7.5). Off by default to keep daily cost low;
    # enable via --with-quiz when you want fresh quizzes. Re-running on the
    # same page is a no-op (extract_quiz.py caches in knowledge/_quizzes/).
    ap.add_argument("--with-quiz", action="store_true",
                    help="generate quizzes for newly-written pages (step 7.5)")
    ap.add_argument("--quiz-force", action="store_true",
                    help="regenerate quizzes even if cached (use sparingly)")
    ap.add_argument("--quiz-limit", type=int, default=0,
                    help="cap on quizzes generated per run (0 = no cap)")
    # Assessment step (step 8.5). Off by default; opt-in via --with-assess.
    # Runs agentic assess() calls (~60-120s each) on the top-N highest-signal
    # items of the run. NEVER runs under --dry-run (just logs "would assess N").
    ap.add_argument("--with-assess", action="store_true",
                    help="run assessment step 8.5 on top-N high-signal pages")
    ap.add_argument("--assess-top", type=int, default=8,
                    help="max items to assess per run (default 8)")
    ap.add_argument("--skip-reddit", action="store_true",
                    help="skip the Reddit→trends bridge in the assess step (8.5)")
    args = ap.parse_args()

    # Expand --trending-all into the 4 individual flags
    if args.trending_all:
        args.trending_hn = args.trending_gh = args.trending_hf = args.trending_arxiv = True

    print("=" * 60, file=sys.stderr)
    print(f"[daily] xAI daily process — {datetime.now().isoformat()}", file=sys.stderr)
    print(f"[daily] count={args.count} dry_run={args.dry_run}", file=sys.stderr)
    print("=" * 60, file=sys.stderr)

    # Working dir for intermediate files
    work = Path(tempfile.mkdtemp(prefix="xai_"))
    bookmarks_path = work / "bookmarks.json"
    classified_path = work / "classified.json"
    scored_path = work / "scored.json"

    # Step 1: Fetch
    print("\n[1/9] Fetching X bookmarks...", file=sys.stderr)
    if args.skip_fetch and bookmarks_path.exists():
        bookmarks = json.loads(bookmarks_path.read_text())
    else:
        incremental = not args.full_fetch
        if args.full_fetch:
            print("  [full-fetch] incremental state ignored", file=sys.stderr)
        bookmarks = fetch_bookmarks(args.count, incremental=incremental)
        bookmarks_path.write_text(json.dumps(bookmarks, indent=2, default=str))
    print(f"  → {len(bookmarks)} bookmarks", file=sys.stderr)

    # Step 1.5: Trending sources (off by default; opt-in via --trending-hn/gh/hf/arxiv or --trending-all)
    if args.trending_hn or args.trending_gh or args.trending_hf or args.trending_arxiv:
        print("\n[1.5/9] Fetching trending sources...", file=sys.stderr)
        from ingest_trending import (
            fetch_hn_trending, fetch_github_trending,
            fetch_hf_trending, fetch_arxiv_trending,
            dedupe_by_url,
        )
        trending_items: list[dict] = []
        if args.trending_hn:
            hn = fetch_hn_trending(args.trending_hn_count)
            print(f"  → HN: {len(hn)} items", file=sys.stderr)
            trending_items.extend(hn)
        if args.trending_gh:
            gh = fetch_github_trending(args.trending_gh_count)
            print(f"  → GitHub: {len(gh)} items", file=sys.stderr)
            trending_items.extend(gh)
        if args.trending_hf:
            hf = fetch_hf_trending(args.trending_hf_count)
            print(f"  → HF: {len(hf)} items", file=sys.stderr)
            trending_items.extend(hf)
        if args.trending_arxiv:
            ax = fetch_arxiv_trending(args.trending_arxiv_count)
            print(f"  → arXiv: {len(ax)} items", file=sys.stderr)
            trending_items.extend(ax)
        # Dedup by URL against existing X bookmarks (and within trending_items themselves)
        fresh = dedupe_by_url(trending_items, bookmarks)
        dropped = len(trending_items) - len(fresh)
        print(f"  → {len(fresh)} fresh items after dedup (dropped {dropped} duplicates)",
              file=sys.stderr)
        bookmarks.extend(fresh)
        # Persist the augmented set so downstream steps (and --skip-fetch) see it
        bookmarks_path.write_text(json.dumps(bookmarks, indent=2, default=str))

    # Step 2: Classify
    print("\n[2/9] Classifying (heuristic + DeepSeek → MiniMax)...", file=sys.stderr)
    if run_script("classify_bookmarks.py", "--in", str(bookmarks_path), "--out", str(classified_path)) != 0:
        print("[daily] classify failed", file=sys.stderr)
        sys.exit(1)

    # Step 3: Score
    print("\n[3/9] Scoring (engagement + GH + MiniMax relevance+mac_fit)...", file=sys.stderr)
    if run_script("score_bookmarks.py", "--in", str(classified_path), "--out", str(scored_path)) != 0:
        print("[daily] score failed", file=sys.stderr)
        sys.exit(1)

    # Step 3.5: Promote high-signal items to must_try based on M3 scores.
    # Classifier (DeepSeek) can miss obvious "this is runnable" tweets; the
    # score formula captures the signal we want. Cap at 3 per run to avoid
    # runaway growth. Mutates scored.json in place.
    print("\n[3.5/9] Promoting high-signal items to must_try (score threshold)...", file=sys.stderr)
    n_promoted = promote_to_must_try(scored_path, dry_run=args.dry_run)
    print(f"  → {n_promoted} promoted", file=sys.stderr)

    if args.dry_run or args.skip_extract:
        print("\n[daily] dry-run / skip-extract — stopping here", file=sys.stderr)
        print(f"  → bookmarks: {bookmarks_path}", file=sys.stderr)
        print(f"  → classified: {classified_path}", file=sys.stderr)
        print(f"  → scored: {scored_path}", file=sys.stderr)
        if args.with_assess:
            print(f"  [8.5] would assess top-{args.assess_top} items (skipped under --dry-run)", file=sys.stderr)
        return

    # Persist scored bookmarks to permanent location for the UI /api/bookmarks endpoint.
    # MERGE/UPSERT by id into the existing archive — never overwrite (a small run
    # must not shrink the 500-item archive to its own batch). Source of truth for
    # cockpit images (media_urls, thumbnail, og_image).
    scored_permanent = XAI / "knowledge" / "_scored_bookmarks.json"
    try:
        new_items = json.loads(Path(scored_path).read_text())
        existing = []
        if scored_permanent.exists():
            try:
                existing = json.loads(scored_permanent.read_text())
            except Exception:
                existing = []
        by_id = {}
        for it in existing:
            if it.get("id"):
                by_id[str(it["id"])] = it
        for it in new_items:           # newer scores win
            if it.get("id"):
                by_id[str(it["id"])] = it
        merged = sorted(
            by_id.values(),
            key=lambda x: -(x.get("score", {}).get("total", 0) if isinstance(x.get("score"), dict) else 0),
        )[:1000]                       # cap, keep highest-scored
        scored_permanent.write_text(json.dumps(merged, indent=2))
        print(f"  → scored bookmarks merged → {len(merged)} total "
              f"(+{len(new_items)} from this run) in {scored_permanent.relative_to(XAI)}", file=sys.stderr)
    except Exception as _e:
        print(f"  [warn] could not persist scored bookmarks: {_e}", file=sys.stderr)

    # Step 4: Fetch media
    print("\n[4/9] Fetching tweet media...", file=sys.stderr)
    run_script("fetch_media.py", "--in", str(scored_path), "--out-dir", str(RAW))

    # Step 5: Extract knowledge
    print("\n[5/9] Extracting knowledge entries...", file=sys.stderr)
    run_script("extract_knowledge.py", "--in", str(scored_path), "--out-dir", str(XAI / "knowledge"), "--force")

    # Step 6: Extract implementation
    print("\n[6/9] Extracting implementation entries...", file=sys.stderr)
    run_script("extract_implementation.py", "--in", str(scored_path), "--out-dir", str(XAI / "implementation"), "--force")

    # Step 7: Extract must-try
    print("\n[7/9] Extracting must-try entries...", file=sys.stderr)
    run_script("extract_must_try.py", "--in", str(scored_path), "--out-dir", str(XAI / "must_try"), "--force")

    # Step 7.5: Generate quizzes for newly-written pages (3-stage auto-research).
    # Off by default; opt-in with --with-quiz. extract_quiz.py is idempotent —
    # re-running on a page that already has a cached quiz is a no-op unless
    # --quiz-force is also passed.
    if args.with_quiz:
        print("\n[7.5/9] Generating quizzes (3-stage auto-research)...", file=sys.stderr)
        try:
            from extract_quiz import generate_quiz, collect_wiki_pages, QUIZ_DIR
            pages = collect_wiki_pages()
            if args.quiz_limit:
                pages = pages[: args.quiz_limit]
            n_ok = n_skip = n_fail = 0
            for p in pages:
                out = QUIZ_DIR / f"{p.stem}.json"
                if out.exists() and not args.quiz_force:
                    n_skip += 1
                    continue
                print(f"  → {p.name}", file=sys.stderr)
                r = generate_quiz(p, force=args.quiz_force)
                if r is not None:
                    n_ok += 1
                else:
                    n_fail += 1
            print(f"  → quizzes: ok={n_ok} skipped={n_skip} failed={n_fail}", file=sys.stderr)
            append_log("quiz", f"generated {n_ok} quizzes ({n_fail} failed)")
        except Exception as e:
            print(f"[daily] step 7.5 (quiz) failed: {e}", file=sys.stderr)
            # Don't fail the whole pipeline — quiz is best-effort
    else:
        print("\n[7.5/9] Quiz generation skipped (pass --with-quiz to enable).", file=sys.stderr)

    # Step 8: Update index + log
    print("\n[8/8] Updating index + log...", file=sys.stderr)
    total_pages = update_index()
    written_files = []
    for sub in ["knowledge", "implementation", "must_try"]:
        written_files += [str(p.relative_to(XAI)) for p in (XAI / sub).glob("*.md")]
    append_log("ingest", f"{len(bookmarks)} bookmarks processed", written_files)

    # Step 8.2: Connect the graph — link today's new (orphan) pages into the
    # vault via mutual Related links (zero-LLM, idempotent, owner-approved
    # bulk policy 2026-06-09). Best-effort: a failure never blocks the run.
    if not args.dry_run:
        try:
            from apply_wikilinks import apply as _apply_links
            link_report = _apply_links()
            print(f"[8.2] apply_wikilinks: linked={link_report.get('linked')} "
                  f"edited={link_report.get('pages_edited')}", file=sys.stderr)
        except Exception as e:
            print(f"[daily] step 8.2 (apply_wikilinks) failed: {e}", file=sys.stderr)

    # Step 8.5: Assessment — assess today's NEW bookmarks (inbox-driven, skill-first).
    # Uses assess_source --inbox under the hood so the agent follows web links.
    # Agentic calls (~120-240s each). NEVER under --dry-run (gate checked above).
    if args.with_assess:
        print(f"\n[8.5/9] Assessment: inbox-driven, skill-first, top-{args.assess_top} new bookmarks...", file=sys.stderr)
        try:
            from assess_source import (
                assess,
                _inbox_items_from_trends,
                _rank_inbox_items,
                _already_assessed_keys,
                _source_from_inbox_item,
            )

            # P6: bridge Reddit posts into _trends.json BEFORE building the inbox,
            # so Reddit reaches the SAME assessor as X bookmarks (ranked below X).
            # Self-fetches via app-only OAuth; fail-soft (no creds / 401 → skip).
            if not args.skip_reddit:
                try:
                    import reddit_to_trends
                    r = reddit_to_trends.merge_into_trends()
                    print(f"  → reddit bridge: merged {r.get('merged', 0)} post(s) "
                          f"into _trends.json", file=sys.stderr)
                except Exception as e:
                    print(f"[daily] reddit bridge skipped (non-fatal): {e}", file=sys.stderr)

            # Primary path: use today's new bookmarks (items from this run) as candidates.
            # Build a set of tweet-ids / urls from bookmarks fetched this run.
            today_bookmark_ids: set[str] = set()
            today_bookmark_urls: set[str] = set()
            for bm in bookmarks:
                uid = bm.get("id") or bm.get("tweet_id") or ""
                burl = bm.get("url") or bm.get("tweet_url") or ""
                if uid:
                    today_bookmark_ids.add(str(uid))
                if burl:
                    today_bookmark_urls.add(burl)

            inbox_items = _inbox_items_from_trends()

            # Filter to today's new bookmarks if we can match them; else fall back to all inbox
            today_inbox: list[dict] = []
            if today_bookmark_ids or today_bookmark_urls:
                for it in inbox_items:
                    it_id = str(it.get("id") or "")
                    it_url = it.get("url") or ""
                    if it_id in today_bookmark_ids or it_url in today_bookmark_urls:
                        today_inbox.append(it)

            # Fallback: if no today-match (e.g. incremental already saw them), use full inbox
            pool = today_inbox if today_inbox else inbox_items

            # Rank: skill-first, bookmark-first, trend_score desc; dedup already-assessed
            ranked = _rank_inbox_items(pool, skill_only=True)
            already = _already_assessed_keys()
            ranked = [
                it for it in ranked
                if it.get("id") not in already and it.get("url") not in already
            ]
            top_items_inbox = ranked[:args.assess_top]

            print(f"  → today's bookmarks: {len(today_inbox)} matched in inbox; "
                  f"fallback pool: {len(pool)}; after dedup+rank: {len(top_items_inbox)}",
                  file=sys.stderr)

            n_ok = n_fail = 0
            for item in top_items_inbox:
                source_dict = _source_from_inbox_item(item)
                slug = source_dict["slug"]
                print(f"  → assessing inbox item {slug!r} | {item.get('url','')[:80]}...", file=sys.stderr)
                try:
                    result = assess(source_dict, top_n=3, task_threshold=60)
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
                        print(f"    {slug} → type={typ} → {proj_intv} | link={src_link}", file=sys.stderr)
                        n_ok += 1
                    else:
                        print(f"    {slug} → assessment failed (ok=False)", file=sys.stderr)
                        n_fail += 1
                except Exception as e:
                    print(f"    {slug} → assess() raised: {e}", file=sys.stderr)
                    n_fail += 1

            print(f"  → assess: ok={n_ok} failed={n_fail}", file=sys.stderr)
            append_log("assess", f"assessed {n_ok}/{len(top_items_inbox)} inbox items (failed={n_fail})")
        except Exception as e:
            print(f"[daily] step 8.5 (assess) failed: {e}", file=sys.stderr)
            # Don't fail the whole pipeline — assess is best-effort
    else:
        if not args.with_assess:
            pass  # flag not set — quiet skip
        # (dry-run guard handled before this block is ever reached)

    # Step 8.6: Backlog triage + deep-assess (only with --with-assess).
    # One fast triage call queues the unassessed backlog; the top 2 queued
    # items get a full agentic assessment per run → whole backlog gets
    # project fits within weeks at ~zero marginal cost. Dedup-by-source in
    # assess() prevents re-judging twins. Best-effort.
    if args.with_assess and not args.dry_run:
        try:
            from triage_backlog import triage, assess_top
            tr = triage()
            ar = assess_top(2)
            print(f"[8.6] backlog triage: queued={tr.get('queued', 0)} "
                  f"assessed={ar.get('assessed', 0)} "
                  f"remaining={ar.get('queue_remaining', '?')}", file=sys.stderr)
        except Exception as e:
            print(f"[daily] step 8.6 (backlog triage) failed: {e}", file=sys.stderr)

    # Step 9: Auto-loop — adaptive must_try → PRD → Design → Plan → Scaffold
    if not args.skip_auto_loop and args.auto_loop_top > 0:
        print(f"\n[9/9] Auto-loop: adaptive max {args.auto_loop_top} must_try -> PRD -> scaffold...", file=sys.stderr)
        try:
            from auto_loop import process_one, select_next
            slugs = select_next(limit=args.auto_loop_top, min_score=args.auto_loop_min_score)
            for s in slugs:
                report = process_one(s, run_implement=True,
                                     install_timeout=args.install_timeout,
                                     execute_generated_shell=args.execute_generated_shell)
                # Collect newly written files for the log
                for k in ("prd", "design", "plan", "implementation"):
                    if report.get(k):
                        written_files.append(report[k])
            append_log("auto_loop", f"processed {len(slugs)} must_try: {slugs}",
                       [r for r in [report.get("implementation")] if r])
        except Exception as e:
            print(f"[daily] auto_loop failed: {e}", file=sys.stderr)
            # Don't fail the whole pipeline — auto_loop is best-effort
    else:
        print("\n[9/9] Auto-loop skipped.", file=sys.stderr)

    # Summary
    summary = {
        "bookmarks": len(bookmarks),
        "indexed_pages": total_pages,
        "buckets": {},
    }
    for sub in ["knowledge", "implementation", "must_try"]:
        d = XAI / sub
        summary["buckets"][sub] = len(list(d.glob("*.md"))) if d.exists() else 0
    summary["artifacts"] = {
        "prds": len(list((XAI / "docs" / "prds").glob("*.md"))) if (XAI / "docs" / "prds").exists() else 0,
        "designs": len(list((XAI / "docs" / "designs").glob("*.md"))) if (XAI / "docs" / "designs").exists() else 0,
        "plans": len(list((XAI / "docs" / "planning").glob("*.md"))) if (XAI / "docs" / "planning").exists() else 0,
        "implementations": len(list((XAI / "implementation").iterdir())) if (XAI / "implementation").exists() else 0,
    }

    print("\n" + "=" * 60, file=sys.stderr)
    print(f"[daily] DONE", file=sys.stderr)
    print(f"  bookmarks: {summary['bookmarks']}", file=sys.stderr)
    print(f"  pages: {summary['indexed_pages']} (K={summary['buckets']['knowledge']} I={summary['buckets']['implementation']} M={summary['buckets']['must_try']})", file=sys.stderr)
    print(f"  artifacts: PRDs={summary['artifacts']['prds']} Designs={summary['artifacts']['designs']} Plans={summary['artifacts']['plans']} Implementations={summary['artifacts']['implementations']}", file=sys.stderr)
    print(f"  index: {INDEX}", file=sys.stderr)
    print("=" * 60, file=sys.stderr)

    # Print JSON summary for Telegram
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    import re  # late import for update_index
    main()
