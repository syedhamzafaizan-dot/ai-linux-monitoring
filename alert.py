"""Send messages to Google Chat via an incoming webhook."""
import os
from pathlib import Path

import requests


def _load_env():
    """Read KEY="value" lines from .env next to this file, if present."""
    env = Path(__file__).resolve().parent / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def send_chat(text):
    _load_env()
    url = os.environ.get("GCHAT_WEBHOOK_URL")
    if not url:
        raise RuntimeError("GCHAT_WEBHOOK_URL is not set")
    r = requests.post(url, json={"text": text}, timeout=10)
    r.raise_for_status()


if __name__ == "__main__":
    send_chat("✅ Test message from anomaly-monitor")
    print("sent")
