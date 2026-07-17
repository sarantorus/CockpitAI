"""
auto_loop.py — Full autonomous chain orchestrator
==================================================
must_try → PRD → Design → Plan → Implementation

This is the "self-improving autonomous loop" the user described in the project
goals. It uses adaptive selection, drafts all artifacts, scaffolds the
prototype, updates wiki state, and logs everything. Generated shell execution
is disabled by default.

Per-slug flow:
  1. Select (adaptive must_try policy, may return zero)
  2. Draft PRD  → xai/docs/prds/<slug>-PRD.md
  3. Draft Design → xai/docs/designs/<slug>-DESIGN.md
  4. Draft Plan → xai/docs/planning/<slug>-IMPL.md
  5. Implement → xai/implementation/<slug>/
  6. Update must_try status: in_progress
  7. Log to xai/log.md

Token-efficient:
- 2 LLM calls per slug (PRD synthesis + Design synthesis). Heuristics for the rest.
- Falls back gracefully if DeepSeek is unavailable.

Usage:
    python3 auto_loop.py                  # process all eligible
    python3 auto_loop.py --slug <slug>    # process one
    python3 auto_loop.py --top 1          # max one adaptive selection
    python3 auto_loop.py --no-implement   # draft docs but don't scaffold
    python3 auto_loop.py --execute-generated-shell  # explicitly run install.sh
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERMES = Path(__file__).resolve().parents[1].parent
XAI = HERMES / "xai"
SCRIPTS = XAI / "scripts"
MUST_TRY = XAI / "must_try"
LOG = XAI / "log.md"

sys.path.insert(0, str(SCRIPTS))
from draft_prd import draft_one as draft_prd_one, _log_action
from draft_design import draft_one as draft_design_one
from draft_planning import draft_one as draft_planning_one
from implement import implement_one as implement_scaffold
from select_next import rank_candidates, select_slugs
from adversarial_gate import review as adversarial_review, record_rejection


def select_next(limit: int = 1, min_score: float = 50.0, write: bool = True) -> list[str]:
    """Pick must_try slugs using adaptive use-case and benchmark policy."""
    return select_slugs(limit=limit, min_score=min_score, write=write)


def process_one(slug: str, run_implement: bool = True, install_timeout: int = 180,
                force: bool = False, execute_generated_shell: bool = False) -> dict:
    """Run the full chain for one slug. Returns a status report."""
    report = {
        "slug": slug,
        "prd": None, "design": None, "plan": None, "implementation": None,
        "install_exit": None, "gate": None,
        "errors": [],
    }
    print(f"\n[auto_loop] === {slug} ===", file=sys.stderr)

    # 1. PRD
    try:
        p = draft_prd_one(slug, force=force)
        report["prd"] = str(p.relative_to(XAI)) if p else None
    except Exception as e:
        report["errors"].append(f"prd: {e}")

    # 2. Design
    try:
        d = draft_design_one(slug, force=force)
        report["design"] = str(d.relative_to(XAI)) if d else None
    except Exception as e:
        report["errors"].append(f"design: {e}")

    # 3. Plan
    try:
        pl = draft_planning_one(slug, force=force)
        report["plan"] = str(pl.relative_to(XAI)) if pl else None
    except Exception as e:
        report["errors"].append(f"planning: {e}")

    # 3.5 Adversarial gate (adopted 2026-07-13, fit 85): one reasoning-tier
    # review attacks the drafted docs against the source idea BEFORE we spend
    # scaffold effort and flip the must_try status. Reject → chain stops here
    # and the issues land on the must_try page. Fails open only on infra
    # errors (reviewer offline / unparseable) — see adversarial_gate.py.
    if run_implement:
        try:
            gate = adversarial_review(slug)
            report["gate"] = {k: gate.get(k) for k in
                              ("verdict", "score", "one_line", "infra_ok")}
            if gate.get("verdict") == "reject":
                record_rejection(slug, gate)
                report["errors"].append(f"gate: rejected — {gate.get('one_line', '')}")
                print(f"[auto_loop] {slug}: GATE REJECTED — {gate.get('one_line')}",
                      file=sys.stderr)
                return report
        except Exception as e:
            report["gate"] = {"verdict": "pass", "infra_ok": False}
            print(f"[auto_loop] gate crashed ({e}) — failing open", file=sys.stderr)

    # 4. Implementation
    if run_implement:
        try:
            out = implement_scaffold(slug, run=execute_generated_shell, install_timeout=install_timeout)
            if out:
                report["implementation"] = str(out.relative_to(XAI))
        except Exception as e:
            report["errors"].append(f"implement: {e}")

    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="process one slug")
    ap.add_argument("--top", type=int, default=1, help="how many to process (default 1)")
    ap.add_argument("--min-score", type=float, default=50.0, help="minimum adaptive score")
    ap.add_argument("--all", action="store_true", help="process all eligible")
    ap.add_argument("--no-implement", action="store_true", help="draft docs only, no scaffold")
    ap.add_argument("--install-timeout", type=int, default=180, help="seconds for install.sh")
    ap.add_argument("--execute-generated-shell", action="store_true",
                    help="run generated install.sh; default is scaffold-only")
    ap.add_argument("--force", action="store_true", help="overwrite existing artifacts")
    ap.add_argument("--dry-run", action="store_true", help="show plan, don't run")
    args = ap.parse_args()

    if args.slug:
        slugs = [args.slug]
    elif args.all:
        slugs = select_next(limit=9999, min_score=args.min_score, write=not args.dry_run)[:args.top]
    else:
        slugs = select_next(limit=args.top, min_score=args.min_score, write=not args.dry_run)

    if not slugs:
        print("[auto_loop] no eligible adaptive selections", file=sys.stderr)
        print(json.dumps({
            "would_process": [],
            "no_implement": args.no_implement,
            "min_score": args.min_score,
            "candidates": rank_candidates(min_score=args.min_score, write=not args.dry_run),
        }, indent=2))
        return

    print(f"[auto_loop] processing {len(slugs)} slug(s): {slugs}", file=sys.stderr)

    if args.dry_run:
        print(json.dumps({
            "would_process": slugs,
            "no_implement": args.no_implement,
            "execute_generated_shell": args.execute_generated_shell,
            "min_score": args.min_score,
            "candidates": rank_candidates(min_score=args.min_score, write=not args.dry_run),
        }, indent=2))
        return

    results = []
    for s in slugs:
        r = process_one(s,
                        run_implement=not args.no_implement,
                        install_timeout=args.install_timeout,
                        force=args.force,
                        execute_generated_shell=args.execute_generated_shell)
        results.append(r)

    # Summary
    print("\n" + "=" * 60, file=sys.stderr)
    print(f"[auto_loop] DONE — {len(results)} processed", file=sys.stderr)
    for r in results:
        err_count = len(r["errors"])
        print(f"  {r['slug']}: prd={'✓' if r['prd'] else '✗'} "
              f"design={'✓' if r['design'] else '✗'} "
              f"plan={'✓' if r['plan'] else '✗'} "
              f"impl={'✓' if r['implementation'] else '✗'} "
              f"errs={err_count}", file=sys.stderr)
    print("=" * 60, file=sys.stderr)

    # Print JSON summary
    print(json.dumps({"processed": results, "count": len(results)}, indent=2))


if __name__ == "__main__":
    main()
