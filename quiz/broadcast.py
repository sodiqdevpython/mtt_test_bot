"""Yangilik yuborish: admin panelda yozilgan xabarni bot orqali foydalanuvchilarga tarqatadi.

Xabar: matn va/yoki 1–10 ta rasm/video, ostida ixtiyoriy tugma (botdagi menyulardan biri).
  - rasm/video yo'q            -> bitta matnli xabar (tugma shu xabar ostida);
  - 1 ta rasm/video            -> o'sha media, matn uning tagida (izoh), tugma ostida;
  - 2–10 ta rasm/video (albom) -> albom; matn qisqa va tugma yo'q bo'lsa — albom izohida, aks holda albomdan keyin
                                  alohida matnli xabar (Telegram albomga tugma qo'yishga ruxsat bermaydi).
Fayl Telegramga faqat bir marta yuklanadi: birinchi yuborishda Telegram bergan file_id saqlanadi va qolgan
qabul qiluvchilarga shu identifikator bilan yuboriladi.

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
from .models import Broadcast, BroadcastMedia, TelegramUser

log = logging.getLogger(__name__)

PER_SECOND = 20                      # Telegram cheklovi (~30 xabar/soniya) dan pastroq
STALE_AFTER = timedelta(minutes=2)   # "Yuborilmoqda" holati shuncha vaqt yangilanmasa — to'xtab qolgan deb hisoblanadi
CAPTION_MAX = 1024                   # Telegram: rasm/video izohi uzunligi chegarasi
MAX_MEDIA = 10                       # Telegram: bitta albomda ko'pi bilan 10 ta
MAX_PHOTO_BYTES = 10 * 1024 * 1024   # Telegram: rasm 10 MB gacha
MAX_VIDEO_BYTES = 20 * 1024 * 1024   # server xotirasi kam bo'lgani uchun (Telegram chegarasi 50 MB)
PHOTO_EXT = {"jpg", "jpeg", "png", "webp"}
VIDEO_EXT = {"mp4", "mov", "m4v"}

# Xabar ostidagi tugmalar: bosilganda bot o'sha menyuni ochadi (quiz/bot.py: handle_callback, "menu:<nom>")
MENU_BUTTONS = {
    Broadcast.BTN_TOPUP: "💳 Hisobni to‘ldirish",
    Broadcast.BTN_BALANCE: "💰 Balansim",
    Broadcast.BTN_PROMO: "🎁 Promokod",
}


def media_kind(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in PHOTO_EXT:
        return BroadcastMedia.PHOTO
    if ext in VIDEO_EXT:
        return BroadcastMedia.VIDEO
    return None


def recipients(b):
    users = TelegramUser.objects.filter(is_blocked=False)
    return users.filter(is_admin=True) if b.audience == Broadcast.ADMINS else users


def button(b):
    """Xabar ostidagi tugma (yoki None)."""
    if b.button == Broadcast.BTN_TEST:
        url = settings.WEBAPP_URL
        if not url.startswith("https://"):
            return None
        return {"inline_keyboard": [[{"text": "📝 Testni ochish", "web_app": {"url": url}}]]}
    if b.button in MENU_BUTTONS:
        return {"inline_keyboard": [[{"text": MENU_BUTTONS[b.button], "callback_data": f"menu:{b.button}"}]]}
    if b.button == Broadcast.BTN_MENU:  # botning pastki menyusi: xabar bilan birga hammada yangilanadi
        from . import bot
        return bot.MENU
    return None


def _file_id(message, kind):
    """Telegram javobidan fayl identifikatori (keyingi yuborishlarda qayta yuklamaslik uchun)."""
    if kind == BroadcastMedia.PHOTO:
        sizes = message.get("photo") or []
        return sizes[-1]["file_id"] if sizes else ""
    return (message.get("video") or {}).get("file_id", "")  # ovozsiz qisqa video "animation" bo'lib qolsa — saqlanmaydi


def deliver(b, chat_id, media, markup):
    """Bitta foydalanuvchiga yangilikni yuboradi (xato bo'lsa tg.TgError). media — BroadcastMedia ro'yxati."""
    text = b.text.strip()
    if not media:
        tg.api("sendMessage", chat_id=chat_id, text=text, reply_markup=markup)
        return
    album = len(media) > 1
    # matn media izohiga sig'masa yoki albomga tugma kerak bo'lsa — matn alohida xabar bo'lib ketadi
    separate = bool(text) and (len(text) > CAPTION_MAX or (album and markup is not None))
    caption = text if text and not separate else None
    opened = []
    try:
        if not album:
            m = media[0]
            field = "photo" if m.kind == BroadcastMedia.PHOTO else "video"
            params = {"chat_id": chat_id, "caption": caption, "reply_markup": None if separate else markup}
            if field == "video":
                params["supports_streaming"] = True
            if m.file_id:
                result = tg.api("send" + field.capitalize(), **params, **{field: m.file_id})
            else:
                f = m.file.open("rb")
                opened.append(f)
                result = tg.api("send" + field.capitalize(), http_timeout=180,
                                files={field: (str(m), f)}, **params)
            results = [result]
        else:
            items, files = [], {}
            for i, m in enumerate(media):
                ref = m.file_id
                if not ref:
                    f = m.file.open("rb")
                    opened.append(f)
                    files[f"file{i}"] = (str(m), f)
                    ref = f"attach://file{i}"
                item = {"type": m.kind, "media": ref}
                if m.kind == BroadcastMedia.VIDEO:
                    item["supports_streaming"] = True
                if i == 0 and caption:
                    item["caption"] = caption
                items.append(item)
            results = tg.api("sendMediaGroup", http_timeout=300 if files else 60, files=files or None,
                             chat_id=chat_id, media=items)
    finally:
        for f in opened:
            f.close()
    for m, message in zip(media, results or []):  # Telegram bergan identifikatorlar saqlanadi
        if not m.file_id:
            fid = _file_id(message, m.kind)
            if fid:
                m.file_id = fid
                BroadcastMedia.objects.filter(pk=m.pk).update(file_id=fid)
    if separate:
        tg.api("sendMessage", chat_id=chat_id, text=text, reply_markup=markup)


def send_one(b, chat_id, media, markup):
    """Bitta foydalanuvchiga yuboradi. Telegram "sekinroq" desa — kutib, qayta urinadi. Qaytaradi: yetib bordimi."""
    for _ in range(3):
        try:
            deliver(b, chat_id, media, markup)
            return True
        except tg.TgError as e:
            wait = re.search(r"retry after (\d+)", str(e))
            if not wait:
                log.info("Yangilik #%s -> %s: %s", b.pk, chat_id, e)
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
    media = list(b.media.all()[:MAX_MEDIA])
    for user_id, chat_id in todo:
        ok = send_one(b, chat_id, media, markup)
        if ok and b.button == Broadcast.BTN_MENU:  # yangi menyu yetib bordi — bot uni qayta yubormaydi
            from . import bot
            TelegramUser.objects.filter(pk=user_id).update(menu_version=bot.MENU_VERSION)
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
