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