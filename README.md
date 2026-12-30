# Personal thesis assistant — first accelerated build

Use Python 3.10+ in a new folder. Keep your original project as backup.

    python -m pip install -r requirements.txt
    python -m unittest test_assistant -v
    python assistant.py

The new entry point writes thesis_opportunities.csv and assistant_state.db. Existing main.py remains available. The new state database is separate from the legacy database; previous alerts are not imported. First notification run can send existing high-priority matches.

Optional Telegram: create a bot with BotFather, start a conversation with it, obtain your chat ID privately, and set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID as environment variables. Run `python assistant.py --notify`. Never commit credentials. Failed sends are retried on later runs. Only high-priority direct theses are alerted; other results remain in CSV.

For unattended macOS/Linux execution, use cron (replace paths with your own; ensure credentials are available to the scheduled process):

    0 */6 * * * cd /absolute/project/path && /absolute/venv/bin/python assistant.py --notify >> assistant.log 2>&1

Computer must remain awake. Cloud deployment is not configured. Do not run overlapping instances. Check platform access rules before scheduling. Existing adapters are preserved; live network behavior has not been tested here. Deduplication is conservative exact normalized company/title/location or canonical URL; variants may remain and identical titles may represent distinct vacancies. No daily digest yet. Matching is heuristic, not verified eligibility. Start date and graduation constraints require manual verification. Existing exploratory platform tests make network requests; run only intentionally.
