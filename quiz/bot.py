"""Telegram bot mantiqi: xabar va tugma bosilishlarini qayta ishlash.

Foydalanuvchi uchun: /start (Web App tugmasi), pastki menyu ("Hisobni to'ldirish", "Balansim"), chek rasmini yuborish.
Admin uchun (Django admin'da "Admin" belgisi qo'yilgan profil): chek kelganda "Tasdiqlash" / "Rad etish",
tasdiqlashda — hisobga qo'shiladigan summani raqam bilan yozish.
"""
import re
import threading
from datetime import timedelta
from html import escape

from django.conf import settings
from django.utils import timezone

from . import billing, promo, tg, track
from .auth import upsert_user
from .models import BillingSettings, Payment, TelegramUser, TopupVisit

BUTTON_TEXT = "📝 Testni ochish"
ASKING_LOCK = timedelta(minutes=3)  # admin "Tasdiqlash"ni bosgach, summa yozishi uchun ajratilgan vaqt
BTN_TEST = "📝 Test ishlash"
BTN_TOPUP = "💳 Hisobni to‘ldirish"
BTN_BALANCE = "💰 Balansim"
# Chatning pastida doim turadigan menyu (yozish maydoni o'rnida): tepada butun qatorni egallagan asosiy tugma.
# Eslatma: klaviatura tugmasi Web App'ni to'g'ridan-to'g'ri ocha olmaydi — Telegram bunday ochilishda foydalanuvchi
# ma'lumotini (initData) bermaydi, ilova uni taniy olmaydi. Shu sababli tugma bosilganda bot "Testni ochish"
# tugmali xabar yuboradi (send_test).
BTN_REF = "🎁 Promokod (do‘stlarni taklif qilish)"
BTN_CONTACT = "📱 Raqamimni yuborish"
BTN_BACK = "⬅️ Orqaga"
MENU = {"keyboard": [[{"text": BTN_TEST}], [{"text": BTN_TOPUP}, {"text": BTN_BALANCE}], [{"text": BTN_REF}]],
        "resize_keyboard": True, "is_persistent": True}
# Promokod olish uchun: foydalanuvchi o'z raqamini shu tugma orqali yuboradi (Telegram o'zi tasdiqlagan kontakt)
CONTACT_MENU = {"keyboard": [[{"text": BTN_CONTACT, "request_contact": True}], [{"text": BTN_BACK}]],
                "resize_keyboard": True}
# Pastki menyu o'zgarganda shu raqam oshiriladi: foydalanuvchida eski menyu turgan bo'lsa, bot unga birinchi
# murojaatidayoq (qayta /start bosmasa ham) yangi menyuni yuboradi — ensure_menu().
MENU_VERSION = 1
COMMANDS = [{"command": "start", "description": "Boshlash"},
            {"command": "test", "description": "Test ishlash"},
            {"command": "promokod", "description": "Promokod"},
            {"command": "tolov", "description": "Hisobni to‘ldirish"},
            {"command": "balans", "description": "Balansim"}]


_sent = threading.local()  # joriy xabarni qayta ishlash davomida yuborilgan pastki menyular (ensure_menu uchun)


def _send(method, **params):
    """tg.safe() o'rami: qaysi pastki menyu (klaviatura) yuborilganini eslab qoladi."""
    markup = params.get("reply_markup")
    if isinstance(markup, dict) and "keyboard" in markup:
        _sent.keyboard = "menu" if markup is MENU else "other"
    return tg.safe(method, **params)


def ensure_menu(user, chat_id):
    """Foydalanuvchida eski pastki menyu turgan bo'lsa, yangisini yuboradi (bir marta)."""
    if user.menu_version == MENU_VERSION:
        return
    sent = getattr(_sent, "keyboard", None)
    if sent == "other":
        return  # hozir boshqa klaviatura (masalan, raqam yuborish) ko'rsatilgan — keyingi safar yangilanadi
    if sent != "menu":
        _send("sendMessage", chat_id=chat_id, text="⌨️ Menyu yangilandi — yangi tugmalar pastda 👇", reply_markup=MENU)
    TelegramUser.objects.filter(pk=user.pk).update(menu_version=MENU_VERSION)
    user.menu_version = MENU_VERSION


def bot_description():
    """Bot profilidagi matn — foydalanuvchi botni birinchi ochganda (hali /start bosmasdan) ko'radi."""
    free = BillingSettings.get().free_questions
    return ("🎯 Imtihonga tayyormisiz? O‘zingizni sinab ko‘ring!\n\n"
            "📚 Mavzular bo‘yicha testlar — bepul.\n"
            "📝 Imtihonda tushgan (oylik) savollar"
            + (f" — dastlabki {free} tasi bepul.\n\n" if free else ".\n\n")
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
        lines.append("Sizga barcha testlar bepul.")
    else:
        lines.append("📚 Mavzular bo‘yicha testlar — bepul.")
        lines.append(f"📝 Oylik (imtihonda tushgan) testlarda 1 ta savol — {billing.money(cfg.price)}.")
        if user.free_left:
            lines.append(f"🎁 Oylik testlardan {user.free_left} ta savol sizga bepul — sinab ko‘ring.")
        if cfg.bonus_percent:
            lines.append(f"💰 Natijangiz {cfg.bonus_threshold}% va undan yuqori bo‘lsa, testga sarflangan pulning "
                         f"{cfg.bonus_percent}% qismi hisobingizga qaytadi.")
        lines.append(f"Hisobni to‘ldirish uchun pastdagi «{BTN_TOPUP}» tugmasini bosing.")
    return "\n".join(lines)


def send_welcome(user, chat_id, webapp_url):
    _send("sendMessage", chat_id=chat_id, text=welcome_text(user), reply_markup=MENU)
    if webapp_url:
        _send("sendMessage", chat_id=chat_id, reply_markup=open_button(webapp_url),
                text="💪 Imkoniyatingizni sinab ko‘ring — testni boshlash uchun tugmani bosing 👇")


def send_test(user, chat_id, webapp_url):
    """Menyudagi "Test ishlash" tugmasi: testlar ilovasini ochadigan tugmali xabar."""
    if not webapp_url:
        _send("sendMessage", chat_id=chat_id, text="Testlar hozircha ochilmayapti. Birozdan keyin urinib ko‘ring.",
                reply_markup=MENU)
        return
    lines = ["🎯 O‘zingizni sinab ko‘ring — necha ball to‘play olasiz?"]
    if not user.unlimited:
        lines.append("📚 Mavzular bo‘yicha testlar — bepul.")
        if user.free_left:
            lines.append(f"🎁 Oylik testlardan bepul savollar: {user.free_left} ta")
        elif user.balance < BillingSettings.get().price:
            lines.append(f"📝 Oylik testlar uchun hisobni «{BTN_TOPUP}» orqali to‘ldiring.")
    lines.append("Boshlash uchun tugmani bosing 👇")
    _send("sendMessage", chat_id=chat_id, text="\n".join(lines), reply_markup=open_button(webapp_url))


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
        lines.append(f"🎁 Oylik testlardan bepul savollar: {user.free_left} ta")
    lines.append(f"Oylik testlarda 1 ta savol — {billing.money(cfg.price)}"
                 + (f" (balans {user.balance // cfg.price} ta savolga yetadi)" if cfg.price and user.balance >= cfg.price else ""))
    lines.append("📚 Mavzular bo‘yicha testlar — bepul")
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
              else f"Oylik testlarni davom ettirish uchun hisobingizni to‘ldiring — «{BTN_TOPUP}»."]
    # mavzular bo'yicha testlar bepul — "Testni ochish" tugmasi doim turadi
    _send("sendMessage", chat_id=chat_id, text="\n".join(lines), parse_mode="HTML",
          reply_markup=open_button(settings.WEBAPP_URL) or MENU)


def send_topup(user, chat_id):
    track.topup(user, TopupVisit.BOT)
    cards = billing.cards_payload()
    if not cards:
        _send("sendMessage", chat_id=chat_id, reply_markup=MENU,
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
    cfg = BillingSettings.get()
    note = cfg.note.strip()
    if note:
        lines += ["", escape(note)]
    markup = MENU
    if cfg.promo_percent:  # promokod: do'stining kodi bo'lsa — to'lovga qo'shimcha foiz
        owner = promo.active_referrer(user)
        if owner is not None:
            lines += ["", f"🎟 Promokod qo‘llangan: <b>{escape(owner.promo_code)}</b> — "
                          f"to‘lovingizga +{cfg.promo_percent}% qo‘shiladi."]
        else:
            lines += ["", f"🎟 Do‘stingizning promokodi bormi? Kiriting — to‘lovingizga +{cfg.promo_percent}% qo‘shiladi."]
        markup = {"inline_keyboard": [[{"text": "🎟 Promokodni o‘zgartirish" if owner else "🎟 Promokodim bor",
                                        "callback_data": "promo:ask"}]]}
    _send("sendMessage", chat_id=chat_id, text="\n".join(lines), parse_mode="HTML", reply_markup=markup)


# ------------------------------------------------------------------ promokod (referal)


def referral_text(user):
    pct = BillingSettings.get().promo_percent
    count, total = promo.earned(user)
    lines = [f"🎁 Sizning promokodingiz: <code>{escape(user.promo_code)}</code>",
             "(ustiga bossangiz, nusxalanadi)", "",
             "Do‘stlaringizga ulashing! Ular hisobini to‘ldirayotganda shu promokodni kiritsa:",
             f"• ularga to‘lov summasining {pct}% qismi qo‘shimcha tushadi;",
             f"• sizga ham shu to‘lovning {pct}% qismi tushadi.",
             "Promokodni necha marta ishlatishsa ham bo‘ladi — har bir to‘lovda.", "",
             f"Masalan: do‘stingiz {billing.money(10000)} to‘lasa — unga {billing.money(10000 + 10000 * pct // 100)}, "
             f"sizga {billing.money(10000 * pct // 100)} tushadi."]
    if count:
        lines += ["", f"📊 Promokodingiz bilan {count} ta to‘lov qilindi — sizga jami {billing.money(total)} tushdi."]
    return "\n".join(lines)


def send_referral(user, chat_id):
    """Menyudagi "Promokod" tugmasi: raqami bor bo'lsa — promokodi; yo'q bo'lsa — raqamni yuborish so'raladi."""
    if not BillingSettings.get().promo_percent:
        _send("sendMessage", chat_id=chat_id, text="Promokodlar hozircha ishlamayapti.", reply_markup=MENU)
        return
    if user.promo_code:
        _send("sendMessage", chat_id=chat_id, text=referral_text(user), parse_mode="HTML", reply_markup=MENU)
        return
    _send("sendMessage", chat_id=chat_id, reply_markup=CONTACT_MENU,
            text=("Promokod olish uchun telefon raqamingizni yuboring — raqamingiz sizning promokodingiz bo‘ladi.\n\n"
                  f"Pastdagi «{BTN_CONTACT}» tugmasini bosing 👇"))


def handle_contact(user, msg):
    """Foydalanuvchi kontakt yubordi: faqat o'z raqami (Telegram tasdiqlagan) qabul qilinadi."""
    contact = msg["contact"]
    chat_id = msg["chat"]["id"]
    if contact.get("user_id") != msg["from"]["id"]:
        _send("sendMessage", chat_id=chat_id, reply_markup=CONTACT_MENU,
                text=f"Faqat o‘z raqamingizni yuboring: pastdagi «{BTN_CONTACT}» tugmasini bosing 👇")
        return
    try:
        promo.set_phone(user, contact.get("phone_number", ""))
    except promo.PromoError as e:
        _send("sendMessage", chat_id=chat_id, text=str(e), reply_markup=MENU)
        return
    _send("sendMessage", chat_id=chat_id, text="✅ Raqamingiz qabul qilindi.\n\n" + referral_text(user),
            parse_mode="HTML", reply_markup=MENU)


def ask_promo(chat_id):
    _send("sendMessage", chat_id=chat_id,
            text="Do‘stingizning promokodini yozing (uning telefon raqami, masalan: 901234567)",
            reply_markup={"force_reply": True, "input_field_placeholder": "Masalan: 901234567"})


def enter_promo(user, chat_id, text):
    """Foydalanuvchi promokod yozdi."""
    try:
        billing.apply_promo(user, text)
    except promo.PromoError as e:
        _send("sendMessage", chat_id=chat_id, text=f"❌ {e}", reply_markup=MENU)
        return
    pct = BillingSettings.get().promo_percent
    _send("sendMessage", chat_id=chat_id, reply_markup=MENU,
            text=(f"✅ Promokod qabul qilindi!\nEndi har bir to‘lovingizga +{pct}% qo‘shimcha tushadi "
                  f"(admin tasdiqlagandan keyin).\n\nHisobni to‘ldirish uchun «{BTN_TOPUP}» tugmasini bosing."))


# ------------------------------------------------------------------ admin: tugmalar


def handle_callback(cq):
    data = cq.get("data") or ""
    if data == "promo:ask":  # har qanday foydalanuvchi: "Promokodim bor" tugmasi
        _send("answerCallbackQuery", callback_query_id=cq["id"])
        ask_promo(cq["from"]["id"])
        return
    if data.startswith("menu:"):  # yangilik xabari ostidagi tugma: botdagi o'sha menyu ochiladi
        _send("answerCallbackQuery", callback_query_id=cq["id"])
        user = upsert_user(cq["from"])
        if user.is_blocked:
            return
        chat_id = cq["from"]["id"]
        action = {"topup": send_topup, "balance": send_balance, "promo": send_referral}.get(data[5:])
        _sent.keyboard = None
        if action:
            action(user, chat_id)
        ensure_menu(user, chat_id)
        return
    m = re.fullmatch(r"pay:(ok|no):(\d+)", data)
    admin = TelegramUser.objects.filter(tg_id=cq["from"]["id"], is_admin=True, is_blocked=False).first()
    if not m or admin is None:
        _send("answerCallbackQuery", callback_query_id=cq["id"], text="Sizda bu amal uchun ruxsat yo‘q.",
                show_alert=True)
        return
    action, pid = m.group(1), int(m.group(2))
    payment = Payment.objects.select_related("user", "asking_admin").filter(pk=pid).first()
    if payment is None or payment.status != Payment.PENDING:
        _send("answerCallbackQuery", callback_query_id=cq["id"],
                text="Bu to‘lov allaqachon ko‘rib chiqilgan.", show_alert=True)
        return
    # Boshqa admin hozirgina "Tasdiqlash"ni bosib, summa yozayotgan bo'lsa — ikkalasi to'qnashmasin
    other = payment.asking_admin
    if (other is not None and other.id != admin.id and payment.asked_at
            and timezone.now() - payment.asked_at < ASKING_LOCK):
        _send("answerCallbackQuery", callback_query_id=cq["id"], show_alert=True,
                text=(f"Bu chekni hozir {other.display_name or 'boshqa admin'} tasdiqlayapti (summani yozmoqda). "
                      "U tugatmasa, bir necha daqiqadan keyin qayta bosing."))
        return

    if action == "no":
        billing.reject_payment(pid, admin=admin)
        _send("answerCallbackQuery", callback_query_id=cq["id"], text="Rad etildi.")
        return

    # Tasdiqlash: endi shu admindan summa kutiladi
    Payment.objects.filter(asking_admin=admin, status=Payment.PENDING).update(asking_admin=None)
    payment.asking_admin = admin
    payment.asked_at = timezone.now()
    payment.save(update_fields=["asking_admin", "asked_at"])
    _send("answerCallbackQuery", callback_query_id=cq["id"])
    u = payment.user
    _send("sendMessage", chat_id=admin.tg_id,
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
        _send("sendMessage", chat_id=admin.tg_id,
                text=f"To‘lov #{payment.id} bo‘yicha tasdiqlash bekor qilindi. Chek hali kutilmoqda.")
        return True
    if text.startswith("/"):
        return False  # boshqa buyruqlar (/start) odatdagidek ishlaydi
    digits = re.sub(r"[\s.,_'’]", "", text)
    digits = re.sub(r"(so.?m|sum|сум|сўм)$", "", digits, flags=re.I)
    if not digits.isdigit():
        _send("sendMessage", chat_id=admin.tg_id,
                text="Summani faqat raqam bilan yozing, masalan: 50000\nBekor qilish: /bekor")
        return True
    amount = int(digits)
    if not billing.MIN_AMOUNT <= amount <= billing.MAX_AMOUNT:
        _send("sendMessage", chat_id=admin.tg_id,
                text=f"Summa {billing.money(billing.MIN_AMOUNT)} dan {billing.money(billing.MAX_AMOUNT)} gacha bo‘lishi kerak.")
        return True
    done = billing.approve_payment(payment.id, amount, admin=admin)
    if done is None:
        _send("sendMessage", chat_id=admin.tg_id, text="Bu to‘lov allaqachon ko‘rib chiqilgan.")
    else:
        extra = (f" + promokod bonusi {billing.money(done.promo_bonus)} "
                 f"(promokod egasiga ham {billing.money(done.promo_bonus)})") if done.promo_bonus else ""
        _send("sendMessage", chat_id=admin.tg_id,
                text=(f"✅ To‘lov #{done.id}: {done.user.display_name or done.user.tg_id} hisobiga "
                      f"{billing.money(amount)}{extra} qo‘shildi. Balansi: {billing.money(done.user.balance)}."))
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
        _send("sendMessage", chat_id=chat_id, text=str(e))
        return True
    except tg.TgError:
        _send("sendMessage", chat_id=chat_id, text="Rasmni qabul qilib bo‘lmadi. Qaytadan yuborib ko‘ring.")
        return True
    pct = BillingSettings.get().promo_percent
    lines = [f"Chekingiz qabul qilindi (#{payment.id}) va tekshirishga yuborildi.",
             "Tasdiqlangach, hisobingiz to‘ldiriladi va sizga xabar keladi."]
    markup = None
    if pct and payment.referrer_id:
        lines += ["", f"🎟 Promokod qo‘llandi: +{pct}% qo‘shimcha tushadi."]
    elif pct:
        lines += ["", f"🎟 Do‘stingizning promokodi bo‘lsa, hozir kiriting — shu to‘lovga +{pct}% qo‘shiladi."]
        markup = {"inline_keyboard": [[{"text": "🎟 Promokodim bor", "callback_data": "promo:ask"}]]}
    _send("sendMessage", chat_id=chat_id, text="\n".join(lines), reply_markup=markup)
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
    _sent.keyboard = None
    dispatch(user, msg, webapp_url)
    ensure_menu(user, msg["chat"]["id"])  # eski menyu turgan bo'lsa — qayta /start bosmasa ham yangilanadi


def dispatch(user, msg, webapp_url):
    """Bitta xabarni tegishli bo'limga yo'naltiradi."""
    text = (msg.get("text") or "").strip()
    chat_id = msg["chat"]["id"]
    command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
    if text == BTN_TEST or command == "/test":
        return send_test(user, chat_id, webapp_url)
    if text == BTN_TOPUP or command == "/tolov":
        return send_topup(user, chat_id)
    if text == BTN_BALANCE or command == "/balans":
        return send_balance(user, chat_id)
    if msg.get("contact"):
        return handle_contact(user, msg)
    if text == BTN_BACK:
        _send("sendMessage", chat_id=chat_id, text="Asosiy menyu 👇", reply_markup=MENU)
        return
    if command == "/promokod" and len(text.split()) > 1:  # "/promokod 901234567" — do'stining kodini kiritish
        return enter_promo(user, chat_id, text.split(None, 1)[1])
    if text == BTN_REF or command == "/promokod":
        return send_referral(user, chat_id)
    if user.is_admin and text and handle_admin_amount(user, text):
        return
    if handle_receipt(user, msg):
        return
    if promo.looks_like_code(text):  # faqat raqamlardan iborat xabar — promokod deb qabul qilinadi
        return enter_promo(user, chat_id, text)
    send_welcome(user, msg["chat"]["id"], webapp_url)
