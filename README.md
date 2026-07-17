# CockpitAI

**A self-improving research loop that turns your bookmarks into work in your actual projects.**

You bookmark things — tools, techniques, threads. They pile up. `CockpitAI`
reads each one, figures out *which of your projects it could improve and how*,
writes a scoped adoption brief, and hands you one copy-paste prompt for a coding
agent. Then it learns from what you actually adopt.

It is **not** an autonomous coding agent. It's the layer *before* the agent: the
part that decides where an idea applies and prepares the brief. Shell execution
stays disabled by design (see [SAFETY.md](SAFETY.md)).

---

## The loop

```
bookmark ─▶ classify + score ─▶ assess against each project's profile + memory
                                        │
                          ┌─────────────┴─────────────┐
                     Adopt into an              Launch greenfield
                     existing project           (only if nothing adopts)
                          └─────────────┬─────────────┘
                                        ▼
                        master prompt (all docs, real paths)  ─▶  your coding agent
                                        ▼
                        shipped / abandoned  ─▶  feeds back into future fit scores
```

Every idea is judged against a per-project **profile** (purpose, stack,
real file layout, NON-GOALS) plus an append-only **memory ledger** of past
decisions — so "does this bookmark apply here?" is answered from evidence, not
vibes. A daily **check-in** biases scoring toward your current week; a **weekly
digest** and a **calibration report** tell you whether the machine's fit scores
actually match your taste.

The full annotated walkthrough with real data is in
[docs/PIPELINE_CASE_STUDY.md](docs/PIPELINE_CASE_STUDY.md).

## Why it works this way

Design decisions are recorded as ADRs:
- [ADR-0001](docs/decisions/ADR-0001-xai-vault-boundary.md) — vault boundary
- [ADR-0002](docs/decisions/ADR-0002-project-intelligence-model.md) — routing by intent + per-project intelligence
- [ADR-0003](docs/decisions/ADR-0003-owner-feedback-loop.md) — the owner feedback loop

Read [CLAUDE.md](CLAUDE.md) first — it's the entry point for both humans and
agents working on this repo.

## Requirements

- **Python 3.11+** (the pipeline is almost pure stdlib; only dependency is PyYAML)
- **An LLM backend.** Default is Anthropic's Claude via the headless `claude`
  CLI (a Claude subscription + `claude setup-token`). OpenRouter is a drop-in
  kill-switch. All calls route through one file — see
  [tools/model_routing.md](tools/model_routing.md).
- A source of bookmarks (the reference implementation reads X/Twitter bookmarks;
  the ingest layer is swappable).

## Quickstart

```bash
git clone <this-repo> CockpitAI && cd CockpitAI
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env                      # add your LLM backend token
cp projects/_registry.example.json projects/_registry.json
#   ^ edit: point at your real projects (path, purpose, current_needs, non_goals)

python3 scripts/scan_projects.py --profiles   # build per-project profiles from your repos
python3 scripts/check.py                       # regression gate — should pass green
python3 ui/app.py 5179                          # open http://127.0.0.1:5179/ui-redesign/
```

Then feed it bookmarks (`python3 scripts/daily_process.py`), or drive everything
from the cockpit. The daily cron templates live in [cron/](cron/).

## What's in here

| Path | What |
|------|------|
| `scripts/` | the whole pipeline — ingest, classify, score, **assess**, prepare, master-prompt, feedback, calibration |
| `ui/` + `ui-redesign/` | the local cockpit (read-only by default; owner-triggered writes) |
| `docs/decisions/` | ADRs — why it's built this way |
| `*.md` (root) | operating docs: architecture, design, safety, data lifecycle, quality gate |
| `projects/` | your project profiles + memory ledgers (you fill these in) |

Data files (`knowledge/_*.json`, `checkins/`, `must_try/`, `raw/`) ship **empty** —
they fill up as you use it, and `.gitignore` keeps your data out of git.

## Status

Working system, single-user. The pipeline is verified end-to-end (a real tool
went bookmark → assessed → adopted → shipped → fed back). It needs reps to make
the calibration meaningful, and the ingest layer is currently X-bookmark shaped.
Contributions welcome — see the honest gaps in [ROADMAP.md](ROADMAP.md).

## License

MIT — see [LICENSE](LICENSE).
