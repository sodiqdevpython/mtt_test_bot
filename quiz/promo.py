"""Promokod (referal).

- Foydalanuvchi botda o'z telefon raqamini yuborsa, raqamining 998 dan keyingi qismi uning promokodi bo'ladi.
- Boshqa foydalanuvchi shu kodni kiritsa (botda yoki ilovada), kod uning profilida saqlanadi va shundan keyingi
  HAR BIR tasdiqlangan to'lovida to'lovchiga ham, kod egasiga ham to'lov summasining promo_percent foizi
  qo'shimcha tushadi (quiz/billing.py: approve_payment). O'z kodini kiritib bo'lmaydi.
"""
import re

from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import Count, Sum

from .models import BillingSettings, Payment, TelegramUser

MAX_TRIES, TRIES_WINDOW = 8, 600  # 10 daqiqada ko'pi bilan 8 ta noto'g'ri urinish (raqamlarni terib ko'rishga qarshi)


class PromoError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato."""


def percent():
    return BillingSettings.get().promo_percent


def digits_of(text):
    return re.sub(r"\D", "", text or "")


def clean_code(text):
    """Foydalanuvchi yozgan kod: bo'shliq, "+" va boshidagi 998 olib tashlanadi."""
    digits = digits_of(text)
    return digits[3:] if len(digits) == 12 and digits.startswith("998") else digits


def looks_like_code(text):
    """Chatga yozilgan matn promokodga o'xshaydimi (faqat raqamlar, 7–13 xona)."""
    text = (text or "").strip()
    return bool(re.fullmatch(r"[+\d][\d\s()\-]{5,18}", text)) and 7 <= len(digits_of(text)) <= 13


def set_phone(user, raw_phone):
    """Foydalanuvchining o'z raqamini saqlaydi va promokodini qaytaradi."""
    phone = digits_of(raw_phone)
    if len(phone) < 7:
        raise PromoError("Telefon raqami noto‘g‘ri.")
    code = clean_code(phone)
    user.phone, user.promo_code = phone, code
    try:
        user.save(update_fields=["phone", "promo_code"])
    except IntegrityError:
        raise PromoError("Bu raqam boshqa profilga biriktirilgan. Adminga murojaat qiling.")
    return code


def active_referrer(user):
    """Foydalanuvchining to'lovlariga bonus beradigan promokod egasi (yoki None)."""
    owner = user.used_promo
    if owner is None or owner.pk == user.pk or owner.is_blocked or not percent():
        return None
    return owner


def apply_code(user, text):
    """Kiritilgan promokodni tekshirib, foydalanuvchi profiliga saqlaydi. Qaytaradi: kod egasi."""
    if not percent():
        raise PromoError("Promokodlar hozircha ishlamayapti.")
    key = f"promo-tries-{user.pk}"
    if cache.get(key, 0) >= MAX_TRIES:
        raise PromoError("Juda ko‘p urinish. Birozdan keyin qayta urinib ko‘ring.")
    code = clean_code(text)
    owner = TelegramUser.objects.filter(promo_code=code, is_blocked=False).first() if code else None
    if owner is None:
        cache.set(key, cache.get(key, 0) + 1, TRIES_WINDOW)
        raise PromoError("Bunday promokod topilmadi. Raqamni tekshirib, qayta kiriting.")
    if owner.pk == user.pk:
        raise PromoError("O‘z promokodingizni o‘zingiz ishlata olmaysiz.")
    user.used_promo = owner
    user.save(update_fields=["used_promo"])
    # hali tekshirilmagan cheklarga ham qo'llanadi
    user.payments.filter(status=Payment.PENDING, referrer__isnull=True).update(referrer=owner)
    return owner


def clear_code(user):
    user.used_promo = None
    user.save(update_fields=["used_promo"])
    user.payments.filter(status=Payment.PENDING).update(referrer=None)


def earned(user):
    """Foydalanuvchining promokodi orqali kelgan bonuslar: (to'lovlar soni, jami summa)."""
    row = (Payment.objects.filter(referrer=user, status=Payment.APPROVED, promo_bonus__gt=0)
           .aggregate(n=Count("id"), total=Sum("promo_bonus")))
    return row["n"] or 0, row["total"] or 0


def payload(user):
    """Ilova (Hisob sahifasi) uchun; None — promokodlar o'chirilgan."""
    pct = percent()
    if not pct:
        return None
    owner = active_referrer(user)
    count, total = earned(user)
    return {"percent": pct, "my_code": user.promo_code, "used": owner.promo_code if owner else None,
            "friends_payments": count, "earned": total}
