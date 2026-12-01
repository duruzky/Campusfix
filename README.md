# CampusFix — Community-Supported Campus Issue Tracker

CampusFix is a Python-based campus facility and infrastructure issue tracking system built with **SQLite** and **Telegram Bot API** integration. It allows students to report classroom or campus issues via either a Command-Line Interface (CLI) or an interactive Telegram bot, upvote existing issues to prioritize urgent problems, and enables operations admins to track, resolve, and audit reports.

---

## Features

- **Dual Interface (CLI & Telegram Bot):** Submit, support, and resolve issues from the terminal or directly inside Telegram using interactive inline menus.
- **Duplicate Prevention & Smart Upvoting:** Automatically detects open reports for the same location and issue category, converting duplicate submissions into community support votes.
- **Emoji Reaction Support:** Students in the Telegram group can react with `👍` on a report message to upvote it automatically.
- **Automated Admin Alerts:** Sends real-time alerts to the Campus Operations Telegram group as soon as a report receives community support.
- **Audit Trail & Resolved Log Export:** Tracks every status change in `ReportHistory`, notifies the reporter and supporters upon resolution, and exports a formatted summary to `resolved_reports.txt`.
- **Zero Third-Party Dependencies:** Uses only Python's standard library (`sqlite3`, `argparse`, `urllib`, `json`, `datetime`).

---

## Database Schema

CampusFix uses a normalized SQLite database (`campusfix.db`) consisting of 8 relational tables:

| Table | Purpose |
| :--- | :--- |
| `Teams` | Operations teams assigned to handle campus maintenance |
| `Users` | Students (`user`) and operations staff (`admin`), including auto-synced Telegram users |
| `Locations` | Standardized building/floor and room records |
| `Categories` | Issue categories and specific problem types (e.g., `Technical / Projector`) |
| `Reports` | Core issue tickets, status (`Open`, `In Progress`, `Resolved`), and resolution details |
| `ReportSupport` | Unique community upvotes linking users to reports |
| `ReportHistory` | Audit log of administrative status transitions |
| `Notifications` | In-app resolution notifications delivered to reporters and supporters |

---

## Setup & Installation

### Prerequisites
- Python 3.8 or higher

### Environment Variables (Optional)
Default credentials are configured in the script for demo purposes, or you can override them via environment variables:

```bash
