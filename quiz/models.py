from django.db import models


class TelegramUser(models.Model):
    tg_id = models.BigIntegerField("Telegram ID", unique=True)
    first_name = models.CharField("Ism", max_length=128, blank=True)
    last_name = models.CharField("Familiya", max_length=128, blank=True)
    username = models.CharField("Username", max_length=64, blank=True)
    language_code = models.CharField("Til", max_length=16, blank=True)
    is_blocked = models.BooleanField("Bloklangan", default=False)
    # --- hisob-kitob
    balance = models.BigIntegerField("Balans (so‘m)", default=0)
    free_left = models.PositiveIntegerField("Qolgan bepul savollar", default=3)
    unlimited = models.BooleanField("Cheksiz (bepul) foydalanish", default=False,
                                    help_text="Belgilansa, bu foydalanuvchidan pul yechilmaydi")
    is_admin = models.BooleanField("To‘lov admini", default=False,
                                   help_text="Chek rasmlari shu profilga keladi va u to‘lovni tasdiqlaydi. "
                                             "Bot unga yoza olishi uchun u botga kamida bir marta /start yuborgan "
                                             "bo‘lishi kerak.")
    created_at = models.DateTimeField("Qo‘shilgan", auto_now_add=True)
    last_seen = models.DateTimeField("Oxirgi faollik", null=True, blank=True)
    # ilova (Web App) ochiq turganda har ~45 soniyada yangilanadi — "hozir onlayn"lar shundan hisoblanadi
    web_seen = models.DateTimeField("Ilovada oxirgi marta", null=True, blank=True, db_index=True)
    # botdagi pastki menyuning qaysi versiyasi yuborilgan (quiz/bot.py: MENU_VERSION); eskirgan bo'lsa bot o'zi yangilaydi
    menu_version = models.PositiveSmallIntegerField(default=0, editable=False)
    # --- promokod (referal): foydalanuvchi botda o'z telefon raqamini yuborsa, raqami (998 siz) uning promokodi bo'ladi
    phone = models.CharField("Telefon raqami", max_length=20, blank=True)
    promo_code = models.CharField("Promokodi", max_length=20, null=True, blank=True, unique=True,
                                  help_text="Telefon raqamining 998 dan keyingi qismi. Boshqalar shu kodni kiritadi")
    used_promo = models.ForeignKey("self", verbose_name="Kiritgan promokodi egasi", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="referred",
                                   help_text="Shu foydalanuvchining har bir tasdiqlangan to‘lovida ikkalasiga bonus tushadi")

    class Meta:
        verbose_name = "Foydalanuvchi"
        verbose_name_plural = "Foydalanuvchilar"
        ordering = ["-last_seen"]

    def __str__(self):
        return self.display_name or str(self.tg_id)

    @property
    def display_name(self):
        name = f"{self.first_name} {self.last_name}".strip()
        return name or (f"@{self.username}" if self.username else "")

    # DRF IsAuthenticated uchun
    @property
    def is_authenticated(self):
        return True


class PaymentAdminProfile(TelegramUser):
    """Admin panelda alohida bo'lim: to'lov adminlari (Telegram ID bo'yicha qo'shiladi). Jadvali — TelegramUser."""

    class Meta:
        proxy = True
        verbose_name = "To‘lov admini"
        verbose_name_plural = "To‘lov adminlari"


class Module(models.Model):
    LIST = "list"        # bosh sahifada sarlavha va uning ostida mavzular ro'yxati (ma'ruza modullari)
    BUTTONS = "buttons"  # har bir mavzu bosh sahifada alohida katta tugma (tushgan testlar to'plamlari)
    MENU = "menu"        # bitta katta tugma; bosilganda ichidagi qismlar ro'yxati ochiladi
    DISPLAYS = [(LIST, "Ro‘yxat (ma’ruza moduli)"), (BUTTONS, "Har bir mavzu alohida tugma"),
                (MENU, "Bitta tugma, ichida qismlar")]

    number = models.PositiveIntegerField("Raqam", unique=True)
    title = models.CharField("Nomi", max_length=255)
    display = models.CharField("Bosh sahifada ko‘rinishi", max_length=8, choices=DISPLAYS, default=LIST)

    class Meta:
        verbose_name = "Modul"
        verbose_name_plural = "Modullar"
        ordering = ["number"]

    def __str__(self):
        return f"{self.number}-modul. {self.title}"


class Topic(models.Model):
    module = models.ForeignKey(Module, verbose_name="Modul", related_name="topics", on_delete=models.CASCADE)
    code = models.CharField("Kod", max_length=16, unique=True)  # masalan "1.1"
    order = models.PositiveIntegerField("Tartib", default=0)
    title = models.CharField("Nomi", max_length=255)
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Mavzu"
        verbose_name_plural = "Mavzular"
        ordering = ["order"]

    def __str__(self):
        return f"{self.code}. {self.title}"


class Question(models.Model):
    topic = models.ForeignKey(Topic, verbose_name="Mavzu", related_name="questions", on_delete=models.CASCADE)
    text = models.TextField("Savol")
    correct = models.TextField("To‘g‘ri javob")
    wrong1 = models.TextField("Xato javob 1")
    wrong2 = models.TextField("Xato javob 2")
    wrong3 = models.TextField("Xato javob 3", blank=True)  # bo'sh bo'lsa — savolda 3 ta variant
    is_active = models.BooleanField("Faol", default=True)
    is_hard = models.BooleanField("Qiyin savol", default=False, db_index=True,
                                  help_text="Oylik testlarda har bir testning 20% qismi qiyin savollardan olinadi")

    class Meta:
        verbose_name = "Savol"
        verbose_name_plural = "Savollar"
        ordering = ["topic__order", "id"]

    def __str__(self):
        return self.text[:80]

    @property
    def options(self):
        """0-indeks doim to'g'ri javob; foydalanuvchiga aralashtirilgan tartibda yuboriladi."""
        return [o for o in (self.correct, self.wrong1, self.wrong2, self.wrong3) if o]


class QuestionExplanation(models.Model):
    """To'g'ri javob nega to'g'ri ekani haqida qisqa izoh (oldindan AI yordamida, ma'ruza asosida tuziladi)."""
    question = models.OneToOneField(Question, verbose_name="Savol", related_name="explanation",
                                    on_delete=models.CASCADE)
    text = models.TextField("Izoh")
    updated_at = models.DateTimeField("Yangilangan", auto_now=True)

    class Meta:
        verbose_name = "Izoh"
        verbose_name_plural = "Izohlar"

    def __str__(self):
        return self.text[:80]


class QuizSession(models.Model):
    STRICT = "strict"   # to'g'ri topmaguncha keyingisiga o'tmaydi
    EXAM = "exam"       # har savolga bitta urinish
    MODES = [(STRICT, "Mashq (to‘g‘ri topguncha)"), (EXAM, "Imtihon (bitta urinish)")]

    user = models.ForeignKey(TelegramUser, verbose_name="Foydalanuvchi", related_name="sessions",
                             on_delete=models.CASCADE)
    topic = models.ForeignKey(Topic, verbose_name="Mavzu", related_name="sessions", null=True, blank=True,
                              on_delete=models.SET_NULL, help_text="Bo‘sh bo‘lsa — aralash test")
    is_mixed = models.BooleanField("Aralash", default=False)
    label = models.CharField("Aralash test nomi", max_length=120, blank=True)  # masalan "Sentabr–Oktabr aralash"
    mode = models.CharField("Rejim", max_length=8, choices=MODES, default=STRICT)
    total = models.PositiveIntegerField("Savollar soni", default=0)
    position = models.PositiveIntegerField("Javob berilgan", default=0)  # javob berilgan savollar soni
    correct_count = models.PositiveIntegerField("Birinchi urinishda to‘g‘ri", default=0)
    started_at = models.DateTimeField("Boshlangan", auto_now_add=True)
    finished_at = models.DateTimeField("Tugagan", null=True, blank=True)
    # Yaxshi natija uchun qaytarilgan pul: None — hali hisoblanmagan (test tugamagan), 0 — bonus berilmagan
    bonus = models.PositiveIntegerField("Bonus (qaytarilgan summa)", null=True, blank=True)

    class Meta:
        verbose_name = "Test urinishi"
        verbose_name_plural = "Test urinishlari"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.user} — {self.title}"

    @property
    def title(self):
        if self.is_mixed or self.topic_id is None:
            return self.label or "Aralash test"
        if self.topic.module.display == Module.MENU:  # "Nozima — 2-qism"
            return f"{self.topic.module.title} — {self.topic.title}"
        return self.topic.title

    @property
    def is_complete(self):
        return self.total > 0 and self.position >= self.total

    @property
    def percent(self):
        return round(100 * self.correct_count / self.position) if self.position else 0


class SessionQuestion(models.Model):
    session = models.ForeignKey(QuizSession, related_name="items", on_delete=models.CASCADE)
    question = models.ForeignKey(Question, verbose_name="Savol", related_name="+", on_delete=models.CASCADE)
    index = models.PositiveIntegerField("Tartib")
    # Variantlar tartibi: har bir belgi Question.options indeksi ("2031" -> A=options[2], B=options[0], ...)
    order = models.CharField(max_length=4)
    tried = models.CharField("Xato bosilgan o‘rinlar", max_length=4, blank=True)
    answered = models.BooleanField("Javob berilgan", default=False)
    first_try_correct = models.BooleanField("Birinchi urinishda to‘g‘ri", null=True)
    answered_at = models.DateTimeField("Javob vaqti", null=True, blank=True, db_index=True)
    # Shu savol uchun yechilgan summa: bo'sh — hali haq olinmagan, 0 — bepul, >0 — balansdan yechilgan
    cost = models.PositiveIntegerField("Yechilgan summa", null=True, blank=True)

    class Meta:
        verbose_name = "Urinishdagi savol"
        verbose_name_plural = "Urinishdagi savollar"
        ordering = ["index"]
        constraints = [models.UniqueConstraint(fields=["session", "index"], name="uniq_session_index")]


# ------------------------------------------------------------------ hisob-kitob


class BillingSettings(models.Model):
    """Narx sozlamalari (bitta yozuv). Admin panelda o'zgartiriladi."""
    price = models.PositiveIntegerField("1 ta savol narxi (so‘m)", default=500)
    free_questions = models.PositiveIntegerField("Yangi foydalanuvchiga bepul savollar", default=3)
    note = models.TextField("To‘lov bo‘yicha qo‘shimcha ko‘rsatma", blank=True, default="",
                            help_text="Hisob sahifasida kartalar ustida ko‘rinadi (ixtiyoriy)")
    # --- yaxshi natija uchun bonus: test oxirigacha ishlanib, natija chegaradan past bo'lmasa,
    #     shu testga sarflangan pulning bir qismi hisobga qaytariladi
    bonus_percent = models.PositiveIntegerField(
        "Bonus: qaytariladigan ulush (%)", default=20,
        help_text="Testga sarflangan pulning necha foizi qaytariladi. 0 — bonus o‘chirilgan")
    bonus_threshold = models.PositiveIntegerField(
        "Bonus: eng kam natija (%)", default=80, help_text="Natija shundan past bo‘lmasa bonus beriladi")
    bonus_min_questions = models.PositiveIntegerField(
        "Bonus: testdagi eng kam savollar soni", default=1,
        help_text="Bundan kam savolli testlarga bonus berilmaydi (masalan 10). 1 — cheklov yo‘q")
    promo_percent = models.PositiveIntegerField(
        "Promokod: qo‘shimcha ulush (%)", default=30,
        help_text="Promokod bilan qilingan to‘lovda to‘lovchiga ham, promokod egasiga ham to‘lov summasining "
                  "shuncha foizi qo‘shimcha tushadi. 0 — promokodlar o‘chirilgan")

    class Meta:
        verbose_name = "Narx sozlamalari"
        verbose_name_plural = "Narx sozlamalari"

    def __str__(self):
        return f"1 ta savol — {self.price} so‘m, {self.free_questions} ta bepul"

    def save(self, *args, **kwargs):
        self.pk = 1  # yagona yozuv
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Card(models.Model):
    """Foydalanuvchilar pul o'tkazadigan karta. Bir nechta bo'lishi mumkin."""
    bank = models.CharField("Bank / karta turi", max_length=64, blank=True, help_text="Masalan: Uzcard, Humo, Kapitalbank")
    number = models.CharField("Karta raqami", max_length=32)
    holder = models.CharField("Karta egasi", max_length=128, blank=True)
    is_active = models.BooleanField("Ko‘rsatilsin", default=True)
    order = models.PositiveIntegerField("Tartib", default=0)

    class Meta:
        verbose_name = "Karta"
        verbose_name_plural = "Kartalar"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.bank} {self.number}".strip()


class Payment(models.Model):
    """Hisobni to'ldirish so'rovi: foydalanuvchi chek rasmini yuboradi, admin tasdiqlab summani kiritadi."""
    PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
    STATUSES = [(PENDING, "Tekshirilmoqda"), (APPROVED, "Tasdiqlangan"), (REJECTED, "Rad etilgan")]

    user = models.ForeignKey(TelegramUser, verbose_name="Foydalanuvchi", related_name="payments",
                             on_delete=models.CASCADE)
    receipt = models.ImageField("Chek rasmi", upload_to="receipts/%Y/%m")
    note = models.CharField("Foydalanuvchi izohi", max_length=255, blank=True)
    status = models.CharField("Holati", max_length=10, choices=STATUSES, default=PENDING, db_index=True)
    amount = models.PositiveBigIntegerField("Hisobga qo‘shilgan summa (so‘m)", null=True, blank=True)
    # promokod: chek yuborilganda foydalanuvchida kiritilgan promokod bo'lsa, uning egasi shu yerga yoziladi
    referrer = models.ForeignKey(TelegramUser, verbose_name="Promokod egasi", null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="referral_payments")
    promo_bonus = models.PositiveBigIntegerField("Promokod bonusi (har biriga, so‘m)", default=0)
    reject_reason = models.CharField("Rad etish sababi", max_length=255, blank=True)
    reviewed_by = models.ForeignKey(TelegramUser, verbose_name="Ko‘rib chiqqan admin", related_name="reviewed_payments",
                                    null=True, blank=True, on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField("Ko‘rib chiqilgan vaqt", null=True, blank=True)
    # "Tasdiqlash"ni bosgan va endi summani yozishi kutilayotgan admin (bot uchun)
    asking_admin = models.ForeignKey(TelegramUser, related_name="+", null=True, blank=True, on_delete=models.SET_NULL)
    asked_at = models.DateTimeField(null=True, blank=True)
    admin_messages = models.JSONField(default=list, blank=True)  # adminlarga yuborilgan xabarlar (yangilash uchun)
    created_at = models.DateTimeField("Yuborilgan", auto_now_add=True)

    class Meta:
        verbose_name = "To‘lov (chek)"
        verbose_name_plural = "To‘lovlar (cheklar)"
        ordering = ["-created_at"]

    def __str__(self):
        return f"#{self.pk} {self.user} — {self.get_status_display()}"


class Broadcast(models.Model):
    """Yangilik: admin panelda yoziladi va bot orqali foydalanuvchilarga yuboriladi (quiz/broadcast.py)."""
    ADMINS, ALL = "admins", "all"
    AUDIENCES = [(ADMINS, "Sinov: faqat to‘lov adminlariga"), (ALL, "Hammaga (botdan foydalanganlarning barchasiga)")]
    NEW, SENDING, DONE = "new", "sending", "done"
    STATUSES = [(NEW, "Navbatda"), (SENDING, "Yuborilmoqda"), (DONE, "Yuborildi")]

    # Xabar ostidagi tugma (ixtiyoriy): botdagi menyulardan biri
    NO_BUTTON, BTN_TEST, BTN_TOPUP, BTN_BALANCE, BTN_PROMO, BTN_MENU = "", "test", "topup", "balance", "promo", "menu"
    BUTTONS = [(NO_BUTTON, "Tugmasiz"),
               (BTN_TEST, "📝 Testni ochish (ilovani ochadi)"),
               (BTN_TOPUP, "💳 Hisobni to‘ldirish (kartalar va chek yuborish ko‘rsatmasi)"),
               (BTN_BALANCE, "💰 Balansim"),
               (BTN_PROMO, "🎁 Promokod"),
               (BTN_MENU, "⌨️ Pastki menyuni yangilash (hammada botning yangi tugmalari chiqadi)")]

    text = models.TextField("Xabar matni", max_length=3500, blank=True)
    button = models.CharField("Xabar ostidagi tugma", max_length=8, choices=BUTTONS, blank=True, default="")
    audience = models.CharField("Kimga", max_length=8, choices=AUDIENCES)
    status = models.CharField("Holat", max_length=8, choices=STATUSES, default=NEW)
    total = models.PositiveIntegerField("Qabul qiluvchilar", default=0)
    sent = models.PositiveIntegerField("Yetib bordi", default=0)
    failed = models.PositiveIntegerField("Yetib bormadi", default=0)
    cursor = models.BigIntegerField(default=0, editable=False)  # oxirgi yuborilgan foydalanuvchi id si (davom ettirish uchun)
    created_at = models.DateTimeField("Yaratilgan", auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)  # yuborish davom etayotganini bildiradi
    finished_at = models.DateTimeField("Tugagan", null=True, blank=True)

    class Meta:
        verbose_name = "Yangilik"
        verbose_name_plural = "Yangilik yuborish"
        ordering = ["-id"]

    def __str__(self):
        return self.text[:60] or f"Yangilik #{self.pk}"


class BroadcastMedia(models.Model):
    """Yangilikka biriktirilgan rasm yoki video (1–10 ta). Bir nechta bo'lsa albom bo'lib ketadi."""
    PHOTO, VIDEO = "photo", "video"
    KINDS = [(PHOTO, "Rasm"), (VIDEO, "Video")]

    broadcast = models.ForeignKey(Broadcast, related_name="media", on_delete=models.CASCADE)
    file = models.FileField("Rasm yoki video", upload_to="broadcast/%Y/%m")
    kind = models.CharField("Turi", max_length=8, choices=KINDS, editable=False)
    # Telegram fayl identifikatori: birinchi yuborishda olinadi, keyingi qabul qiluvchilarga fayl qayta yuklanmaydi
    file_id = models.CharField(max_length=255, blank=True, editable=False)

    class Meta:
        verbose_name = "Rasm / video"
        verbose_name_plural = "Rasm va videolar (ixtiyoriy, 10 tagacha)"
        ordering = ["id"]

    def __str__(self):
        return self.file.name.rsplit("/", 1)[-1]


class TopupVisit(models.Model):
    """Foydalanuvchi hisobni to'ldirish joyiga kirgani (quiz/track.py). Chek yubormaganlarni topish uchun."""
    BOT, WEB_TAB, WEB_PAYWALL, NO_MONEY = "bot", "tab", "paywall", "empty"
    SOURCES = [(BOT, "Bot: «Hisobni to‘ldirish» tugmasi"),
               (WEB_TAB, "Ilova: «Hisob» bo‘limi"),
               (WEB_PAYWALL, "Ilova: «mablag‘ yetarli emas» oynasidagi tugma"),
               (NO_MONEY, "Ilova: mablag‘ tugadi (to‘lov oynasi chiqdi)")]

    user = models.ForeignKey(TelegramUser, verbose_name="Foydalanuvchi", related_name="topup_visits",
                             on_delete=models.CASCADE)
    source = models.CharField("Qayerdan", max_length=8, choices=SOURCES)
    created_at = models.DateTimeField("Kirgan vaqti", auto_now_add=True, db_index=True)
    last_at = models.DateTimeField("Oxirgi marta")
    count = models.PositiveIntegerField("Necha marta", default=1)  # 10 daqiqa ichidagi takroriy kirishlar

    class Meta:
        verbose_name = "Hisobni to‘ldirishga kirish"
        verbose_name_plural = "Hisobni to‘ldirishga kirganlar"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} — {self.get_source_display()}"
