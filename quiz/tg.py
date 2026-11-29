"""Telegram Bot API bilan ishlash uchun kichik yordamchi (bot jarayoni ham, sayt ham shundan foydalanadi)."""
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)


class TgError(Exception):
    pass


def api(method, http_timeout=20, files=None, **params):
    """Bot API metodini chaqiradi va `result` ni qaytaradi; xato bo'lsa TgError."""
    if not settings.BOT_TOKEN:
        raise TgError("BOT_TOKEN sozlanmagan")
    params = {k: v for k, v in params.items() if v is not None}
    url = f"https://api.telegram.org/bot{settings.BOT_TOKEN}/{method}"
    try:
        if files:  # fayl yuborilganda parametrlar form-data sifatida ketadi
            import json
            data = {k: (json.dumps(v) if isinstance(v, (dict, list, bool)) else v) for k, v in params.items()}
            r = requests.post(url, data=data, files=files, timeout=http_timeout)
        else:
            r = requests.post(url, json=params, timeout=http_timeout)
        body = r.json()
    except (requests.RequestException, ValueError) as e:
        raise TgError(f"{method}: {e}") from e
    if not body.get("ok"):
        raise TgError(f"{method}: {body.get('description')}")
    return body["result"]


def safe(method, **kwargs):
    """api() ning xatoni yutadigan varianti: xabar yetib bormasa ham asosiy ish to'xtamasin."""
    try:
        return api(method, **kwargs)
    except TgError as e:
        log.warning("Telegram: %s", e)
        return None


def download_file(file_id):
    """Telegram serveridagi faylni (masalan, chek rasmini) baytlar ko'rinishida qaytaradi."""
    info = api("getFile", file_id=file_id)
    url = f"https://api.telegram.org/file/bot{settings.BOT_TOKEN}/{info['file_path']}"
    try:
        r = requests.get(url, timeout=40)
        r.raise_for_status()
    except requests.RequestException as e:
        raise TgError(f"faylni yuklab bo'lmadi: {e}") from e
    return r.content, info["file_path"].rsplit("/", 1)[-1]
