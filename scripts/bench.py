"""
bench.py — Non-executing benchmark and skip recorder
====================================================

This is the first feedback-loop layer for xAI. It does not run generated
commands. It records whether an experiment has complete scaffold artifacts,
how much disk it uses, whether execution was allowed, and why it was skipped.

Outputs:
  - knowledge/_benchmarks.json
  - knowledge/leaderboard.md
"""
import argparse
import json
from datetime import datetime
import os
from pathlib import Path

XAI = Path(__file__).resolve().parents[1]
IMPL = XAI / "implementation"
KNOWLEDGE = XAI / "knowledge"
BENCHMARKS = KNOWLEDGE / "_benchmarks.json"
LEADERBOARD = KNOWLEDGE / "leaderboard.md"
MUST_TRY = XAI / "must_try"

# Scaffold file contract: single source of truth shared with
# implement.py and check.py. Imported from scaffold_contract so the
# three stay in sync by construction. See scripts/scaffold_contract.py
# for the rationale and the canonical list.
try:
    from scaffold_contract import REQUIRED_SCAFFOLD_FILES  # noqa: F401
except Exception:
    # Fallback for environments where scaffold_contract cannot be
    # imported (should not happen in normal xai runs since bench.py
    # and scaffold_contract.py are siblings in scripts/).
    REQUIRED_SCAFFOLD_FILES = {
        "README.md", "install.sh", "test.sh", "run.sh",
        "meta.json", "result.log", "manifest.json", "skip.json",
        "REVIEW.md", "DIFF.md",
    }


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def directory_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def validate_scaffold(path: Path) -> tuple[bool, list[str]]:
    present = {p.name for p in path.iterdir() if p.is_file()}
    missing = sorted(REQUIRED_SCAFFOLD_FILES - present)
    errors = [f"missing {name}" for name in missing]
    for executable in ["install.sh", "test.sh", "run.sh"]:
        p = path / executable
        if p.exists() and not (p.stat().st_mode & 0o111):
            errors.append(f"{executable} not executable")
    return not errors, errors


def classify_experiment(meta: dict, slug: str) -> str:
    text = " ".join([
        slug,
        str(meta.get("title", "")),
        str(meta.get("language", "")),
        str(meta.get("sources", "")),
    ]).lower()
    if any(term in text for term in ["gguf", "gemma", "mlx", "ollama", "llama", "model"]):
        return "local_model"
    if any(term in text for term in ["voice", "asr", "dictation", "whisper", "parakeet"]):
        return "voice"
    if any(term in text for term in ["tree", "component", "ui", "design"]):
        return "agent_software"
    return "agent_software"


def score_record(record: dict) -> int:
    score = 0
    if record["scaffold_complete"]:
        score += 30
    if record["execution_allowed"] is False:
        score += 10
    if record["skip_recorded"]:
        score += 20
    if record["category"] == "agent_software":
        score += 20
    if record["category"] == "local_model" and record.get("mac_fit_numeric", 0) >= 70:
        score += 20
    return min(score, 100)


def mac_fit_numeric(meta: dict) -> int:
    raw = str(meta.get("mac_fit", "0"))
    digits = "".join(ch for ch in raw.split("/", 1)[0] if ch.isdigit())
    return int(digits) if digits else 0


def record_one(slug: str) -> dict:
    path = IMPL / slug
    if not path.exists() or not path.is_dir():
        raise FileNotFoundError(f"implementation/{slug} does not exist")

    meta = load_json(path / "meta.json", {})
    manifest = load_json(path / "manifest.json", {})
    skip = load_json(path / "skip.json", {})
    complete, errors = validate_scaffold(path)
    category = classify_experiment(meta, slug)
    record = {
        "slug": slug,
        "recorded_at": datetime.now().isoformat(),
        "category": category,
        "title": meta.get("title", slug),
        "status": meta.get("status", "unknown"),
        "priority": meta.get("priority", "?"),
        "score": meta.get("score", 0),
        "mac_fit": meta.get("mac_fit", "?"),
        "mac_fit_numeric": mac_fit_numeric(meta),
        "disk_bytes": directory_bytes(path),
        "scaffold_complete": complete,
        "scaffold_errors": errors,
        "execution_allowed": manifest.get("execution_allowed", False),
        "install_attempted": False,
        "verification_result": "not_run",
        "skip_recorded": bool(skip),
        "skip_reason": skip.get("reason", ""),
        "benchmark_type": "scaffold_safety",
    }
    record["ranking_score"] = score_record(record)
    return record


def load_benchmarks() -> dict:
    return load_json(BENCHMARKS, {"schema_version": 1, "updated": None, "records": []})


def save_record(record: dict) -> dict:
    data = load_benchmarks()
    records = [r for r in data.get("records", []) if r.get("slug") != record["slug"]]
    records.append(record)
    records.sort(key=lambda r: (r.get("ranking_score", 0), r.get("recorded_at", "")), reverse=True)
    data["schema_version"] = 1
    data["updated"] = datetime.now().isoformat()
    data["records"] = records
    BENCHMARKS.write_text(json.dumps(data, indent=2) + "\n")
    return data


def render_leaderboard(data: dict) -> str:
    lines = [
        "---",
        "title: xAI Experiment Leaderboard",
        f"created: {datetime.now().date().isoformat()}",
        f"updated: {datetime.now().date().isoformat()}",
        "type: summary",
        "bucket: knowledge",
        "tags: [ai, agents, eval, tooling]",
        "sources: [benchmark:_benchmarks]",
        "confidence: high",
        "---",
        "",
        "# xAI Experiment Leaderboard",
        "",
        "> Non-executing scaffold and safety benchmark. Generated by `scripts/bench.py`.",
        "",
    ]
    records = data.get("records", [])
    if not records:
        lines.append("No benchmark records yet.")
        return "\n".join(lines) + "\n"

    by_category: dict[str, list[dict]] = {}
    for record in records:
        by_category.setdefault(record.get("category", "unknown"), []).append(record)

    for category in sorted(by_category):
        lines.extend([f"## {category.replace('_', ' ').title()}", ""])
        lines.append("| Rank | Experiment | Score | Status | Mac Fit | Scaffold | Skip Reason |")
        lines.append("|---:|---|---:|---|---:|---|---|")
        for idx, record in enumerate(by_category[category], 1):
            slug = record["slug"]
            title = str(record.get("title") or slug).replace("|", "\\|")
            if (MUST_TRY / f"{slug}.md").exists():
                experiment = f"[[must_try/{slug}|{title}]]"
            else:
                experiment = title
            scaffold = "yes" if record.get("scaffold_complete") else "no"
            reason = str(record.get("skip_reason", "")).replace("|", "\\|") or "-"
            lines.append(
                f"| {idx} | {experiment} | "
                f"{record.get('ranking_score', 0)} | {record.get('status', '?')} | "
                f"{record.get('mac_fit_numeric', 0)} | {scaffold} | {reason} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_leaderboard(data: dict) -> Path:
    LEADERBOARD.write_text(render_leaderboard(data))
    return LEADERBOARD


def record_all() -> dict:
    data = load_benchmarks()
    records = []
    for path in sorted(IMPL.iterdir()):
        if path.is_dir():
            try:
                records.append(record_one(path.name))
            except Exception as exc:
                records.append({
                    "slug": path.name,
                    "recorded_at": datetime.now().isoformat(),
                    "category": "unknown",
                    "title": path.name,
                    "status": "error",
                    "ranking_score": 0,
                    "scaffold_complete": False,
                    "scaffold_errors": [str(exc)],
                    "benchmark_type": "scaffold_safety",
                })
    records.sort(key=lambda r: (r.get("ranking_score", 0), r.get("recorded_at", "")), reverse=True)
    data["schema_version"] = 1
    data["updated"] = datetime.now().isoformat()
    data["records"] = records
    BENCHMARKS.write_text(json.dumps(data, indent=2) + "\n")
    write_leaderboard(data)
    return data


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="record one implementation slug")
    ap.add_argument("--all", action="store_true", help="record all implementation directories")
    ap.add_argument("--leaderboard-only", action="store_true", help="render leaderboard from existing records")
    ap.add_argument("--json", action="store_true", help="print JSON summary")
    args = ap.parse_args()

    if args.leaderboard_only:
        data = load_benchmarks()
        write_leaderboard(data)
    elif args.slug:
        record = record_one(args.slug)
        data = save_record(record)
        write_leaderboard(data)
    else:
        data = record_all()

    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(f"records={len(data.get('records', []))}")
        print(f"benchmarks={BENCHMARKS.relative_to(XAI)}")
        print(f"leaderboard={LEADERBOARD.relative_to(XAI)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
