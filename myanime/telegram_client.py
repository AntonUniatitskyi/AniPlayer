import logging
import requests
from django.conf import settings

logger = logging.getLogger(__name__)

def send_message(chat_id: int | str, text: str, reply_markup: dict | None = None, parse_mode: str = 'HTML') -> bool:
    token = getattr(settings, 'TG_BOT_TOKEN', '')
    if not token or not chat_id:
        logger.warning("Telegram send skipped: missing TG_BOT_TOKEN or chat_id")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        response = requests.post(url, json=payload, timeout=5)
        if not response.ok:
            logger.error("Telegram API returned HTTP %s", response.status_code)
            return False
        return bool(response.json().get("ok", False))
    except requests.RequestException as e:
        logger.error("Telegram API request failed: %s", type(e).__name__)
        return False