# Daily Cron Setup

Two launchd plists run the xai daily pipeline on a schedule:

| Plist | Time | What it does |
|-------|------|--------------|
| `com.cockpitai.daily-7am.plist` | 7:00 AM | Full `daily_process.py` + regression gate |
| `com.cockpitai.daily-6pm.plist` | 6:00 PM | `daily_process.py` + gate + `catchup.py --ask "top trends" --since 12h` |

## Install

```bash
# Copy both plists to your user LaunchAgents
cp <repo>/cron/com.cockpitai.daily-7am.plist ~/Library/LaunchAgents/
cp <repo>/cron/com.cockpitai.daily-6pm.plist ~/Library/LaunchAgents/

# Load them (start scheduling)
launchctl load ~/Library/LaunchAgents/com.cockpitai.daily-7am.plist
launchctl load ~/Library/LaunchAgents/com.cockpitai.daily-6pm.plist

# Verify they're scheduled
launchctl list | grep CockpitAI
# expected: two lines with the plist labels and "0" status (idle, waiting)
```

## Test once (without waiting for the schedule)

```bash
# Morning mode
<repo>/cron/run_daily.sh

# Evening mode (with --ask query)
<repo>/cron/run_daily.sh --ask-evening

# Dry-run (no file writes, no API calls)
<repo>/cron/run_daily.sh --dry-run
```

## Uninstall

```bash
launchctl unload ~/Library/LaunchAgents/com.cockpitai.daily-7am.plist
launchctl unload ~/Library/LaunchAgents/com.cockpitai.daily-6pm.plist
rm ~/Library/LaunchAgents/com.cockpitai.daily-7am.plist
rm ~/Library/LaunchAgents/com.cockpitai.daily-6pm.plist
```

## Logs

- `xai/cron/cron.log` — wrapper script output (every run)
- `xai/cron/launchd-stdout-7am.log` — launchd-level stdout for the morning run
- `xai/cron/launchd-stderr-7am.log` — launchd-level stderr for the morning run
- (same pattern for 6pm)
- `xai/cron/evening-ask.html` — the 6pm "catch me up" digest (when run)

## Schedule tuning

Edit the `Hour` and `Minute` keys in the plist file before copying it to
`~/Library/LaunchAgents/`. macOS launchd uses 24-hour time.

Common alternatives:
- 8am + 8pm (work-from-home cadence)
- 9am + 5pm (office hours)
- 6am + 9pm (early bird)

## Personalization & Telegram Integration

To enable the daily morning questionnaire (which biases the scoring and classification algorithms based on your focus state, mood, and topics you want to avoid), configure your credentials in `~/.hermes/.env`:

1. **Required Environment Variables**:
   Add the following keys to your `~/.hermes/.env` file:
   ```bash
   TELEGRAM_BOT_TOKEN="your_bot_token_here"
   TELEGRAM_USER_ID="your_telegram_user_id_here"
   TELEGRAM_HOME_CHANNEL="your_telegram_chat_or_channel_id_here"
   ```

2. **Cron Questionnaire Scripts**:
   The scripts `cron/ask_morning.sh` and `cron/parse_morning.sh` poll Telegram for user focus states and write the results to `~/.xai_user_state.json`. Add the following cron entries using `crontab -e`:
   ```cron
   # Send morning questionnaire at 6:55 AM
   55 6 * * * <repo>/cron/ask_morning.sh >> <repo>/cron/cron.log 2>&1
   # Poll and parse answers at 6:58 AM, 6:59 AM, and 7:05 AM
   58,59,05 6-7 * * * <repo>/cron/parse_morning.sh >> <repo>/cron/cron.log 2>&1
   ```

## Cost

Per the Phase 4 plan, each full daily run:
- ~3 bookmarks fetched + classified + scored
- ~3 wiki pages extracted
- 1 must_try item adapted + scaffolded (auto-loop, scaffold-only)
- 1 regression gate run (~5 sec)

Per evening run additionally:
- 1 `catchup.py --ask` call (~1 sec, no LLM)
- 1 HTML file written

No LLM calls in the default path. M3 multimodal is only invoked when
`catchup.py --ask --enrich-media` is used (manual, not in cron).

## Why two crons, not one

A single 7am cron would miss late-afternoon activity. A 6pm cron doubles
as a "today's recap" hook, and the `--ask-evening` flag turns it into the
"catch me up on what changed since this morning" UX.

If the user only wants one cadence, the 7am plist alone is sufficient.
The 6pm plist is additive.
