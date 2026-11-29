"""Telegram bot mantiqi: xabar va tugma bosilishlarini qayta ishlash.

Foydalanuvchi uchun: /start (Web App tugmasi), pastki menyu ("Hisobni to'ldirish", "Balansim"), chek rasmini yuborish.
Admin uchun (Django admin'da "Admin" belgisi qo'yilgan profil): chek kelganda "Tasdiqlash" / "Rad etish",
tasdiqlashda — hisobga qo'shiladigan summani raqam bilan yozish.
"""
import re
from datetime import timedelta
from html import escape

from django.conf import settings
from django.utils import timezone

from . import billing, tg
from .auth import upsert_user
from .models import BillingSettings, Payment, TelegramUser

BUTTON_TEXT = "📝 Testni ochish"
ASKING_LOCK = timedelta(minutes=3)  # admin "Tasdiqlash"ni bosgach, summa yozishi uchun ajratilgan vaqt
BTN_TEST = "📝 Test ishlash"
BTN_TOPUP = "💳 Hisobni to‘ldirish"
BTN_BALANCE = "💰 Balansim"
# Chatning pastida doim turadigan menyu (yozish maydoni o'rnida): tepada butun qatorni egallagan asosiy tugma.
# Eslatma: klaviatura tugmasi Web App'ni to'g'ridan-to'g'ri ocha olmaydi — Telegram bunday ochilishda foydalanuvchi
# ma'lumotini (initData) bermaydi, ilova uni taniy olmaydi. Shu sababli tugma bosilganda bot "Testni ochish"
# tugmali xabar yuboradi (send_test).
MENU = {"keyboard": [[{"text": BTN_TEST}], [{"text": BTN_TOPUP}, {"text": BTN_BALANCE}]],
        "resize_keyboard": True, "is_persistent": True}
COMMANDS = [{"command": "start", "description": "Boshlash"},
            {"command": "test", "description": "Test ishlash"},
            {"command": "tolov", "description": "Hisobni to‘ldirish"},
            {"command": "balans", "description": "Balansim"}]


def bot_description():
    """Bot profilidagi matn — foydalanuvchi botni birinchi ochganda (hali /start bosmasdan) ko'radi."""
    free = BillingSettings.get().free_questions
    return ("🎯 Imtihonga tayyormisiz? O‘zingizni sinab ko‘ring!\n\n"
            "Imtihonlarda tushgan savollar va mavzular bo‘yicha testlar. "
            "Necha ball olishingizni hoziroq bilib oling"
            + (f" — dastlabki {free} ta savol bepul.\n\n" if free else ".\n\n")
            + "Boshlash uchun «Start» tugmasini bosing 👇")


SHORT_DESCRIPTION = "Imtihonga tayyorgarlik testlari. O‘zingizni sinab ko‘ring — necha ball olasiz?"


def open_button(webapp_url):
    """Xabar ostidagi "Testni ochish" tugmasi (pastki menyu o'z joyida qoladi)."""
    return {"inline_keyboard": [[{"text": BUTTON_TEXT, "web_app": {"url": webapp_url}}]]} if webapp_url else None


def welcome_text(user):
    cfg = BillingSettings.get()
    name = f", {user.first_name}" if user.first_name else ""
    lines = [f"Assalomu alaykum{name}! 👋", "",
             "🎯 Imtihonga tayyormisiz? O‘zingizni sinab ko‘ring!",
             "Imtihonlarda tushgan savollar va mavzular bo‘yicha testlar — "
             "necha ball olishingizni hoziroq bilib oling.", ""]
    if user.unlimited:
        lines.append("Sizga testlar bepul.")
    else:
        if user.free_left:
            lines.append(f"🎁 Sizda {user.free_left} ta bepul savol bor — sinab ko‘rish uchun ayni muddao.")
        lines.append(f"1 ta savol — {billing.money(cfg.price)}.")
        if cfg.bonus_percent:
            lines.append(f"💰 Natijangiz {cfg.bonus_threshold}% va undan yuqori bo‘lsa, testga sarflangan pulning "
                         f"{cfg.bonus_percent}% qismi hisobingizga qaytadi.")
        lines.append(f"Hisobni to‘ldirish uchun pastdagi «{BTN_TOPUP}» tugmasini bosing.")
    return "\n".join(lines)


def send_welcome(user, chat_id, webapp_url):
    tg.safe("sendMessage", chat_id=chat_id, text=welcome_text(user), reply_markup=MENU)
    if webapp_url:
        tg.safe("sendMessage", chat_id=chat_id, reply_markup=open_button(webapp_url),
                text="💪 Imkoniyatingizni sinab ko‘ring — testni boshlash uchun tugmani bosing 👇")


def send_test(user, chat_id, webapp_url):
    """Menyudagi "Test ishlash" tugmasi: testlar ilovasini ochadigan tugmali xabar."""
    if not webapp_url:
        tg.safe("sendMessage", chat_id=chat_id, text="Testlar hozircha ochilmayapti. Birozdan keyin urinib ko‘ring.",
                reply_markup=MENU)
        return
    lines = ["🎯 O‘zingizni sinab ko‘ring — necha ball to‘play olasiz?"]
    if not user.unlimited:
        if user.free_left:
            lines.append(f"🎁 Bepul savollar: {user.free_left} ta")
        elif user.balance < BillingSettings.get().price:
            lines.append(f"Hisobingizda mablag‘ yetarli emas — «{BTN_TOPUP}» orqali to‘ldiring.")
    lines.append("Boshlash uchun tugmani bosing 👇")
    tg.safe("sendMessage", chat_id=chat_id, text="\n".join(lines), reply_markup=open_button(webapp_url))


# ------------------------------------------------------------------ foydalanuvchi: hisob menyusi


def card_number(number):
    digits = re.sub(r"\D", "", number)
    return " ".join(digits[i:i + 4] for i in range(0, len(digits), 4)) if digits else number


def balance_lines(user):
    cfg = BillingSettings.get()
    if user.unlimited:
        return ["Sizga testlar bepul — pul yechilmaydi."]
    lines = [f"💰 Balans: <b>{billing.money(user.balance)}</b>"]
    if user.free_left:
        lines.append(f"🎁 Bepul savollar: {user.free_left} ta")
    lines.append(f"1 ta savol — {billing.money(cfg.price)}"
                 + (f" (balans {user.balance // cfg.price} ta savolga yetadi)" if cfg.price and user.balance >= cfg.price else ""))
    return lines


def send_balance(user, chat_id):
    lines = balance_lines(user)
    waiting = user.payments.filter(status=Payment.PENDING).count()
    if waiting:
        lines += ["", f"⏳ Tekshirilayotgan cheklar: {waiting} ta"]
    last = user.payments.exclude(status=Payment.PENDING).order_by("-reviewed_at").first()
    if last is not None:
        lines.append(f"Oxirgi chek: ✅ +{billing.money(last.amount or 0)}" if last.status == Payment.APPROVED
                     else "Oxirgi chek: ❌ qabul qilinmadi")
    can_answer = billing.account_payload(user)["can_answer"]
    lines += ["", "🎯 Bugun necha ball to‘play olasiz? O‘zingizni sinab ko‘ring!" if can_answer
              else f"Tayyorgarlikni davom ettirish uchun hisobingizni to‘ldiring — «{BTN_TOPUP}»."]
    tg.safe("sendMessage", chat_id=chat_id, text="\n".join(lines), parse_mode="HTML",
            reply_markup=open_button(settings.WEBAPP_URL) if can_answer else MENU)


def send_topup(user, chat_id):
    cards = billing.cards_payload()
    if not cards:
        tg.safe("sendMessage", chat_id=chat_id, reply_markup=MENU,
                text="To‘lov kartasi hali qo‘shilmagan. Birozdan keyin qayta urinib ko‘ring.")
        return
    lines = balance_lines(user) + ["", "<b>Hisobni to‘ldirish</b>",
                                   "1. Quyidagi kartaga istalgan summani o‘tkazing "
                                   "(raqam ustiga bossangiz, nusxalanadi):", ""]
    for c in cards:
        title = " · ".join(escape(x) for x in (c["bank"], c["holder"]) if x)
        lines.append(f"💳 <code>{escape(card_number(c['number']))}</code>" + (f"\n      {title}" if title else ""))
    lines += ["", "2. To‘lov chekining rasmini (skrinshot) <b>shu chatga yuboring</b>.",
              "3. Admin tasdiqlagach, pul hisobingizga tushadi va sizga xabar keladi."]
    note = BillingSettings.get().note.strip()
    if note:
        lines += ["", escape(note)]
    tg.safe("sendMessage", chat_id=chat_id, text="\n".join(lines), parse_mode="HTML", reply_markup=MENU)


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
    payment = Payment.objects.select_related("user", "asking_admin").filter(pk=pid).first()
    if payment is None or payment.status != Payment.PENDING:
        tg.safe("answerCallbackQuery", callback_query_id=cq["id"],
                text="Bu to‘lov allaqachon ko‘rib chiqilgan.", show_alert=True)
        return
    # Boshqa admin hozirgina "Tasdiqlash"ni bosib, summa yozayotgan bo'lsa — ikkalasi to'qnashmasin
    other = payment.asking_admin
    if (other is not None and other.id != admin.id and payment.asked_at
            and timezone.now() - payment.asked_at < ASKING_LOCK):
        tg.safe("answerCallbackQuery", callback_query_id=cq["id"], show_alert=True,
                text=(f"Bu chekni hozir {other.display_name or 'boshqa admin'} tasdiqlayapti (summani yozmoqda). "
                      "U tugatmasa, bir necha daqiqadan keyin qayta bosing."))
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
    text = (msg.get("text") or "").strip()
    chat_id = msg["chat"]["id"]
    command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    if text == BTN_TEST or command == "/test":
        return send_test(user, chat_id, webapp_url)
    if text == BTN_TOPUP or command == "/tolov":
        return send_topup(user, chat_id)
    if text == BTN_BALANCE or command == "/balans":
        return send_balance(user, chat_id)
    if user.is_admin and text and handle_admin_amount(user, text):
        return
    if handle_receipt(user, msg):
        return
    send_welcome(user, msg["chat"]["id"], webapp_url)
