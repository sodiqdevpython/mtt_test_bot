"""Hozir onlayn: ilovani (Web App) ochib turgan foydalanuvchilar.

Ilova ochiq va ko'rinib turganda har 45 soniyada /api/ping/ ga murojaat qiladi; har bir murojaatda
foydalanuvchining `web_seen` vaqti yangilanadi (quiz/auth.py). Oxirgi ONLINE_WINDOW ichida ko'ringanlar — onlayn.
"""
from datetime import timedelta

from django.utils import timezone

from .models import TelegramUser

ONLINE_WINDOW = timedelta(minutes=2)


def online_users():
    return TelegramUser.objects.filter(web_seen__gte=timezone.now() - ONLINE_WINDOW, is_blocked=False)


def online_count():
    return online_users().count()
