"""Hisobni to'ldirishga qiziqqanlar jurnali.

Foydalanuvchi botda "Hisobni to'ldirish"ni bosganda, ilovada "Hisob" bo'limini ochganda yoki mablag'i tugab
to'lov oynasi chiqqanda yozib boriladi. Admin panelda ("Hisobni to'ldirishga kirganlar") shundan keyin chek
yubormaganlarni ko'rish mumkin — masalan, pul o'tkazib, chekni yuborishni unutganlarni topish uchun.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import TopupVisit

log = logging.getLogger(__name__)

MERGE_WINDOW = timedelta(minutes=10)  # shu vaqt ichidagi takroriy kirishlar bitta yozuvga qo'shiladi


def topup(user, source):
    """Kirishni yozadi. Asosiy ishga hech qachon xalaqit bermaydi (xato bo'lsa — faqat logga)."""
    try:
        now = timezone.now()
        with transaction.atomic():  # xato bo'lsa faqat shu yozuv bekor bo'ladi, tashqi tranzaksiya buzilmaydi
            merged = (TopupVisit.objects.filter(user=user, source=source, last_at__gte=now - MERGE_WINDOW)
                      .update(count=F("count") + 1, last_at=now))
            if not merged:
                TopupVisit.objects.create(user=user, source=source, last_at=now)
    except Exception:
        log.exception("Hisobni to'ldirishga kirishni yozib bo'lmadi")
