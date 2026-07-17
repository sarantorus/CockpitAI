#!/usr/bin/env bash
# run_daily.sh — Cron-friendly wrapper around the xai daily pipeline
# ====================================================================
#
# Called by launchd (com.cockpitai.daily-7am.plist and
# com.cockpitai.daily-6pm.plist) at their respective times.
# Logs to xai/cron/cron.log and exits non-zero on any failure so
# launchd's stderr capture picks it up.
#
# Usage:
#   ./run_daily.sh                # full morning run
#   ./run_daily.sh --ask-evening  # evening recap with --ask query
#
# Flags:
#   --ask-evening     In addition to the standard daily_process, run
#                     `catchup.py --ask "top trends" --since 12h` and
#                     write the resulting HTML to cron/evening-ask.html.
#   --dry-run         Pass --dry-run through to daily_process.py.
#   --skip-fetch      Pass --skip-fetch through to daily_process.py.
#   --trending-all    Pass --trending-all through to daily_process.py
#                     (enables HN, GitHub, HF, arXiv — 10 items each).
#   --trending-hn     Pass through (just HN).
#   --trending-gh     Pass through (just GitHub).
#   --trending-hf     Pass through (just HF).
#   --trending-arxiv  Pass through (just arXiv).
#
set -euo pipefail

# Resolve script directory (works whether called from launchd or shell)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
XAI="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_PY="python3"
LOG="$SCRIPT_DIR/cron.log"
# launchd runs with a minimal PATH (/usr/bin:/bin:...) that cannot find the
# `claude` CLI llm_router.py shells out to — this broke every cron run from
# 2026-06-10 onward (misreported as a dead OAuth token). Pin both.
export PATH="$HOME/.local/bin:~/.config/CockpitAI/node/bin:$PATH"
export CLAUDE_BIN="${CLAUDE_BIN:-~/.local/bin/claude}"
# Set to 1 to enable autonomous shell execution of scaffolded install/run/test scripts
EXECUTE_SHELL="${EXECUTE_SHELL:-0}"
# Set to 1 (default) to run nightly assessment step (--with-assess) — agentic calls ~60-120s each.
# Set ASSESS=0 to disable (e.g. ASSESS=0 ./run_daily.sh for a fast dev run).
ASSESS="${ASSESS:-1}"

mkdir -p "$SCRIPT_DIR"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"
}

log "=== run_daily.sh start (mode: ${1:-morning}) ==="

# Load ~/.hermes/.env defensively (only valid KEY=VALUE lines, no execution) so
# the Telegram alert vars are available. The python router loads it separately.
ENV_FILE="${HOME}/.hermes/.env"
if [ -f "$ENV_FILE" ]; then
    while IFS= read -r line; do
        case "$line" in ''|\#*|export*) continue ;; esac
        if printf '%s' "$line" | grep -qE '^[A-Za-z_][A-Za-z0-9_]*=[^`$\\"]*$'; then
            # shellcheck disable=SC2163
            export "$line"
        fi
    done < "$ENV_FILE"
fi

# The CLAUDE_CODE_OAUTH_TOKEN in ~/.hermes/.env went stale and, when exported,
# OVERRIDES the claude CLI's valid Keychain login → 401 on every LLM call
# (verified 2026-07-09). Prefer Keychain auth on this machine; refresh the .env
# token with `claude setup-token` only if Keychain auth ever stops working.
unset CLAUDE_CODE_OAUTH_TOKEN

notify() {
    # Loud alert to Telegram if configured; always a no-op-safe fallback.
    local msg="$1"
    local bot="${TELEGRAM_BOT_TOKEN:-${HERMES_BOT_TOKEN:-${TELEGRAM_BOT:-}}}"
    local chat="${TELEGRAM_HOME_CHANNEL:-${HERMES_TELEGRAM_CHAT_ID:-${TELEGRAM_CHAT_ID:-}}}"
    if [ -n "$bot" ] && [ -n "$chat" ]; then
        curl -s -o /dev/null -X POST "https://api.telegram.org/bot${bot}/sendMessage" \
            --data-urlencode "chat_id=${chat}" \
            --data-urlencode "text=${msg}" || true
    fi
}

# Step 0: LLM pre-flight. The whole pipeline is LLM-driven, so a dead/expired
# Claude subscription token (CLAUDE_CODE_OAUTH_TOKEN) would silently zero out the
# run. Ping once and abort loudly before burning the daily fetch/extract.
log "Step 0: LLM pre-flight ping (scripts/llm_router.py --ping --tier fast)"
if "$VENV_PY" "$XAI/scripts/llm_router.py" --ping --tier fast >> "$LOG" 2>&1; then
    log "Step 0: OK"
else
    log "Step 0: FAILED — LLM pre-flight failed. Causes in likelihood order: (1) claude CLI not found at \$CLAUDE_BIN=$CLAUDE_BIN, (2) CLAUDE_CODE_OAUTH_TOKEN expired ('claude setup-token'), (3) network. See cron.log for the traceback."
    notify "🛑 xAI daily aborted: LLM pre-flight failed. Check cron.log — could be claude CLI path (CLAUDE_BIN), expired token, or network."
    exit 1
fi

# Parse flags
DRY_RUN=""
SKIP_FETCH=""
ASK_EVENING=""
TRENDING_FLAGS=""
for arg in "$@"; do
    case "$arg" in
        --dry-run)         DRY_RUN="--dry-run" ;;
        --skip-fetch)      SKIP_FETCH="--skip-fetch" ;;
        --ask-evening)     ASK_EVENING="1" ;;
        --trending-all)    TRENDING_FLAGS="$TRENDING_FLAGS --trending-all" ;;
        --trending-hn)     TRENDING_FLAGS="$TRENDING_FLAGS --trending-hn" ;;
        --trending-gh)     TRENDING_FLAGS="$TRENDING_FLAGS --trending-gh" ;;
        --trending-hf)     TRENDING_FLAGS="$TRENDING_FLAGS --trending-hf" ;;
        --trending-arxiv)  TRENDING_FLAGS="$TRENDING_FLAGS --trending-arxiv" ;;
    esac
done

# Step 1: standard daily pipeline
log "Step 1: daily_process.py (dry_run=${DRY_RUN:-no}, skip_fetch=${SKIP_FETCH:-no}, trending=${TRENDING_FLAGS:-off})"
cd "$XAI"
EXEC_FLAGS=""
if [[ "$EXECUTE_SHELL" == "1" ]]; then
    EXEC_FLAGS="--execute-generated-shell"
fi
ASSESS_FLAGS=""
if [[ "$ASSESS" == "1" ]]; then
    ASSESS_FLAGS="--with-assess"
fi
if "$VENV_PY" scripts/daily_process.py \
        --count 25 \
        --auto-loop-top 1 \
        --install-timeout 300 \
        $DRY_RUN $SKIP_FETCH $TRENDING_FLAGS $EXEC_FLAGS $ASSESS_FLAGS >> "$LOG" 2>&1; then
    log "Step 1: OK"
else
    log "Step 1: FAILED (rc=$?)"
    exit 1
fi

# Step 1b: rebuild skills/loops library from the day's assessments (compounds nightly).
# Cheap, read-only over _assessments.json; never blocks the run on failure.
if [[ "$ASSESS" == "1" && -z "$DRY_RUN" ]]; then
    log "Step 1b: build_skill_loop_library.py"
    if "$VENV_PY" scripts/build_skill_loop_library.py >> "$LOG" 2>&1; then
        log "Step 1b: OK"
    else
        log "Step 1b: WARN (rc=$?) — library not rebuilt, continuing"
    fi
fi

# Step 1c: refresh codegraph code-intelligence index (incremental).
# Keeps .codegraph/codegraph.db in sync with any .py edits made between runs
# (e.g. by Claude Code sessions). Read-only over the source; cheap; never
# blocks the run on failure. No-op if codegraph isn't installed/initialised.
CODEGRAPH_BIN="~/.config/CockpitAI/node/bin/codegraph"
if [[ -z "$DRY_RUN" && -x "$CODEGRAPH_BIN" && -d "$XAI/.codegraph" ]]; then
    log "Step 1c: codegraph sync (incremental index refresh)"
    if "$CODEGRAPH_BIN" sync "$XAI" >> "$LOG" 2>&1; then
        log "Step 1c: OK"
    else
        log "Step 1c: WARN (rc=$?) — code index not refreshed, continuing"
    fi
fi

# Step 1d: push the morning digest to the owner's Telegram (the delivery layer).
# Non-blocking: a failed send must never abort the pipeline; the digest data
# stays available in the cockpit either way.
if [[ -z "$DRY_RUN" ]]; then
    log "Step 1d: push_digest.py (Telegram morning digest)"
    if "$VENV_PY" "$XAI/scripts/push_digest.py" --top 5 >> "$LOG" 2>&1; then
        log "Step 1d: OK"
    else
        log "Step 1d: WARN (rc=$?) — digest not delivered, continuing"
    fi
fi

# Step 2: optional evening ask
if [[ -n "$ASK_EVENING" ]]; then
    log "Step 2: catchup.py --ask 'top trends' --since 12h"
    if "$VENV_PY" catchup.py --ask "top trends" --since 12h \
            --limit 10 \
            --output "$SCRIPT_DIR/evening-ask.html" >> "$LOG" 2>&1; then
        log "Step 2: OK (wrote $SCRIPT_DIR/evening-ask.html)"
    else
        log "Step 2: FAILED (rc=$?)"
        exit 1
    fi
fi

# Step 2.5: refresh index.md before the gate. The assess step writes task
# pages AFTER daily_process's own index pass, which failed the gate's
# orphan/missing-from-index lint on 07-09 and 07-13. Idempotent + cheap.
if [[ -z "$DRY_RUN" ]]; then
    log "Step 2.5: update_index.py (pre-gate index refresh)"
    if "$VENV_PY" scripts/update_index.py >> "$LOG" 2>&1; then
        log "Step 2.5: OK"
    else
        log "Step 2.5: WARN (rc=$?) — continuing"
    fi
fi

# Step 3: regression gate (only on non-dry-run, so we can iterate without
# paying the gate cost in dev). Set CRON_RUN_GATE=0 to skip.
if [[ -z "$DRY_RUN" && "${CRON_RUN_GATE:-1}" == "1" ]]; then
    log "Step 3: scripts/check.py (regression gate)"
    if "$VENV_PY" scripts/check.py >> "$LOG" 2>&1; then
        log "Step 3: OK"
    else
        log "Step 3: FAILED (rc=$?)"
        exit 1
    fi
fi

log "=== run_daily.sh done ==="
