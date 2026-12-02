import argparse
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime


DB_NAME = "campusfix.db"
RESOLVED_LOG_FILE = "resolved_reports.txt"
ACTIVE_STATUSES = ("Open", "In Progress")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "9092203829:AAFwb_-yni_dk9zSa2Aki9U0Ckl1aULIinA")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "-1005839755196")

FLOORS = [
    ("Garden", "Garden"),
    ("Floor -2", "-2"),
    ("Floor -1", "-1"),
    ("Ground (Z)", "Z"),
    ("Floor 1", "1"),
    ("Floor 2", "2"),
    ("Floor 3", "3"),
    ("Floor 4", "4"),
    ("Floor 5", "5"),
]

COMMON_ISSUES = {
    "elec": ("Infrastructure", "Lighting", "Power outage"),
    "socket": ("Technical", "Socket", "Power socket not working"),
    "ac": ("Infrastructure", "Window", "AC / Heating malfunction"),
    "proj": ("Technical", "Projector", "Projector not working"),
    "pc": ("Technical", "Computer", "Computer malfunction"),
    "light": ("Infrastructure", "Lighting", "Lighting / Lamp issue"),
    "lock": ("Security", "Door lock", "Door lock / Window issue"),
    "clean": ("Cleaning", "Dirty classroom", "Dirty classroom / Cleaning needed"),
    "chair": ("Furniture", "Chair", "Broken desk / Chair"),
}


def telegram_api(method, payload=None):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"
    data = json.dumps(payload).encode("utf-8") if payload else None
    headers = {"Content-Type": "application/json"} if payload else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload else "GET")
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"[Telegram Error] {method}: {exc}")
        return {"ok": False}


def send_telegram_message(text, chat_id=None, reply_markup=None):
    target_chat = chat_id or TELEGRAM_CHAT_ID
    if not TELEGRAM_BOT_TOKEN or not target_chat:
        return None
    payload = {"chat_id": target_chat, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    res = telegram_api("sendMessage", payload)
    if res.get("ok"):
        return res.get("result", {}).get("message_id")
    return None


def edit_telegram_message(chat_id, message_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    telegram_api("editMessageText", payload)


def is_authorized_admin(tg_user_id, chat_id):
    if str(chat_id) == str(TELEGRAM_CHAT_ID):
        return True
    res = telegram_api("getChatMember", {"chat_id": TELEGRAM_CHAT_ID, "user_id": tg_user_id})
    if res.get("ok"):
        status = res.get("result", {}).get("status")
        return status in ("creator", "administrator", "member")
    return False
def connect_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database():
    with connect_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS Teams (
            team_id INTEGER PRIMARY KEY,
            team_name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS Users (
            user_id INTEGER PRIMARY KEY,
            student_number TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'admin')),
            team_id INTEGER,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
            FOREIGN KEY(team_id) REFERENCES Teams(team_id)
        );

        CREATE TABLE IF NOT EXISTS Locations (
            location_id INTEGER PRIMARY KEY,
            building TEXT NOT NULL,
            room TEXT NOT NULL,
            UNIQUE(building, room)
        );

        CREATE TABLE IF NOT EXISTS Categories (
            category_id INTEGER PRIMARY KEY,
            category_name TEXT NOT NULL,
            issue_type TEXT NOT NULL,
            UNIQUE(category_name, issue_type)
        );

        CREATE TABLE IF NOT EXISTS Reports (
            report_id INTEGER PRIMARY KEY,
            creator_id INTEGER NOT NULL,
            location_id INTEGER NOT NULL,
            category_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open'
                CHECK(status IN ('Open', 'In Progress', 'Resolved')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            resolved_at TEXT,
            resolution TEXT,
            resolved_by INTEGER,
            admin_alert_sent INTEGER NOT NULL DEFAULT 0
                CHECK(admin_alert_sent IN (0, 1)),
            telegram_message_id INTEGER,
            FOREIGN KEY(creator_id) REFERENCES Users(user_id),
            FOREIGN KEY(location_id) REFERENCES Locations(location_id),
            FOREIGN KEY(category_id) REFERENCES Categories(category_id),
            FOREIGN KEY(resolved_by) REFERENCES Users(user_id)
        );

        CREATE TABLE IF NOT EXISTS ReportSupport (
            support_id INTEGER PRIMARY KEY,
            report_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            supported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(report_id, user_id),
            FOREIGN KEY(report_id) REFERENCES Reports(report_id),
            FOREIGN KEY(user_id) REFERENCES Users(user_id)
        );

        CREATE TABLE IF NOT EXISTS ReportHistory (
            history_id INTEGER PRIMARY KEY,
            report_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            old_status TEXT NOT NULL,
            new_status TEXT NOT NULL,
            note TEXT,
            changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(report_id) REFERENCES Reports(report_id),
            FOREIGN KEY(admin_id) REFERENCES Users(user_id)
        );

        CREATE TABLE IF NOT EXISTS Notifications (
            notification_id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL,
            report_id INTEGER NOT NULL,
            notification_type TEXT NOT NULL
                CHECK(notification_type IN ('RESOLVED')),
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            is_read INTEGER NOT NULL DEFAULT 0 CHECK(is_read IN (0, 1)),
            FOREIGN KEY(user_id) REFERENCES Users(user_id),
            FOREIGN KEY(report_id) REFERENCES Reports(report_id),
            UNIQUE(user_id, report_id, notification_type)
        );
        """)
        cols = [row[1] for row in conn.execute("PRAGMA table_info(Reports)").fetchall()]
        if "telegram_message_id" not in cols:
            conn.execute("ALTER TABLE Reports ADD COLUMN telegram_message_id INTEGER")


def seed_database():
    with connect_db() as conn:
        conn.execute("INSERT OR IGNORE INTO Teams(team_id, team_name) VALUES (1, 'Campus Operations')")

        users = [
            (101, "240101", "Team Member 1 (Reporter)", "user", None),
            (102, "240102", "Team Member 2 (Supporter)", "user", None),
            (103, "240103", "Instructor Student Demo", "user", None),
            (901, "ADMIN-1", "Instructor Admin Demo", "admin", 1),
        ]
        conn.executemany("""
            INSERT OR IGNORE INTO Users
            (user_id, student_number, full_name, role, team_id)
            VALUES (?, ?, ?, ?, ?)
        """, users)

        categories = [
            ("Technical", "Projector"),
            ("Technical", "Socket"),
            ("Technical", "Computer"),
            ("Furniture", "Chair"),
            ("Furniture", "Desk"),
            ("Cleaning", "Dirty classroom"),
            ("Cleaning", "Full trash bin"),
            ("Security", "Door lock"),
            ("Infrastructure", "Lighting"),
            ("Infrastructure", "Window"),
            ("Other", "General"),
        ]
        conn.executemany("""
            INSERT OR IGNORE INTO Categories(category_name, issue_type)
            VALUES (?, ?)
        """, categories)

        locations = [
            ("FLOOR 1", "101"),
            ("FLOOR 2", "204"),
            ("FLOOR Z", "Z-05"),
        ]
        conn.executemany("""
            INSERT OR IGNORE INTO Locations(building, room)
            VALUES (?, ?)
        """, locations)

        export_resolved_reports_file(conn)

    print("Database initialized with 3 users (101, 102, 103) and 1 admin (901).")


def format_duration(created_at_str, resolved_at_str):
    start = datetime.fromisoformat(created_at_str)
    end = datetime.fromisoformat(resolved_at_str)
    elapsed = end - start
    total_seconds = max(0, int(elapsed.total_seconds()))
    days, rem = divmod(total_seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h {minutes}m"
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m {seconds}s"


def export_resolved_reports_file(conn):
    rows = conn.execute("""
        SELECT r.report_id, l.building, l.room,
               c.category_name, c.issue_type, r.description,
               r.created_at, r.resolved_at, r.resolution,
               resolver.full_name AS resolver,
               COUNT(DISTINCT s.user_id) AS supporters
        FROM Reports r
        JOIN Locations l ON l.location_id = r.location_id
        JOIN Categories c ON c.category_id = r.category_id
        LEFT JOIN Users resolver ON resolver.user_id = r.resolved_by
        LEFT JOIN ReportSupport s ON s.report_id = r.report_id
        WHERE r.status = 'Resolved'
        GROUP BY r.report_id
        ORDER BY r.resolved_at ASC
    """).fetchall()

    lines = [
        "============================================================",
        "CAMPUSFIX — RESOLVED ISSUES LOG",
        f"Last Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "============================================================",
        "",
    ]

    if not rows:
        lines.append("No resolved issues recorded yet.")
    else:
        for row in rows:
            duration_str = format_duration(row["created_at"], row["resolved_at"])
            lines.extend([
                f"Report #{row['report_id']} | Location: {row['building']} - {row['room']}",
                f"Category: {row['category_name']} / {row['issue_type']}",
                f"Issue: {row['description']}",
                f"Created At: {row['created_at']}",
                f"Resolved At: {row['resolved_at']}",
                f"Resolution Duration: {duration_str}",
                f"Supporters Count: {row['supporters']}",
                f"Resolution Note: {row['resolution']}",
                f"Resolved By: {row['resolver'] or 'Admin'}",
                "-" * 60,
            ])

    with open(RESOLVED_LOG_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def get_user(conn, user_id):
    user = conn.execute("""
        SELECT user_id, student_number, full_name, role, team_id, active
        FROM Users WHERE user_id = ?
    """, (user_id,)).fetchone()
    if user is None or user["active"] != 1:
        raise ValueError("User not found or inactive. Run 'seed' and check the user ID.")
    return user


def require_admin(user):
    if user["role"] != "admin":
        raise ValueError("Permission denied: this command requires an admin account.")


def get_or_create_location(conn, building, room):
    conn.execute("""
        INSERT OR IGNORE INTO Locations(building, room) VALUES (?, ?)
    """, (building.strip().upper(), room.strip().upper()))
    return conn.execute("""
        SELECT location_id FROM Locations
        WHERE building = ? AND room = ?
    """, (building.strip().upper(), room.strip().upper())).fetchone()["location_id"]


def get_category(conn, category_name, issue_type):
    conn.execute("""
        INSERT OR IGNORE INTO Categories(category_name, issue_type) VALUES (?, ?)
    """, (category_name, issue_type))
    row = conn.execute("""
        SELECT category_id FROM Categories
        WHERE category_name = ? AND issue_type = ?
    """, (category_name, issue_type)).fetchone()
    return row["category_id"]


def support_count(conn, report_id):
    return conn.execute("""
        SELECT COUNT(*) FROM ReportSupport WHERE report_id = ?
    """, (report_id,)).fetchone()[0]


def register_support_and_alert(conn, report_id, user_id, source_label="CLI"):
    report = conn.execute("""
        SELECT r.report_id, r.creator_id, r.status, r.description, l.building, l.room
        FROM Reports r
        JOIN Locations l ON l.location_id = r.location_id
        WHERE r.report_id = ?
    """, (report_id,)).fetchone()

    if report is None:
        return "not_found", 0
    if report["status"] == "Resolved":
        return "resolved", 0
    if report["creator_id"] == user_id:
        return "self", 0

    try:
        conn.execute("""
            INSERT INTO ReportSupport(report_id, user_id)
            VALUES (?, ?)
        """, (report_id, user_id))
    except sqlite3.IntegrityError:
        return "duplicate", support_count(conn, report_id)

    count = support_count(conn, report_id)
    if count == 1:
        conn.execute("""
            UPDATE Reports SET admin_alert_sent = 1
            WHERE report_id = ? AND admin_alert_sent = 0
        """, (report_id,))
        alert_msg = (
            f"🚨 CampusFix Admin Alert\n"
            f"Report #{report_id} received community support ({source_label})!\n"
            f"Location: {report['building']} - {report['room']}\n"
            f"Issue: {report['description']}\n"
            f"Total Supporters: {count}\n"
            f"To resolve: /resolve {report_id} Resolution note"
        )
        send_telegram_message(alert_msg, chat_id=TELEGRAM_CHAT_ID)

    return "added", count

