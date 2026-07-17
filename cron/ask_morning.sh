#!/usr/bin/env bash
# ask_morning.sh — Send morning questionnaire via Telegram at ~6:55am
# ===================================================================
#
# Posts a 3-question questionnaire to your Telegram home channel. You'll
# reply (also via Telegram) and parse_morning.sh picks up the reply and
# writes ~/.xai_user_state.json. The daily pipeline reads that file at
# step 2/3/3.5 to bias classification, scoring, and must_try promotion.
#
# Cron:
#   55 6 * * *  <repo>/cron/ask_morning.sh
#
# Env vars probed (any of these sets work; first match wins):
#   Telegram bot token: TELEGRAM_BOT_TOKEN, HERMES_BOT_TOKEN
#   Telegram chat id:   TELEGRAM_HOME_CHANNEL, HERMES_TELEGRAM_CHAT_ID
#   Env file:           ~/.hermes/.env
#
# If neither bot token nor chat id is set, the script logs a warning and
# exits 0 — it must NEVER block the rest of the cron stack.
#
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
XAI="$(cd "$SCRIPT_DIR/.." && pwd)"
LOG="$SCRIPT_DIR/ask_morning.log"
ENV="${HOME}/.hermes/.env"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }

log "=== ask_morning.sh start ==="

# Load env defensively — only valid KEY=VALUE lines, no shell execution.
# (Some .env files have prose, broken exports, or doc fragments that break
# the naive `set -a; . file; set +a` approach.)
if [ -f "$ENV" ]; then
    while IFS= read -r line; do
        # Skip blanks, comments, and lines that don't look like KEY=VALUE
        case "$line" in
            ''|\#*|export*) continue ;;
        esac
        # Only accept lines matching: identifier=value (no shell metacharacters)
        if printf '%s' "$line" | grep -qE '^[A-Za-z_][A-Za-z0-9_]*=[^`$\\"]*$'; then
            # shellcheck disable=SC2163
            export "$line"
        fi
    done < "$ENV"
fi

# Probe for bot token (try multiple common names)
BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-${HERMES_BOT_TOKEN:-${TELEGRAM_BOT:-}}}"
CHAT_ID="${TELEGRAM_HOME_CHANNEL:-${HERMES_TELEGRAM_CHAT_ID:-${TELEGRAM_CHAT_ID:-}}}"

if [ -z "$BOT_TOKEN" ] || [ -z "$CHAT_ID" ]; then
    log "ask_morning: TELEGRAM_BOT_TOKEN or TELEGRAM_HOME_CHANNEL not set in $ENV — skipping (safe no-op)"
    exit 0
fi

# Skip if state already saved for today (don't re-ask)
STATE="${HOME}/.xai_user_state.json"
if [ -f "$STATE" ]; then
    TODAY="$(date '+%Y-%m-%d')"
    STATE_DATE="$(/usr/bin/python3 -c "import json,sys; d=json.load(open('$STATE')); print(d.get('date',''))" 2>/dev/null || echo "")"
    if [ "$STATE_DATE" = "$TODAY" ]; then
        log "ask_morning: state already saved for $TODAY — skipping"
        exit 0
    fi
fi

MSG="🌅 *Morning questionnaire* (1-min reply)

Reply with these 3 lines:

1. focus: <what you're pushing this week>
2. mood: explore|build|stuck|done
3. avoid: <topic/handle/keyword, or 'none'>

Example:
1. focus: gemma 4 4-bit quant on my 32gb mac
2. mood: explore
3. avoid: anything about SaaS pricing"

# Send via Telegram Bot API
HTTP_CODE=$(curl -s -o /dev/null -w '%{http_code}' \
    -X POST "https://api.telegram.org/bot${BOT_TOKEN}/sendMessage" \
    --data-urlencode "chat_id=${CHAT_ID}" \
    --data-urlencode "parse_mode=Markdown" \
    --data-urlencode "text=${MSG}")

if [ "$HTTP_CODE" = "200" ]; then
    log "ask_morning: questionnaire sent (HTTP 200, chat_id=${CHAT_ID})"
else
    log "ask_morning: Telegram send failed (HTTP ${HTTP_CODE}) — state will still be picked up if you reply"
fi

log "=== ask_morning.sh done ==="
exit 0
