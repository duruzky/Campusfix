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

# --- TELEGRAM INTERACTIVE BOT FLOW ---

def get_or_create_tg_user(conn, tg_user, role="user"):
    tg_id = tg_user["id"]
    student_no = f"TG-{tg_id}"
    full_name = f"{tg_user.get('first_name', '')} {tg_user.get('last_name', '')}".strip() or "Telegram User"
    row = conn.execute("SELECT user_id FROM Users WHERE student_number = ?", (student_no,)).fetchone()
    if row:
        return row["user_id"]
    cur = conn.execute("""
        INSERT INTO Users (student_number, full_name, role, team_id)
        VALUES (?, ?, ?, NULL)
    """, (student_no, full_name, role))
    return cur.lastrowid


def build_floor_keyboard():
    rows = []
    current_row = []
    for label, code in FLOORS:
        current_row.append({"text": label, "callback_data": f"floor:{code}"})
        if len(current_row) == 3:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)
    return {"inline_keyboard": rows}


def build_room_keyboard(floor_code):
    if floor_code == "Garden":
        rooms = ["Garden-Main", "Gazebo", "Parking-Lot", "Main-Entrance"]
    elif floor_code == "-2":
        rooms = [f"B2-{i:02d}" for i in range(1, 11)]
    elif floor_code == "-1":
        rooms = [f"B1-{i:02d}" for i in range(1, 11)]
    elif floor_code == "Z":
        rooms = [f"Z-{i:02d}" for i in range(1, 16)]
    else:
        rooms = [f"{floor_code}{i:02d}" for i in range(1, 16)]

    rows = []
    current_row = []
    for r in rooms:
        current_row.append({"text": r, "callback_data": f"room:{floor_code}:{r}"})
        if len(current_row) == 3:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)
    rows.append([{"text": "⬅️ Back to Floors", "callback_data": "back_floor"}])
    return {"inline_keyboard": rows}


def build_issue_keyboard(floor_code, room):
    buttons = [
        ("⚡ Power Outage", "elec"),
        ("🔌 Socket Broken", "socket"),
        ("❄️ AC / Heating", "ac"),
        ("📽️ Projector", "proj"),
        ("💻 Computer", "pc"),
        ("💡 Lighting / Lamp", "light"),
        ("🚪 Door Lock / Window", "lock"),
        ("🧹 Dirty Room / Trash", "clean"),
        ("🪑 Desk / Chair", "chair"),
        ("✍️ Other (Type Issue)", "other"),
    ]
    rows = []
    for i in range(0, len(buttons), 2):
        pair = buttons[i:i+2]
        rows.append([
            {"text": lbl, "callback_data": f"issue:{floor_code}:{room}:{code}"}
            for lbl, code in pair
        ])
    rows.append([{"text": "⬅️ Back to Rooms", "callback_data": f"floor:{floor_code}"}])
    return {"inline_keyboard": rows}


def submit_telegram_report(tg_user, floor_code, room, category_name, issue_type, description):
    with connect_db() as conn:
        user_id = get_or_create_tg_user(conn, tg_user)
        building_label = f"Floor {floor_code}" if floor_code != "Garden" else "Garden"
        location_id = get_or_create_location(conn, building_label, room)
        category_id = get_category(conn, category_name, issue_type)

        existing = conn.execute("""
            SELECT report_id, creator_id, description
            FROM Reports
            WHERE location_id = ? AND category_id = ?
              AND status IN ('Open', 'In Progress')
            ORDER BY report_id LIMIT 1
        """, (location_id, category_id)).fetchone()

        if existing:
            report_id = existing["report_id"]
            status_code, count = register_support_and_alert(conn, report_id, user_id, source_label="Telegram Menu")
            if status_code == "self":
                return f"ℹ️ You already have an open report (#{report_id}) for this issue in {room}."
            if status_code == "duplicate":
                return f"ℹ️ You have already supported Report #{report_id}."
            return (
                f"🤝 This issue was already reported (Report #{report_id}).\n"
                f"+1 support has been added to the existing report! (Total supporters: {count})"
            )

        cur = conn.execute("""
            INSERT INTO Reports (creator_id, location_id, category_id, description)
            VALUES (?, ?, ?, ?)
        """, (user_id, location_id, category_id, description))
        report_id = cur.lastrowid

        group_msg = (
            f"📢 New Campus Issue Report (Report #{report_id})\n"
            f"📍 Floor / Area: {building_label}\n"
            f"🚪 Room: {room}\n"
            f"🔧 Issue: {description}\n"
            f"👤 Reported by: {tg_user.get('first_name', 'Student')}\n\n"
            f"👍 React with 👍 to support this issue!\n"
            f"🛠️ Admin resolve command: /resolve {report_id} Resolution note"
        )
        sent_msg_id = send_telegram_message(group_msg, chat_id=TELEGRAM_CHAT_ID)
        if sent_msg_id:
            conn.execute(
                "UPDATE Reports SET telegram_message_id = ? WHERE report_id = ?",
                (sent_msg_id, report_id)
            )

        return (
            f"✅ Your report has been saved to campusfix.db! (Report #{report_id})\n"
            f"📍 Location: {building_label} — {room}\n"
            f"🔧 Issue: {description}\n"
            f"Status: Open (Forwarded to the admin group)"
        )


def handle_telegram_reaction(reaction_update):
    chat_id = reaction_update.get("chat", {}).get("id")
    message_id = reaction_update.get("message_id")
    tg_user = reaction_update.get("user")
    new_reactions = reaction_update.get("new_reaction", [])

    if not tg_user or str(chat_id) != str(TELEGRAM_CHAT_ID):
        return

    has_thumbs_up = any(
        r.get("type") == "emoji" and r.get("emoji") == "👍"
        for r in new_reactions
    )
    if not has_thumbs_up:
        return

    with connect_db() as conn:
        report = conn.execute(
            "SELECT report_id FROM Reports WHERE telegram_message_id = ?",
            (message_id,)
        ).fetchone()
        if not report:
            return

        user_id = get_or_create_tg_user(conn, tg_user, role="user")
        status_code, count = register_support_and_alert(
            conn, report["report_id"], user_id, source_label="👍 Reaction"
        )
        if status_code == "added":
            user_name = tg_user.get("first_name", "Student")
            send_telegram_message(
                f"👍 {user_name} supported Report #{report['report_id']} via reaction! (Total supporters: {count})",
                chat_id=TELEGRAM_CHAT_ID
            )


def resolve_telegram_report(tg_user, chat_id, raw_text):
    if not is_authorized_admin(tg_user["id"], chat_id):
        return "⛔ Only authorized admins in the operations group can run this command."

    parts = raw_text.split(maxsplit=2)
    if len(parts) < 3 or not parts[1].isdigit():
        return (
            "⚠️ Invalid usage.\n"
            "Correct format: /resolve <report_id> <resolution_note>\n"
            "Example: /resolve 1 Replaced projector HDMI cable"
        )

    report_id = int(parts[1])
    resolution_text = parts[2].strip()

    with connect_db() as conn:
        admin_id = get_or_create_tg_user(conn, tg_user, role="admin")
        report = conn.execute("""
            SELECT r.report_id, r.status, r.creator_id, r.description, r.created_at, l.building, l.room
            FROM Reports r
            JOIN Locations l ON l.location_id = r.location_id
            WHERE r.report_id = ?
        """, (report_id,)).fetchone()

        if report is None:
            return f"❌ Report #{report_id} does not exist."
        if report["status"] == "Resolved":
            return f"ℹ️ Report #{report_id} is already resolved."

        resolved_at_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            UPDATE Reports
            SET status = 'Resolved',
                resolved_at = ?,
                resolution = ?,
                resolved_by = ?
            WHERE report_id = ?
        """, (resolved_at_str, resolution_text, admin_id, report_id))

        conn.execute("""
            INSERT INTO ReportHistory (report_id, admin_id, old_status, new_status, note)
            VALUES (?, ?, ?, 'Resolved', ?)
        """, (report_id, admin_id, report["status"], resolution_text))

        recipients = {report["creator_id"]}
        supporters = conn.execute("SELECT user_id FROM ReportSupport WHERE report_id = ?", (report_id,)).fetchall()
        recipients.update(row["user_id"] for row in supporters)

        notif_msg = f"Report #{report_id} has been resolved. {resolution_text}"
        for recipient_id in recipients:
            conn.execute("""
                INSERT OR IGNORE INTO Notifications (user_id, report_id, notification_type, message)
                VALUES (?, ?, 'RESOLVED', ?)
            """, (recipient_id, report_id, notif_msg))

        export_resolved_reports_file(conn)
        duration_str = format_duration(report["created_at"], resolved_at_str)

    admin_name = tg_user.get("first_name", "Admin")
    resolved_msg = (
        f"✅ CampusFix Issue Resolved!\n"
        f"🆔 Report: #{report_id}\n"
        f"📍 Location: {report['building']} — {report['room']}\n"
        f"🔧 Issue: {report['description']}\n"
        f"🛠️ Resolution: {resolution_text}\n"
        f"⏱️ Resolution Time: {duration_str}\n"
        f"👷 Resolved By: {admin_name}\n"
        f"📄 Logged to: {RESOLVED_LOG_FILE}"
    )
    send_telegram_message(resolved_msg, chat_id=TELEGRAM_CHAT_ID)

    if str(chat_id) != str(TELEGRAM_CHAT_ID):
        return f"✅ Report #{report_id} marked as Resolved ({duration_str}) and saved to {RESOLVED_LOG_FILE}."
    return None


def run_telegram_bot():
    initialize_database()
    seed_database()
    print("🤖 CampusFix Telegram Bot is listening... (Press Ctrl+C to stop)")
    print("Commands: /report to submit | /resolve <id> <note> to close | 👍 reaction to support")

    offset = 0
    waiting_custom_text = {}
    allowed_updates = json.dumps(["message", "callback_query", "message_reaction"])

    while True:
        res = telegram_api("getUpdates", {
            "offset": offset,
            "timeout": 20,
            "allowed_updates": allowed_updates
        })
        if not res.get("ok"):
            time.sleep(2)
            continue

        for update in res.get("result", []):
            offset = update["update_id"] + 1

            if "message_reaction" in update:
                handle_telegram_reaction(update["message_reaction"])

            elif "callback_query" in update:
                cq = update["callback_query"]
                cq_id = cq["id"]
                data = cq.get("data", "")
                msg = cq.get("message", {})
                chat_id = msg.get("chat", {}).get("id")
                message_id = msg.get("message_id")
                from_user = cq["from"]

                telegram_api("answerCallbackQuery", {"callback_query_id": cq_id})

                if data == "back_floor":
                    waiting_custom_text.pop(from_user["id"], None)
                    edit_telegram_message(
                        chat_id, message_id,
                        "🏢 Please select the Floor / Area where the issue is located:",
                        build_floor_keyboard()
                    )

                elif data.startswith("floor:"):
                    floor_code = data.split(":", 1)[1]
                    waiting_custom_text.pop(from_user["id"], None)
                    edit_telegram_message(
                        chat_id, message_id,
                        f"📍 Selected Floor/Area: {floor_code}\nNow select the Room / Classroom:",
                        build_room_keyboard(floor_code)
                    )

                elif data.startswith("room:"):
                    _, floor_code, room = data.split(":", 2)
                    waiting_custom_text.pop(from_user["id"], None)
                    edit_telegram_message(
                        chat_id, message_id,
                        f"📍 Location: Floor {floor_code} — {room}\nPlease select the issue type:",
                        build_issue_keyboard(floor_code, room)
                    )

                elif data.startswith("issue:"):
                    _, floor_code, room, issue_code = data.split(":", 3)
                    if issue_code == "other":
                        waiting_custom_text[from_user["id"]] = {"floor": floor_code, "room": room}
                        edit_telegram_message(
                            chat_id, message_id,
                            f"📍 Location: Floor {floor_code} — {room}\n"
                            f"✍️ Please type a short description of the issue and send it:"
                        )
                    else:
                        cat_name, issue_type, desc = COMMON_ISSUES[issue_code]
                        reply_text = submit_telegram_report(
                            from_user, floor_code, room, cat_name, issue_type, desc
                        )
                        edit_telegram_message(chat_id, message_id, reply_text)

            elif "message" in update and "text" in update["message"]:
                msg = update["message"]
                chat_id = msg["chat"]["id"]
                from_user = msg["from"]
                text = msg["text"].strip()

                if text.startswith("/start") or text.startswith("/report"):
                    waiting_custom_text.pop(from_user["id"], None)
                    send_telegram_message(
                        "🏢 Welcome to CampusFix Issue Tracker!\n"
                        "Please select the Floor / Area where the issue occurred:",
                        chat_id=chat_id,
                        reply_markup=build_floor_keyboard()
                    )
                elif text.startswith("/resolve"):
                    reply = resolve_telegram_report(from_user, chat_id, text)
                    if reply:
                        send_telegram_message(reply, chat_id=chat_id)
                elif from_user["id"] in waiting_custom_text:
                    state = waiting_custom_text.pop(from_user["id"])
                    reply_text = submit_telegram_report(
                        from_user,
                        state["floor"],
                        state["room"],
                        "Other",
                        "General",
                        text
                    )
                    send_telegram_message(reply_text, chat_id=chat_id)
# --- EXISTING CLI FUNCTIONS ---

def create_report(args):
    with connect_db() as conn:
        user = get_user(conn, args.user_id)
        if user["role"] != "user":
            raise ValueError("Only student users can create reports in this demo.")

        location_id = get_or_create_location(conn, args.building, args.room)
        category_id = get_category(conn, args.category, args.issue_type)

        existing = conn.execute("""
            SELECT report_id, description
            FROM Reports
            WHERE location_id = ? AND category_id = ?
              AND status IN ('Open', 'In Progress')
            ORDER BY report_id
            LIMIT 1
        """, (location_id, category_id)).fetchone()

        if existing:
            print(f"Possible duplicate: report #{existing['report_id']} already exists.")
            print(f"Existing description: {existing['description']}")
            print(f"Support it with: python3 app.py support --user-id {args.user_id} --report-id {existing['report_id']}")
            return

        cur = conn.execute("""
            INSERT INTO Reports
            (creator_id, location_id, category_id, description)
            VALUES (?, ?, ?, ?)
        """, (args.user_id, location_id, category_id, args.description.strip()))
        report_id = cur.lastrowid
        print(f"Report #{report_id} created. Status: Open. Support count: 0.")


def support_report(args):
    with connect_db() as conn:
        get_user(conn, args.user_id)
        report = conn.execute("""
            SELECT report_id, creator_id, status
            FROM Reports WHERE report_id = ?
        """, (args.report_id,)).fetchone()

        if report is None:
            raise ValueError("Report does not exist.")
        if report["status"] == "Resolved":
            raise ValueError("This report is already resolved.")
        if report["creator_id"] == args.user_id:
            raise ValueError("The report creator cannot support their own report.")

        status_code, count = register_support_and_alert(conn, args.report_id, args.user_id, source_label="CLI")
        if status_code == "duplicate":
            raise ValueError("You have already supported this report.")

        print(f"Report #{args.report_id} supported. Total supporters: {count}.")
        if count == 1:
            print("Telegram notification sent to admin group.")


def list_reports(args):
    with connect_db() as conn:
        get_user(conn, args.user_id)
        rows = conn.execute("""
            SELECT r.report_id, l.building, l.room,
                   c.category_name, c.issue_type, r.description,
                   r.status, r.created_at,
                   u.full_name AS creator,
                   COUNT(s.support_id) AS supporters
            FROM Reports r
            JOIN Locations l ON l.location_id = r.location_id
            JOIN Categories c ON c.category_id = r.category_id
            JOIN Users u ON u.user_id = r.creator_id
            LEFT JOIN ReportSupport s ON s.report_id = r.report_id
            GROUP BY r.report_id
            ORDER BY supporters DESC, r.created_at ASC
        """).fetchall()

        if not rows:
            print("No reports yet.")
            return
        for row in rows:
            print(
                f"#{row['report_id']} | {row['building']} {row['room']} | "
                f"{row['category_name']} / {row['issue_type']} | "
                f"{row['status']} | supporters: {row['supporters']}\n"
                f"  {row['description']} | by {row['creator']} | {row['created_at']}"
            )


def list_categories(args):
    with connect_db() as conn:
        get_user(conn, args.user_id)
        rows = conn.execute("""
            SELECT category_name, issue_type
            FROM Categories ORDER BY category_name, issue_type
        """).fetchall()
        for row in rows:
            print(f"{row['category_name']} — {row['issue_type']}")


def update_status(args):
    with connect_db() as conn:
        admin = get_user(conn, args.user_id)
        require_admin(admin)
        report = conn.execute("""
            SELECT report_id, status, creator_id
            FROM Reports WHERE report_id = ?
        """, (args.report_id,)).fetchone()
        if report is None:
            raise ValueError("Report does not exist.")
        if report["status"] == "Resolved":
            raise ValueError("Resolved reports cannot be changed in this demo.")

        conn.execute("UPDATE Reports SET status = ? WHERE report_id = ?", (args.status, args.report_id))
        conn.execute("""
            INSERT INTO ReportHistory (report_id, admin_id, old_status, new_status, note)
            VALUES (?, ?, ?, ?, ?)
        """, (args.report_id, args.user_id, report["status"], args.status, args.note))
        print(f"Report #{args.report_id}: {report['status']} -> {args.status}")


def resolve_report(args):
    with connect_db() as conn:
        admin = get_user(conn, args.user_id)
        require_admin(admin)
        report = conn.execute("""
            SELECT report_id, status, creator_id, created_at
            FROM Reports WHERE report_id = ?
        """, (args.report_id,)).fetchone()
        if report is None:
            raise ValueError("Report does not exist.")
        if report["status"] == "Resolved":
            raise ValueError("This report is already resolved.")

        resolved_at_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            UPDATE Reports
            SET status = 'Resolved',
                resolved_at = ?,
                resolution = ?,
                resolved_by = ?
            WHERE report_id = ?
        """, (resolved_at_str, args.resolution, args.user_id, args.report_id))

        conn.execute("""
            INSERT INTO ReportHistory (report_id, admin_id, old_status, new_status, note)
            VALUES (?, ?, ?, 'Resolved', ?)
        """, (args.report_id, args.user_id, report["status"], args.resolution))

        recipients = {report["creator_id"]}
        supporters = conn.execute("SELECT user_id FROM ReportSupport WHERE report_id = ?", (args.report_id,)).fetchall()
        recipients.update(row["user_id"] for row in supporters)

        message = f"Report #{args.report_id} has been resolved. {args.resolution}"
        for recipient_id in recipients:
            conn.execute("""
                INSERT OR IGNORE INTO Notifications (user_id, report_id, notification_type, message)
                VALUES (?, ?, 'RESOLVED', ?)
            """, (recipient_id, args.report_id, message))

        export_resolved_reports_file(conn)
        duration_str = format_duration(report["created_at"], resolved_at_str)

        print(f"Report #{args.report_id} marked as Resolved (Duration: {duration_str}).")
        print(f"Resolved log exported to {RESOLVED_LOG_FILE}.")
        resolved_msg = (
            f"✅ CampusFix Resolved\n"
            f"Report #{args.report_id} has been resolved.\n"
            f"Resolution: {args.resolution}\n"
            f"⏱️ Resolution Time: {duration_str}\n"
            f"📄 Logged to: {RESOLVED_LOG_FILE}"
        )
        if send_telegram_message(resolved_msg):
            print("Telegram resolution update sent to group.")


def show_history(args):
    with connect_db() as conn:
        get_user(conn, args.user_id)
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
            ORDER BY r.resolved_at DESC
        """).fetchall()

        if not rows:
            print("No resolved reports in history.")
            return
        for row in rows:
            duration_str = format_duration(row["created_at"], row["resolved_at"])
            print(
                f"#{row['report_id']} | {row['building']} {row['room']} | "
                f"{row['category_name']} / {row['issue_type']}\n"
                f"  Reported: {row['created_at']} | Resolved: {row['resolved_at']}\n"
                f"  Resolution time: {duration_str} | Supporters: {row['supporters']}\n"
                f"  Resolution: {row['resolution']} | Resolved by: {row['resolver'] or 'Admin'}"
            )


def my_notifications(args):
    with connect_db() as conn:
        get_user(conn, args.user_id)
        rows = conn.execute("""
            SELECT notification_id, report_id, message, created_at, is_read
            FROM Notifications WHERE user_id = ? ORDER BY created_at DESC
        """, (args.user_id,)).fetchall()
        if not rows:
            print("You have no notifications.")
            return
        for row in rows:
            print(
                f"Notification #{row['notification_id']} | Report #{row['report_id']} | "
                f"{row['created_at']} | {'Read' if row['is_read'] else 'Unread'}\n  {row['message']}"
            )


def mark_notification_read(args):
    with connect_db() as conn:
        get_user(conn, args.user_id)
        cur = conn.execute("""
            UPDATE Notifications SET is_read = 1
            WHERE notification_id = ? AND user_id = ?
        """, (args.notification_id, args.user_id))
        if cur.rowcount == 0:
            raise ValueError("Notification not found for this user.")
        print("Notification marked as read.")


def delete_report(args):
    with connect_db() as conn:
        user = get_user(conn, args.user_id)
        report = conn.execute("SELECT report_id, creator_id, status FROM Reports WHERE report_id = ?", (args.report_id,)).fetchone()
        if report is None:
            raise ValueError("Report does not exist.")
        if report["creator_id"] != args.user_id and user["role"] != "admin":
            raise ValueError("You can delete only your own report.")
        if report["status"] != "Open":
            raise ValueError("Only an Open report can be deleted.")
        if support_count(conn, args.report_id) > 0:
            raise ValueError("A supported report cannot be deleted.")
        conn.execute("DELETE FROM Reports WHERE report_id = ?", (args.report_id,))
        print(f"Report #{args.report_id} deleted.")


def build_parser():
    parser = argparse.ArgumentParser(description="CampusFix — community-supported campus issue tracker")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Create the database tables")
    sub.add_parser("seed", help="Insert demo users (101, 102, 103, 901), teams, categories and locations")
    sub.add_parser("bot", help="Run interactive Telegram bot for reporting, reaction support, and resolving")

    p = sub.add_parser("categories", help="List available issue categories")
    p.add_argument("--user-id", type=int, required=True)
    p.set_defaults(func=list_categories)

    p = sub.add_parser("report", help="Create a campus issue report")
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--building", required=True)
    p.add_argument("--room", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--issue-type", required=True)
    p.add_argument("--description", required=True)
    p.set_defaults(func=create_report)

    p = sub.add_parser("support", help="Support an existing report")
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--report-id", type=int, required=True)
    p.set_defaults(func=support_report)

    p = sub.add_parser("delete-report", help="Delete an unsupported Open report")
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--report-id", type=int, required=True)
    p.set_defaults(func=delete_report)

    p = sub.add_parser("reports", help="List reports by support count")
    p.add_argument("--user-id", type=int, required=True)
    p.set_defaults(func=list_reports)

    p = sub.add_parser("status", help="Admin: change report status")
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--report-id", type=int, required=True)
    p.add_argument("--status", choices=["Open", "In Progress"], required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=update_status)

    p = sub.add_parser("resolve", help="Admin: resolve a report")
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--report-id", type=int, required=True)
    p.add_argument("--resolution", required=True)
    p.set_defaults(func=resolve_report)

    p = sub.add_parser("history", help="Show all resolved reports")
    p.add_argument("--user-id", type=int, required=True)
    p.set_defaults(func=show_history)

    p = sub.add_parser("notifications", help="Show the current user's notifications")
    p.add_argument("--user-id", type=int, required=True)
    p.set_defaults(func=my_notifications)

    p = sub.add_parser("read-notification", help="Mark a notification as read")
    p.add_argument("--user-id", type=int, required=True)
    p.add_argument("--notification-id", type=int, required=True)
    p.set_defaults(func=mark_notification_read)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "init":
            initialize_database()
        elif args.command == "seed":
            initialize_database()
            seed_database()
        elif args.command == "bot":
            run_telegram_bot()
        else:
            args.func(args)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()