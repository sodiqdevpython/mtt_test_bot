"""Hisob-kitob: har bir savol uchun to'lov, hisobni to'ldirish (chek), adminlar tasdig'i.

Qoidalar:
  - har bir savol uchun (birinchi javob berilganda) BillingSettings.price so'm yechiladi;
  - yangi foydalanuvchining dastlabki BillingSettings.free_questions ta savoli bepul;
  - mablag' yetmasa savolga javob berib bo'lmaydi — foydalanuvchi hisobini to'ldiradi:
    kartaga pul o'tkazadi, chek rasmini yuboradi, admin tasdiqlab summani kiritadi.
"""
import io
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from . import promo, tg
from .models import BillingSettings, Card, Payment, TelegramUser

MAX_RECEIPT_BYTES = 8 * 1024 * 1024
MAX_PENDING = 3            # bitta foydalanuvchining bir vaqtda tekshirilayotgan cheklari
MIN_AMOUNT, MAX_AMOUNT = 500, 1_000_000_000


def money(n):
    return f"{n:,}".replace(",", " ") + " so‘m"


def bonus_rule(cfg=None):
    """Bonus qoidasi (ilovada ko'rsatish uchun) yoki None — bonus o'chirilgan."""
    cfg = cfg or BillingSettings.get()
    if not cfg.bonus_percent:
        return None
    return {"percent": cfg.bonus_percent, "threshold": cfg.bonus_threshold, "min_questions": cfg.bonus_min_questions}


def account_payload(user):
    cfg = BillingSettings.get()
    return {"balance": user.balance, "free_left": user.free_left, "price": cfg.price,
            "unlimited": user.unlimited,
            "can_answer": user.unlimited or user.free_left > 0 or user.balance >= cfg.price,
            "bonus": bonus_rule(cfg)}


def session_spent(session):
    return session.items.aggregate(total=Sum("cost"))["total"] or 0


def grant_bonus(session):
    """Tugallangan test uchun bonusni hisoblaydi va foydalanuvchi hisobiga qo'shadi (bir marta).

    Shart: test oxirigacha ishlangan, natija chegaradan (80%) past emas — shu testga sarflangan pulning
    belgilangan ulushi (20%) qaytariladi. Tranzaksiya ichida, sessiya qulflangan holda chaqiriladi.
    Qaytaradi: qo'shilgan summa (0 — bonus yo'q).
    """
    if session.bonus is not None or not session.is_complete:
        return session.bonus or 0
    cfg = BillingSettings.get()
    amount = 0
    if (cfg.bonus_percent and session.total >= cfg.bonus_min_questions
            and session.percent >= cfg.bonus_threshold):
        amount = session_spent(session) * cfg.bonus_percent // 100
    session.bonus = amount
    session.save(update_fields=["bonus"])
    if amount:
        TelegramUser.objects.filter(pk=session.user_id).update(balance=F("balance") + amount)
    return amount


def charge_question(user_id):
    """Bitta savol uchun haq oladi. Qaytaradi: yechilgan summa (0 — bepul) yoki None (mablag' yetmaydi)."""
    price = BillingSettings.get().price
    user = TelegramUser.objects.select_for_update().get(pk=user_id)
    if user.unlimited:
        return 0
    if user.free_left > 0:
        user.free_left -= 1
        user.save(update_fields=["free_left"])
        return 0
    if user.balance >= price:
        user.balance -= price
        user.save(update_fields=["balance"])
        return price
    return None


# ------------------------------------------------------------------ chek qabul qilish


class ReceiptError(Exception):
    pass


def normalize_image(data):
    """Yuklangan faylning haqiqatan rasm ekanini tekshiradi va JPEG ko'rinishiga keltiradi."""
    from PIL import Image, UnidentifiedImageError
    if not data or len(data) > MAX_RECEIPT_BYTES:
        raise ReceiptError("Rasm hajmi 8 MB dan oshmasligi kerak.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise ReceiptError("Fayl rasm emas. Chekning rasmini (skrinshot yoki foto) yuboring.")
    img = img.convert("RGB")
    img.thumbnail((2000, 2000))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def create_payment(user, data, note=""):
    """Chek rasmidan to'lov so'rovini yaratadi va adminlarga yuboradi."""
    if user.payments.filter(status=Payment.PENDING).count() >= MAX_PENDING:
        raise ReceiptError("Oldingi cheklaringiz hali tekshirilmoqda. Biroz kuting.")
    image = normalize_image(data)
    payment = Payment(user=user, note=note[:255], referrer=promo.active_referrer(user))
    payment.receipt.save(f"{uuid.uuid4().hex}.jpg", ContentFile(image), save=True)
    notify_admins(payment, image)
    return payment


def admin_caption(payment, footer=""):
    u = payment.user
    lines = [f"💳 To‘lov #{payment.id}",
             f"Kimdan: {u.display_name or u.tg_id}" + (f" (@{u.username})" if u.username else ""),
             f"Telegram ID: {u.tg_id}",
             f"Hisobida: {money(u.balance)}"]
    if payment.note:
        lines.append(f"Izoh: {payment.note}")
    ref = payment.referrer
    pct = BillingSettings.get().promo_percent
    if ref is not None and pct and payment.status == Payment.PENDING:
        lines.append(f"🎟 Promokod: {ref.promo_code} ({ref.display_name or ref.tg_id}) — "
                     f"tasdiqlansa ikkalasiga +{pct}% qo‘shiladi")
    if footer:
        lines += ["", footer]
    return "\n".join(lines)


def decision_keyboard(payment):
    return {"inline_keyboard": [[
        {"text": "✅ Tasdiqlash", "callback_data": f"pay:ok:{payment.id}"},
        {"text": "❌ Rad etish", "callback_data": f"pay:no:{payment.id}"},
    ]]}


def notify_admins(payment, image=None):
    """Chek rasmini barcha adminlarga tasdiqlash tugmalari bilan yuboradi."""
    if image is None:
        with payment.receipt.open("rb") as f:
            image = f.read()
    sent = []
    for admin in TelegramUser.objects.filter(is_admin=True, is_blocked=False):
        msg = tg.safe("sendPhoto", chat_id=admin.tg_id, caption=admin_caption(payment),
                      reply_markup=decision_keyboard(payment),
                      files={"photo": ("chek.jpg", image, "image/jpeg")})
        if msg:
            sent.append({"chat_id": admin.tg_id, "message_id": msg["message_id"]})
    payment.admin_messages = sent
    payment.save(update_fields=["admin_messages"])
    return len(sent)


def close_admin_messages(payment, footer):
    """Qaror qabul qilingach barcha adminlardagi xabarni yangilaydi va tugmalarni olib tashlaydi."""
    for m in payment.admin_messages or []:
        tg.safe("editMessageCaption", chat_id=m["chat_id"], message_id=m["message_id"],
                caption=admin_caption(payment, footer), reply_markup={"inline_keyboard": []})


# ------------------------------------------------------------------ qaror


def approve_payment(payment_id, amount, admin=None):
    """To'lovni tasdiqlaydi va summani foydalanuvchi hisobiga qo'shadi. Qaytaradi: Payment yoki None
    (to'lov allaqachon ko'rib chiqilgan bo'lsa)."""
    if not MIN_AMOUNT <= amount <= MAX_AMOUNT:
        raise ValueError("summa noto'g'ri")
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related("user", "referrer").get(pk=payment_id)
        if payment.status != Payment.PENDING:
            return None
        # Promokod: to'lovchiga ham, promokod egasiga ham to'lov summasining promo_percent foizi qo'shimcha tushadi
        cfg = BillingSettings.get()
        referrer = payment.referrer
        bonus = 0
        if (referrer is not None and cfg.promo_percent and referrer.pk != payment.user_id
                and not referrer.is_blocked):
            bonus = amount * cfg.promo_percent // 100
        payment.status = Payment.APPROVED
        payment.amount = amount
        payment.promo_bonus = bonus
        payment.reviewed_by = admin
        payment.reviewed_at = timezone.now()
        payment.asking_admin = None
        payment.save()
        TelegramUser.objects.filter(pk=payment.user_id).update(balance=F("balance") + amount + bonus)
        if bonus:
            TelegramUser.objects.filter(pk=referrer.pk).update(balance=F("balance") + bonus)
    payment.user.refresh_from_db()
    who = f" — {admin.display_name or admin.tg_id}" if admin else ""
    extra = f" · promokod bonusi: {money(bonus)} + {money(bonus)}" if bonus else ""
    close_admin_messages(payment, f"✅ Tasdiqlandi: {money(amount)}{who}{extra}")
    price = cfg.price
    url = settings.WEBAPP_URL
    credited = [f"Hisobingizga {money(amount)} qo‘shildi."]
    if bonus:
        credited = [f"To‘lov: {money(amount)}",
                    f"🎟 Promokod bonusi ({cfg.promo_percent}%): +{money(bonus)}",
                    f"Jami hisobingizga {money(amount + bonus)} qo‘shildi."]
    tg.safe("sendMessage", chat_id=payment.user.tg_id,
            text=("✅ To‘lovingiz tasdiqlandi.\n" + "\n".join(credited) + "\n"
                  f"Balans: {money(payment.user.balance)} (taxminan {payment.user.balance // max(price, 1)} ta savol).\n\n"
                  "💪 Endi navbat sizda — o‘zingizni sinab ko‘ring, necha ball to‘playsiz?"),
            reply_markup=({"inline_keyboard": [[{"text": "📝 Testni ochish", "web_app": {"url": url}}]]}
                          if url.startswith("https://") else None))
    if bonus:  # promokod egasiga xabar
        referrer.refresh_from_db()
        tg.safe("sendMessage", chat_id=referrer.tg_id,
                text=("🎁 Promokodingiz ishladi!\n"
                      f"Sizning promokodingiz bilan {money(amount)} to‘lov qilindi — hisobingizga "
                      f"{money(bonus)} ({cfg.promo_percent}%) qo‘shildi.\n"
                      f"Balans: {money(referrer.balance)}."))
    return payment


def reject_payment(payment_id, admin=None, reason=""):
    """To'lovni rad etadi; foydalanuvchi chekni qaytadan yuborishi mumkin."""
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related("user").get(pk=payment_id)
        if payment.status != Payment.PENDING:
            return None
        payment.status = Payment.REJECTED
        payment.reject_reason = reason[:255]
        payment.reviewed_by = admin
        payment.reviewed_at = timezone.now()
        payment.asking_admin = None
        payment.save()
    who = f" — {admin.display_name or admin.tg_id}" if admin else ""
    close_admin_messages(payment, f"❌ Rad etildi{who}")
    tg.safe("sendMessage", chat_id=payment.user.tg_id,
            text=("❌ Chekingiz qabul qilinmadi." + (f"\nSabab: {reason}" if reason else "")
                  + "\nTo‘lovni tekshirib, chek rasmini qaytadan yuboring."))
    return payment


def cards_payload():
    return [{"id": c.id, "bank": c.bank, "number": c.number, "holder": c.holder}
            for c in Card.objects.filter(is_active=True)]


# ------------------------------------------------------------------ promokod


def refresh_admin_messages(payment):
    """Tekshirilayotgan chekning adminlardagi xabarini yangilaydi (masalan, promokod keyin kiritilganda)."""
    for m in payment.admin_messages or []:
        tg.safe("editMessageCaption", chat_id=m["chat_id"], message_id=m["message_id"],
                caption=admin_caption(payment), reply_markup=decision_keyboard(payment))


def apply_promo(user, text):
    """Promokodni foydalanuvchiga biriktiradi (promo.PromoError — noto'g'ri kod). Qaytaradi: kod egasi."""
    owner = promo.apply_code(user, text)
    for payment in user.payments.filter(status=Payment.PENDING).select_related("user", "referrer"):
        refresh_admin_messages(payment)
    return owner


def clear_promo(user):
    promo.clear_code(user)
    for payment in user.payments.filter(status=Payment.PENDING).select_related("user", "referrer"):
        refresh_admin_messages(payment)
