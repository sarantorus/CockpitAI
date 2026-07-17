---
title: xAI Automation Safety Policy
created: 2026-06-04
updated: 2026-06-04
type: reference
bucket: knowledge
tags: [ai, agents, safety, tooling]
sources: [decision:2026-06-04]
confidence: high
---

# xAI Automation Safety Policy

This policy controls what the autonomous loop may do without human approval.

## Current Mode

Autonomous shell execution remains disabled by default. If explicitly enabled via `--execute-generated-shell` in `auto_loop.py` or running `implement.py`, all commands must pass static checks inside `scripts/command_scan.py`.

The system may:

- ingest feeds
- classify and score items
- create or update wiki notes
- draft PRDs
- draft design docs
- draft implementation plans
- scaffold files in `xai/implementation/<slug>/`
- generate benchmark plans
- mark high-RAM or unsuitable items as knowledge

### Owner-triggered exception: project launcher

`scripts/launch_project.py` may create a **new** greenfield project folder under
`~/projects/<slug>/` (git init + synthesized docs + scoped `.claude/settings.json` +
a paste-ready build prompt). This is the only sanctioned write outside `xai/`. It is
constrained to:

- **Owner-triggered only** — invoked from the CLI or the cockpit "🚀 Launch project"
  button. It MUST NOT run inside the autonomous cron / `auto_loop.py`.
- **Prep-only** — it scaffolds and hands off. It never executes the build, never runs
  the generated prompt, never starts a `claude` session itself. The owner does that.
- **Create-only** — refuses to write into an existing non-empty folder; never deletes.
- **Conservative scoping** — the project's `.claude/settings.json` denies secrets
  (`~/.ssh`, `~/.hermes`, `~/.aws`, `**/.env`) and `sudo`/`curl`/`rm -rf`.

### Owner-triggered exception: hermes delegation

`scripts/delegate_task.py` may hand an **adopted** must_try task to the local
hermes agent (`hermes -z` one-shot) and save the response transcript to
`docs/tasks/<slug>-HERMES-RESULT.md`. Constraints:

- **Owner-triggered only** — CLI invocation on explicit owner request. It MUST
  NOT run inside the autonomous cron / `auto_loop.py`.
- **Prompt-only handoff** — xai passes a text brief; it executes no generated
  shell itself. Whatever hermes runs is governed by hermes's own guardrails.
- **Vault stays orchestrator-owned** — the brief instructs hermes to build
  outside `xai/`; xai only writes the result transcript inside the vault.

The system may not:

- run arbitrary generated shell commands (must match allowlist in `command_scan.py`)
- install packages from generated scripts globally (confinement to local virtualenv `venv_x` only)
- execute any forbidden binaries (e.g., `sudo`, `curl | sh`, `wget`)
- modify files outside `xai/` (sole exception: the owner-triggered project launcher above)
  or outside the active folder boundary `xai/implementation/<slug>/`
- delete files
- overwrite 10 or more notes without explicit approval

## Execution Allowlist

Every shell command is tokenized via `shlex` and verified:

Safe commands list (enforced by `command_scan.py` allowlist):

- `python`, `python3` (syntax checks, runner wrappers)
- `pip`, `pip3` (local package installation)
- `pytest` (verification tests)
- `npm` (frontend library checks)
- `echo`, `exit`, `export`, `source`, `set`, `local`, `.` (basic variables, environment setups)
- `cd`, `mkdir`, `rm`, `mv`, `cp`, `touch` (confined strictly to relative paths; no parent escapes `..` or absolute paths `/`, `~` allowed)
- `git` (local repository commits/stashes/checkouts only)

Forbidden commands (always blocked):
- `sudo`
- `curl`, `wget` (no remote script fetching)
- `sh`, `bash`, `zsh` (no arbitrary execution subshells)
- Any target redirects `>` or `<` pointing to absolute paths or containing `..`.

## Failure Handling

Failures are retained as knowledge. A failed or unsuitable idea should be
written back with:

- reason
- machine fit
- attempted commands, if any
- benchmark or install result
- whether to retry later
- related alternatives

High-RAM local models should not disappear from the system. They become
knowledge notes unless they are plausible for the user's M3 MacBook Pro 32 GB.

