"""Yangilik yuborish: admin panelda yozilgan xabarni bot orqali foydalanuvchilarga tarqatadi.

Yuborish orqa fonda (alohida oqimda) ketadi — admin sahifasi kutib qolmaydi. Har bir yuborilgan xabardan keyin
holat bazaga yoziladi (nechta yetib bordi, qayerda to'xtadi), shuning uchun server qayta ishga tushsa ham
admin paneldagi "Davom ettirish" amali qolgan joyidan davom ettiradi va hech kimga ikki marta bormaydi.
Yangilik o'chirilsa, yuborish to'xtaydi.
"""
import logging
import re
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.db.models import F
from django.utils import timezone

from . import tg
from .models import Broadcast, TelegramUser

log = logging.getLogger(__name__)

PER_SECOND = 20                      # Telegram cheklovi (~30 xabar/soniya) dan pastroq
STALE_AFTER = timedelta(minutes=2)   # "Yuborilmoqda" holati shuncha vaqt yangilanmasa — to'xtab qolgan deb hisoblanadi


def recipients(b):
    users = TelegramUser.objects.filter(is_blocked=False)
    return users.filter(is_admin=True) if b.audience == Broadcast.ADMINS else users


def button(b):
    url = settings.WEBAPP_URL
    if not b.with_button or not url.startswith("https://"):
        return None
    return {"inline_keyboard": [[{"text": "📝 Testni ochish", "web_app": {"url": url}}]]}


def send_one(chat_id, text, reply_markup):
    """Bitta foydalanuvchiga yuboradi. Telegram "sekinroq" desa — kutib, qayta urinadi. Qaytaradi: yetib bordimi."""
    for _ in range(3):
        try:
            tg.api("sendMessage", chat_id=chat_id, text=text, reply_markup=reply_markup)
            return True
        except tg.TgError as e:
            wait = re.search(r"retry after (\d+)", str(e))
            if not wait:
                return False  # botni bloklagan, o'chirilgan profil va h.k.
            time.sleep(int(wait.group(1)) + 1)
    return False


def is_stalled(b):
    return b.status == Broadcast.SENDING and timezone.now() - b.updated_at > STALE_AFTER


def run(broadcast_id, pause=1 / PER_SECOND):
    """Yangilikni yuboradi (yoki to'xtab qolganini davom ettiradi). Bir vaqtda faqat bitta oqim ishlaydi."""
    now = timezone.now()
    fresh = Broadcast.objects.filter(pk=broadcast_id, status=Broadcast.NEW)
    stalled = Broadcast.objects.filter(pk=broadcast_id, status=Broadcast.SENDING, updated_at__lt=now - STALE_AFTER)
    if not (fresh.update(status=Broadcast.SENDING, updated_at=now)
            or stalled.update(updated_at=now)):
        return None
    b = Broadcast.objects.get(pk=broadcast_id)
    todo = list(recipients(b).filter(id__gt=b.cursor).order_by("id").values_list("id", "tg_id"))
    if not b.total:
        Broadcast.objects.filter(pk=b.pk).update(total=len(todo))
    markup = button(b)
    for user_id, chat_id in todo:
        ok = send_one(chat_id, b.text, markup)
        alive = Broadcast.objects.filter(pk=b.pk).update(
            sent=F("sent") + (1 if ok else 0), failed=F("failed") + (0 if ok else 1),
            cursor=user_id, updated_at=timezone.now())
        if not alive:  # yangilik admin paneldan o'chirilgan — yuborish to'xtatiladi
            return None
        if pause:
            time.sleep(pause)
    Broadcast.objects.filter(pk=b.pk).update(status=Broadcast.DONE, finished_at=timezone.now(),
                                             updated_at=timezone.now())
    return Broadcast.objects.get(pk=b.pk)


def start(broadcast_id):
    """Yuborishni orqa fonda boshlaydi."""
    def work():
        try:
            run(broadcast_id)
        except Exception:
            log.exception("Yangilik #%s yuborishda xato", broadcast_id)
        finally:
            connection.close()

    threading.Thread(target=work, name=f"broadcast-{broadcast_id}", daemon=True).start()
