---
title: xAI Product Owner Guide
created: 2026-06-04
updated: 2026-06-09
type: reference
bucket: knowledge
tags: [ai, agents, tooling]
sources: [decision:2026-06-04]
confidence: high
---

# xAI Product Owner Guide

This guide is for the human owner. You do not need to be a software expert to
operate the project safely. The system should make the safe path easy and the
risky path explicit.

## What You Are Building

You are building a personal research and implementation engine:

- watches X, Reddit, Substack, and technical sources
- turns signal into an Obsidian wiki
- notices recurring trends
- proposes experiments
- scaffolds prototypes safely
- records benchmark and skip outcomes
- improves selection over time

## What To Ask The Agent

Good prompts:

- "Run the health gate and summarize failures."
- "Show me today's selected candidates and rejected candidates with reasons."
- "Promote or merge low-confidence drafts, but do not delete anything."
- "Update the roadmap based on current benchmark and trend data."
- "Create a handover before stopping."
- "Make the design doc more project-specific and run the check gate."

Risky prompts that need caution:

- "Run the generated installer."
- "Clean everything."
- "Delete old notes."
- "Try all local models."
- "Mass rewrite the wiki."

## Daily Owner Review

Start in the cockpit (`venv_x/bin/python3.11 ui/app.py 5179` →
http://127.0.0.1:5179/ui-redesign/):

1. **Check-in page** — answer the daily questions (2 minutes; skip what's not
   relevant). This is how the system learns your week: answers bias scoring
   and must-try promotion, append to project memory, and close adoption
   follow-ups. History is on disk (`checkins/_checkins.json`) — never lost.
2. Review **Top picks for you now** — the backlog re-ranked against what you
   just said. Click through to adopt what fits.
3. For an idea you want: **⚡ Assess project fit** → **Adopt → <project>** (or
   **🚀 Launch** if nothing adopts it) → **📋 Copy the master prompt** → paste
   into a Claude Code session in the target repo. That one prompt carries all
   generated docs, the scoped task, acceptance criteria, and working rules.
   - **Disagree with the fits?** Use **＋ Assign to project** in the drawer to
     pin the idea to any project the assessment missed (pick the intervention
     too). You get a full Adopt → package → master prompt for THAT project,
     and your override is written to the project's memory ledger — repeated
     overrides teach future assessments your taste. Don't hand-edit a master
     prompt to swap projects: the prompt embeds the working directory and
     fit reasoning, so a swapped name sends Claude Code to the wrong repo.
4. After trying an adoption, record 👍 Adopted / 👎 / ✕ on the task — the
   system re-weights future suggestions from it.

Look for:

- what changed today
- what the selector picked
- what it rejected and why
- whether any skips or benchmarks were recorded
- whether the check gate passed

Useful command:

```bash
cd <repo>
python3 scripts/check.py
```

## Weekly Owner Review

Click **Generate weekly digest** on the Check-in page (or run
`python3 scripts/weekly_digest.py`). It synthesizes your week's answers +
adoption feedback into `checkins/digest-YYYY-Www.md`: what you pushed,
project pulse, what your adopt/skip choices say about your taste, and 3
named tasks to focus on next.

Then ask:

- Are the low-confidence drafts going down?
- Are repeated trends becoming durable pages?
- Are local model ideas being handled realistically?
- Are failed experiments becoming knowledge?
- Did the agent commit clean checkpoints?
- Is the roadmap still honest?
- Did adopted ideas get a useful / not_useful verdict? (the check-in asks
  automatically after 14 days)

## Decision Rules

Approve work when:

- it improves the wiki, selector, benchmark loop, safety, or owner clarity
- it has a clear verification path
- it preserves data and provenance
- it keeps generated shell disabled

Reject or pause work when:

- it asks to run arbitrary shell
- it deletes or mass rewrites notes
- it adds generic dashboards without useful decisions
- it ignores benchmarks, skips, or Mac-fit constraints
- it cannot explain why the task matters

## Your Current Best Next Steps

(1-5 from the original list are all built: trend intelligence, skip records,
data health, draft review, command scanning.)

1. Check in daily on the cockpit Check-in page — the loop only learns your
   week if you answer.
2. Approve the orphan link-applier + dedup-on-ingest run (multi-page write —
   the agent will not run it without your go).
3. Decide if you want the Telegram push channel revived (`cron/ask_morning.sh`
   works once `TELEGRAM_HOME_CHANNEL` is set); the cockpit Check-in page makes
   it optional.
4. Install the daily launchd plists from `cron/` if you want unattended runs.

## Reddit API Setup (one-time, 30 seconds)

The subreddit ingest pipeline (`scripts/ingest_subreddit.py`) needs
Reddit API credentials in `~/.hermes/.env`. **Application-only OAuth**
is the right flow — no Reddit password is required, just an app
client_id and client_secret.

**Steps:**

1. Go to https://www.reddit.com/prefs/apps (you must be logged in to Reddit)
2. Click **"create another app"** at the bottom of the page
3. Fill in:
   - **name:** `hermes-agent` (or anything)
   - **type:** Select **"script"** (use this for personal use; "web app" needs a redirect URI)
   - **redirect uri:** `http://localhost:8080` (any value; not used for Application-only)
   - **description:** "Personal research tool"
4. Click **create app**
5. Copy the values Reddit shows:
   - **client_id** — the 14-character string *under* the app name (labeled "personal use script")
   - **client_secret** — the 27+ character string labeled "secret"
6. Add to `~/.hermes/.env`:
   ```
   REDDIT_CLIENT_ID=<14-char string>
   REDDIT_CLIENT_SECRET=<27+ char string>
   REDDIT_USER_AGENT=hermes-agent/1.0 by /u/<your_reddit_username>
   ```
   The user-agent must follow the pattern `app-name/version by /u/username`
   or Reddit will reject your requests.

**Verify:**

```bash
python3 xai/scripts/ingest_subreddit.py --test-auth
# expected: "OK: got token (<N> chars)"
```

**Run a one-subreddit smoke:**

```bash
python3 xai/scripts/ingest_subreddit.py --sub vibecoding --dry-run
# expected: lists up to 20 posts, doesn't write any files
```

**Run the full pipeline:**

```bash
python3 xai/scripts/ingest_subreddit.py
# expected: writes subreddits/post-*.md + subreddits/subreddit-*.md rollups
```

**Rate limits:** Application-only OAuth gives 100 requests/minute — well
above the 8 subs × 3 listings = 24 requests per daily run.

**Token lifetime:** 60 minutes. The script re-authenticates at the start
of each run; no refresh-token handling needed for daily use.

**Privacy:** Application-only OAuth does not act on your behalf. It
reads public posts only. The script never posts, votes, or comments.

## Safety Reminder

The agent can be fast, but the project should be conservative. The right system
is one that remembers, measures, and explains. Execution comes later.
