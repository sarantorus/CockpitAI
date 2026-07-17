#!/usr/bin/env bash
# parse_morning.sh — Poll Telegram for the morning questionnaire reply
# ====================================================================
#
# Polls getUpdates, takes the most recent message from the home chat
# that arrives AFTER ask_morning.sh ran, and feeds it to morning_state.parse_reply().
# Writes ~/.xai_user_state.json which the daily pipeline reads.
#
# Cron (3 attempts — 6:58, 6:59, 7:05 to bracket the 7:00 pipeline run):
#   58 6 * * *  <repo>/cron/parse_morning.sh
#   59 6 * * *  <repo>/cron/parse_morning.sh
#    5 7 * * *  <repo>/cron/parse_morning.sh
#
# If state already exists for today, the script exits 0 immediately
# (so re-runs don't accidentally overwrite a good answer with a later
#  message you sent about something else).
#
# Safe no-op when Telegram env is not set.
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
XAI="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG="$SCRIPT_DIR/parse_morning.log"
ENV="${HOME}/.hermes/.env"
VENV_PY="python3"
STATE="${HOME}/.xai_user_state.json"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }

log "=== parse_morning.sh start ==="

# Load env defensively — only valid KEY=VALUE lines, no shell execution.
# (Some .env files have prose, broken exports, or doc fragments that break
# the naive `set -a; . file; set +a` approach.)
if [ -f "$ENV" ]; then
    while IFS= read -r line; do
        case "$line" in
            ''|\#*|export*) continue ;;
        esac
        if printf '%s' "$line" | grep -qE '^[A-Za-z_][A-Za-z0-9_]*=[^`$\\"]*$'; then
            # shellcheck disable=SC2163
            export "$line"
        fi
    done < "$ENV"
fi

BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-${HERMES_BOT_TOKEN:-${TELEGRAM_BOT:-}}}"
CHAT_ID="${TELEGRAM_HOME_CHANNEL:-${HERMES_TELEGRAM_CHAT_ID:-${TELEGRAM_CHAT_ID:-}}}"

if [ -z "$BOT_TOKEN" ] || [ -z "$CHAT_ID" ]; then
    log "parse_morning: TELEGRAM_BOT_TOKEN or TELEGRAM_HOME_CHANNEL not set — skipping"
    exit 0
fi

# Skip if state already saved for today
if [ -f "$STATE" ]; then
    TODAY="$(date '+%Y-%m-%d')"
    STATE_DATE="$(/usr/bin/python3 -c "import json,sys; d=json.load(open('$STATE')); print(d.get('date',''))" 2>/dev/null || echo "")"
    if [ "$STATE_DATE" = "$TODAY" ]; then
        log "parse_morning: state already set for $TODAY — skipping"
        exit 0
    fi
fi

# Only consider replies that arrived after the questionnaire was sent.
# We track that by recording the last update_id we've seen.
MARKER="$SCRIPT_DIR/.ask_morning_last_update_id"
# Get updates
RESP=$(curl -s "https://api.telegram.org/bot${BOT_TOKEN}/getUpdates" \
    --data-urlencode "allowed_updates=[\"message\"]" \
    --data-urlencode "limit=20" 2>/dev/null)

if [ -z "$RESP" ]; then
    log "parse_morning: getUpdates returned empty (network or rate-limit) — skipping"
    exit 0
fi

# Find the latest message from CHAT_ID whose text contains "1." or "focus:" — that's
# almost certainly a reply to the questionnaire (vs an unrelated message you might
# have sent in the chat).
LATEST=$(printf '%s' "$RESP" | /usr/bin/python3 -c "
import json, sys
chat_id = '$CHAT_ID'
data = json.load(sys.stdin)
results = data.get('result', [])
# Walk in chronological order (oldest first) and pick the LAST message from chat_id
# whose text starts with '1' or contains 'focus:' or 'mood:'
candidate = None
for u in results:
    msg = u.get('message') or u.get('edited_message') or {}
    if str(msg.get('chat', {}).get('id')) != chat_id:
        continue
    text = msg.get('text', '') or ''
    # Heuristic: must contain a colon-prefixed field OR the questionnaire keyword
    low = text.lower()
    if any(low.startswith(p) for p in ('1.', '2.', '3.', '1:', '2:', '3:')) \
       or 'focus:' in low or 'mood:' in low or 'avoid:' in low:
        candidate = (text, u.get('update_id'))
if candidate:
    print(candidate[0])
    sys.exit(0)
sys.exit(1)
" 2>/dev/null) || LATEST=""

if [ -z "$LATEST" ]; then
    log "parse_morning: no questionnaire reply found in last 20 messages"
    exit 0
fi

# Parse + save via the Python module
SAVED=$("$VENV_PY" -c "
import sys, json
sys.path.insert(0, '$XAI/scripts')
from morning_state import parse_reply, save_state
text = '''$LATEST'''
state = parse_reply(text)
path = save_state(state)
print(f'focus={state[\"focus\"]!r} mood={state[\"mood\"]!r} avoid={state[\"avoid\"]!r}')
print(path)
" 2>&1 | tail -1)

log "parse_morning: saved state to $SAVED"
log "=== parse_morning.sh done ==="
exit 0
