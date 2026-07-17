"""
update_index.py — Rebuild the Obsidian vault index
==================================================

Produces `xai/index.md` from the current vault pages. The index uses
path-qualified wikilinks so duplicate basenames across folders remain
unambiguous in Obsidian.
"""
import re
from datetime import date
import os
from pathlib import Path

WIKI = Path(__file__).resolve().parents[1]
INDEX = WIKI / "index.md"

SECTIONS = [
    ("Operating Docs", [
        "README.md",
        "DESIGN.md",
        "ARCHITECTURE.md",
        "ROADMAP.md",
        "PROGRESS.md",
        "RUNBOOK.md",
        "SAFETY.md",
        "EVALS.md",
        "SCHEMA.md",
        "AGENTS.md",
        "CLAUDE.md",
    ]),
    ("Tools & Runbooks", ["tools"]),
    ("Knowledge", ["knowledge"]),
    ("Implementation", ["implementation"]),
    ("Must Try", ["must_try"]),
    ("Tasks", ["tasks"]),
    ("Subreddits", ["subreddits"]),
    ("Product Artifacts", ["docs/prds", "docs/designs", "docs/planning", "docs/decisions", "docs/tasks"]),
]


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    fm = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, text[end + 5:].lstrip()


def page_title(path: Path) -> str:
    text = path.read_text()
    fm, body = parse_frontmatter(text)
    if fm.get("title"):
        return fm["title"]
    m = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    return m.group(1).strip() if m else path.stem


def page_score(path: Path) -> str:
    m = re.search(r"^score:\s*([\d.]+)", path.read_text(), re.MULTILINE)
    return m.group(1) if m else "?"


def rel_link(path: Path, title: str) -> str:
    rel = path.relative_to(WIKI).with_suffix("").as_posix()
    return f"[[{rel}|{title}]]"


def section_files(items: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in items:
        p = WIKI / item
        if p.is_file() and p.suffix == ".md":
            files.append(p)
        elif p.is_dir():
            files.extend(sorted(p.glob("*.md")))
    return sorted(files, key=lambda p: p.relative_to(WIKI).as_posix())


def build_index() -> str:
    today = date.today().isoformat()
    total = 0
    lines = [
        "# xAI Wiki Index",
        "",
        "> Obsidian vault map. Path-qualified links avoid ambiguous basenames.",
        "> Read this first to find system docs, knowledge pages, experiments, and generated artifacts.",
    ]

    for heading, items in SECTIONS:
        files = section_files(items)
        if not files:
            continue
        lines.extend(["", f"## {heading}", ""])
        for path in files:
            title = page_title(path)
            score = page_score(path)
            rel = path.relative_to(WIKI).as_posix()
            suffix = f" (score: {score})" if score != "?" else ""
            lines.append(f"- {rel_link(path, title)} — `{rel}`{suffix}")
            total += 1

    agents_link = "knowledge/agents" if (WIKI / "knowledge/agents.md").exists() else "knowledge/agents-draft"
    local_link = "knowledge/local" if (WIKI / "knowledge/local.md").exists() else "knowledge/local-draft"

    lines.extend([
        "",
        "## Concept Maps",
        "",
        f"- [[{agents_link}|Agents]]",
        f"- [[{local_link}|Local Models]]",
        "- [[knowledge/rag|RAG]]",
        "- [[knowledge/eval|Evals]]",
        "- [[knowledge/voice|Voice]]",
        "",
        "---",
        "",
        f"Last updated: {today} | Total linked pages: {total}",
    ])
    return "\n".join(lines) + "\n"


def main() -> None:
    INDEX.write_text(build_index())
    print(INDEX)


if __name__ == "__main__":
    main()
