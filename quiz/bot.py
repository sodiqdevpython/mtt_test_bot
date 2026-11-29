"""Telegram bot mantiqi: xabar va tugma bosilishlarini qayta ishlash.

Foydalanuvchi uchun: /start (Web App tugmasi), chek rasmini yuborish.
Admin uchun (Django admin'da "Admin" belgisi qo'yilgan profil): chek kelganda "Tasdiqlash" / "Rad etish",
tasdiqlashda — hisobga qo'shiladigan summani raqam bilan yozish.
"""
import re

from django.utils import timezone

from . import billing, tg
from .auth import upsert_user
from .models import BillingSettings, Payment, TelegramUser

BUTTON_TEXT = "📝 Testni ochish"


def welcome_text(user):
    cfg = BillingSettings.get()
    name = f", {user.first_name}" if user.first_name else ""
    lines = [f"Assalomu alaykum{name}!", "",
             "Imtihonga tayyorlanish uchun testlar shu yerda. Boshlash uchun pastdagi tugmani bosing.", "",
             f"1 ta savol — {billing.money(cfg.price)}."]
    if user.free_left:
        lines.append(f"Sizda {user.free_left} ta bepul savol bor.")
    lines.append("Hisobni to‘ldirish: ilovadagi «Hisob» bo‘limi yoki chek rasmini shu chatga yuboring.")
    return "\n".join(lines)


def send_welcome(user, chat_id, webapp_url):
    markup = {"inline_keyboard": [[{"text": BUTTON_TEXT, "web_app": {"url": webapp_url}}]]} if webapp_url else None
    tg.safe("sendMessage", chat_id=chat_id, text=welcome_text(user), reply_markup=markup)


# ------------------------------------------------------------------ admin: tugmalar


def handle_callback(cq):
    data = cq.get("data") or ""
    m = re.fullmatch(r"pay:(ok|no):(\d+)", data)
    admin = TelegramUser.objects.filter(tg_id=cq["from"]["id"], is_admin=True, is_blocked=False).first()
    if not m or admin is None:
        tg.safe("answerCallbackQuery", callback_query_id=cq["id"], text="Sizda bu amal uchun ruxsat yo‘q.",
                show_alert=True)
        return
    action, pid = m.group(1), int(m.group(2))
    payment = Payment.objects.select_related("user").filter(pk=pid).first()
    if payment is None or payment.status != Payment.PENDING:
        tg.safe("answerCallbackQuery", callback_query_id=cq["id"],
                text="Bu to‘lov allaqachon ko‘rib chiqilgan.", show_alert=True)
        return

    if action == "no":
        billing.reject_payment(pid, admin=admin)
        tg.safe("answerCallbackQuery", callback_query_id=cq["id"], text="Rad etildi.")
        return

    # Tasdiqlash: endi shu admindan summa kutiladi
    Payment.objects.filter(asking_admin=admin, status=Payment.PENDING).update(asking_admin=None)
    payment.asking_admin = admin
    payment.asked_at = timezone.now()
    payment.save(update_fields=["asking_admin", "asked_at"])
    tg.safe("answerCallbackQuery", callback_query_id=cq["id"])
    u = payment.user
    tg.safe("sendMessage", chat_id=admin.tg_id,
            text=(f"To‘lov #{payment.id} — {u.display_name or u.tg_id}.\n"
                  "Kartaga qancha pul tushdi? Summani faqat raqam bilan yozing, masalan: 50000\n"
                  "Bekor qilish: /bekor"),
            reply_markup={"force_reply": True, "input_field_placeholder": "Masalan: 50000"})


def handle_admin_amount(admin, text):
    """Admin summa yozishi kutilayotgan bo'lsa True qaytaradi (xabar shu yerda qayta ishlangan)."""
    payment = (Payment.objects.filter(asking_admin=admin, status=Payment.PENDING)
               .select_related("user").order_by("-asked_at").first())
    if payment is None:
        return False
    if text.strip().lower() in ("/bekor", "bekor"):
        payment.asking_admin = None
        payment.save(update_fields=["asking_admin"])
        tg.safe("sendMessage", chat_id=admin.tg_id,
                text=f"To‘lov #{payment.id} bo‘yicha tasdiqlash bekor qilindi. Chek hali kutilmoqda.")
        return True
    if text.startswith("/"):
        return False  # boshqa buyruqlar (/start) odatdagidek ishlaydi
    digits = re.sub(r"[\s.,_'’]", "", text)
    digits = re.sub(r"(so.?m|sum|сум|сўм)$", "", digits, flags=re.I)
    if not digits.isdigit():
        tg.safe("sendMessage", chat_id=admin.tg_id,
                text="Summani faqat raqam bilan yozing, masalan: 50000\nBekor qilish: /bekor")
        return True
    amount = int(digits)
    if not billing.MIN_AMOUNT <= amount <= billing.MAX_AMOUNT:
        tg.safe("sendMessage", chat_id=admin.tg_id,
                text=f"Summa {billing.money(billing.MIN_AMOUNT)} dan {billing.money(billing.MAX_AMOUNT)} gacha bo‘lishi kerak.")
        return True
    done = billing.approve_payment(payment.id, amount, admin=admin)
    if done is None:
        tg.safe("sendMessage", chat_id=admin.tg_id, text="Bu to‘lov allaqachon ko‘rib chiqilgan.")
    else:
        tg.safe("sendMessage", chat_id=admin.tg_id,
                text=(f"✅ To‘lov #{done.id}: {done.user.display_name or done.user.tg_id} hisobiga "
                      f"{billing.money(amount)} qo‘shildi. Balansi: {billing.money(done.user.balance)}."))
    return True


# ------------------------------------------------------------------ foydalanuvchi: chek rasmi


def handle_receipt(user, msg):
    file_id = None
    if msg.get("photo"):
        file_id = msg["photo"][-1]["file_id"]  # eng katta o'lchamdagi nusxa
    elif (msg.get("document") or {}).get("mime_type", "").startswith("image/"):
        file_id = msg["document"]["file_id"]
    if not file_id:
        return False
    chat_id = msg["chat"]["id"]
    try:
        data, _name = tg.download_file(file_id)
        payment = billing.create_payment(user, data, note=(msg.get("caption") or ""))
    except billing.ReceiptError as e:
        tg.safe("sendMessage", chat_id=chat_id, text=str(e))
        return True
    except tg.TgError:
        tg.safe("sendMessage", chat_id=chat_id, text="Rasmni qabul qilib bo‘lmadi. Qaytadan yuborib ko‘ring.")
        return True
    tg.safe("sendMessage", chat_id=chat_id,
            text=(f"Chekingiz qabul qilindi (#{payment.id}) va tekshirishga yuborildi.\n"
                  "Tasdiqlangach, hisobingiz to‘ldiriladi va sizga xabar keladi."))
    return True


# ------------------------------------------------------------------ kirish nuqtasi


def handle_update(update, webapp_url=""):
    if "callback_query" in update:
        handle_callback(update["callback_query"])
        return
    msg = update.get("message") or {}
    sender = msg.get("from") or {}
    if not msg.get("chat") or sender.get("is_bot") or msg["chat"].get("type") != "private":
        return
    user = upsert_user(sender)
    if user.is_blocked:
        return
    text = msg.get("text") or ""
    if user.is_admin and text and handle_admin_amount(user, text):
        return
    if handle_receipt(user, msg):
        return
    send_welcome(user, msg["chat"]["id"], webapp_url)
