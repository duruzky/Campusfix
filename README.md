CampusFix — Campus Issue Tracker

CampusFix is a Python-based campus issue tracking system. Students can report problems, support existing reports, and follow their status. Administrators can update and resolve reports. An optional Telegram bot provides an interactive reporting flow and group notifications.

Features

* Create and list campus issue reports
* Support existing reports and prevent duplicate support
* Track report statuses: Open, In Progress, Resolved
* Admin status updates and resolution notes
* Resolution history and user notifications
* SQLite database storage
* Optional Telegram bot with inline keyboards and reaction-based support
* Export resolved issues to a text log

Project structure

* app.py — CLI entry point and command definitions
* config.py — shared settings and Telegram API helpers
* database.py — SQLite schema, initialization, seed data, and DB helpers
* reports.py — student report and support operations
* admin.py — administrative actions, resolution, history, notifications
* telegram_bot.py — Telegram bot workflows
* requirements.txt — external Python dependencies (none; standard library only)
* .env.example — template for Telegram environment variables

Requirements

* Python 3.9 or newer
* Telegram bot credentials only if you want to run Telegram integration

Setup

1. Clone the repository.
2. (Optional) Create and activate a virtual environment.
3. Install dependencies (there are currently no third-party dependencies):

pip install -r requirements.txt

4. Initialize and seed the database:

python app.py seed

This creates campusfix.db and generates resolved_reports.txt. Both are runtime-generated files and are intentionally excluded from Git by .gitignore.

Run the CLI

python app.py --help
python app.py categories --user-id 101
python app.py report --user-id 101 --building "FLOOR 1" --room 101 --category Technical --issue-type Projector --description "Projector is not working"
python app.py reports --user-id 101
python app.py support --user-id 102 --report-id 1

Demo users inserted by python app.py seed:

* 101, 102, 103 — student accounts
* 901 — admin account

Admin examples:

python app.py status --user-id 901 --report-id 1 --status "In Progress" --note "Technician assigned"
python app.py resolve --user-id 901 --report-id 1 --resolution "Replaced the projector cable"
python app.py history --user-id 901
python app.py notifications --user-id 101

Telegram bot setup (optional)

1. Create a bot with Telegram’s BotFather and obtain a bot token.
2. Set environment variables in your terminal. Do not commit real credentials:
    macOS/Linux:

export TELEGRAM_BOT_TOKEN="your_new_bot_token"
export TELEGRAM_CHAT_ID="your_group_chat_id"

    Windows PowerShell:

$env:TELEGRAM_BOT_TOKEN="your_new_bot_token"
$env:TELEGRAM_CHAT_ID="your_group_chat_id"

3. Add the bot to the relevant Telegram group and configure the required permissions.
4. Run:

python app.py bot

Runtime files

* campusfix.db is created automatically by python app.py init, python app.py seed, or python app.py bot.
* resolved_reports.txt is generated/refreshed when seed data is initialized and when a report is resolved.
* Do not normally commit either file: they contain local runtime state. If your instructor explicitly requires a sample database or sample output, provide sanitized demo copies separately.

Team Contribution Note

Due to a technical issue with Mert’s computer, his contribution was submitted using our teammate Eliz’s computer. The submission was therefore made on Mert’s behalf through Eliz’s device.