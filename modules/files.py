"""Restore-file persistence and webhook notifications."""

import os
import platform
from urllib.parse import urlparse

import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESTORE_FILENAME = ".sniper"


def make_restore(sites, username):
    """Write a .sniper restore file pointing at the last scanned site."""
    if not sites:
        return
    try:
        site = sites[-1]
        url = site["url"]
        parsed = urlparse(url)
        path = parsed.path.rstrip("/")

        if path.endswith("/" + username):
            path = path[: -(len(username) + 1)]

        base_url = parsed._replace(path=path).geturl()

        with open(RESTORE_FILENAME, "w", encoding="utf-8") as f:
            f.write(
                "=====Sniper Restore File=====\n"
                f"URL = {base_url}\n"
                f"FOUND = {site['found']}\n"
                f"STATUS = {site['status']}\n"
            )
        print(f"[+] Restore file created: {base_url}")
    except Exception as exc:
        print(f"[!] Failed to write restore file: {exc}")


def use_restore_answer(answer):
    """Accept Enter, y, or yes for the [Y/n] restore prompt."""
    return str(answer).strip().lower() in ("", "y", "yes")


def load_restore():
    """Return the saved base URL from .sniper if the user chooses to resume."""
    try:
        with open(RESTORE_FILENAME, "r", encoding="utf-8") as f:
            lines = f.readlines()

        for line in lines:
            if line.startswith("URL = "):
                url = line.strip().split(" = ", 1)[1]
                print("=" * 46)
                print("Found restore file!")
                print("=" * 46)
                if use_restore_answer(input("Use Restore File? [Y/n] ")):
                    return url
                return None
    except FileNotFoundError:
        return None
    except Exception as exc:
        print(f"[!] Failed to read restore file: {exc}")

    return None


def send_webhook(webhook_url, username, message, msg_type="info"):
    """Send a Discord-compatible embed notification to a webhook URL."""
    color_map = {
        "info": ("Online", 65280),
        "site": ("Online", 65280),
        "error": ("Error", 16711680),
    }
    if msg_type not in color_map:
        print(f"[!] Unknown webhook type: {msg_type}")
        return False

    status_label, embed_color = color_map[msg_type]
    payload = {
        "username": "Sniper Webhook",
        "embeds": [
            {
                "title": "Sniper Webhook",
                "description": str(message),
                "color": embed_color,
                "fields": [
                    {"name": "Target", "value": str(username), "inline": True},
                    {"name": "Status", "value": status_label, "inline": True},
                    {"name": "Server", "value": platform.node(), "inline": True},
                ],
            }
        ],
    }

    try:
        response = requests.post(webhook_url, json=payload, timeout=10)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"[!] Webhook notification failed: {exc}")
        return False
    return True
