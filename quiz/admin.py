from django import forms
from django.contrib import admin, messages
from django.db import transaction
from django.urls import reverse
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from django.utils.html import format_html

from . import billing, broadcast, presence, tg
from .models import (BillingSettings, Broadcast, BroadcastMedia, Card, Module, Payment, PaymentAdminProfile, Question,
                     QuestionExplanation, QuizSession, SessionQuestion, TelegramUser, Topic, TopupVisit)


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class SessionInline(ReadOnlyInline):
    model = QuizSession
    fields = ("title_col", "mode", "progress", "percent_col", "started_at", "finished_at")
    readonly_fields = fields
    ordering = ("-started_at",)
    verbose_name_plural = "Test urinishlari"

    @admin.display(description="Test")
    def title_col(self, obj):
        return obj.title

    @admin.display(description="Javob berilgan")
    def progress(self, obj):
        return f"{obj.position} / {obj.total}"

    @admin.display(description="Natija")
    def percent_col(self, obj):
        return f"{obj.percent}%" if obj.position else "—"


class OnlineFilter(admin.SimpleListFilter):
    title = "onlayn"
    parameter_name = "online"

    def lookups(self, request, model_admin):
        return [("1", "Hozir onlayn (ilova ochiq)")]

    def queryset(self, request, queryset):
        if self.value() == "1":
            return queryset.filter(pk__in=presence.online_users().values("pk"))
        return queryset


@admin.register(TelegramUser)
class TelegramUserAdmin(admin.ModelAdmin):
    list_display = ("full_name", "username_link", "tg_id", "online", "balance_col", "free_left", "paid_total",
                    "answered", "accuracy", "last_seen", "is_admin", "is_blocked")
    list_filter = (OnlineFilter, "is_admin", "unlimited", "is_blocked", "created_at", "last_seen")
    search_fields = ("first_name", "last_name", "username", "tg_id", "phone")
    raw_id_fields = ("used_promo",)
    readonly_fields = ("tg_id", "first_name", "last_name", "username", "language_code",
                       "created_at", "last_seen", "web_seen", "phone", "promo_code")
    fieldsets = (
        (None, {"fields": readonly_fields}),
        ("Hisob", {"fields": ("balance", "free_left", "unlimited")}),
        ("Promokod", {"fields": ("used_promo",),
                      "description": "Telefon raqami va o‘z promokodi yuqorida. Bu yerda — u kiritgan (do‘stining) promokodi."}),
        ("Huquqlar", {"fields": ("is_admin", "is_blocked")}),
    )
    inlines = [SessionInline]
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("payments").annotate(
            _tests=Count("sessions", distinct=True),
            _answered=Count("sessions__items", filter=Q(sessions__items__answered=True)),
            _correct=Count("sessions__items", filter=Q(sessions__items__first_try_correct=True)),
        )

    @admin.display(description="Onlayn", boolean=True, ordering="web_seen")
    def online(self, obj):
        return bool(obj.web_seen and obj.web_seen >= timezone.now() - presence.ONLINE_WINDOW)

    @admin.display(description="Balans", ordering="balance")
    def balance_col(self, obj):
        return billing.money(obj.balance)

    @admin.display(description="To‘lagan")
    def paid_total(self, obj):
        total = sum(p.amount or 0 for p in obj.payments.all() if p.status == Payment.APPROVED)
        return billing.money(total) if total else "—"

    @admin.display(description="Ism", ordering="first_name")
    def full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip() or "—"

    @admin.display(description="Username", ordering="username")
    def username_link(self, obj):
        if not obj.username:
            return "—"
        return format_html('<a href="https://t.me/{0}" target="_blank" rel="noopener">@{0}</a>', obj.username)

    @admin.display(description="Testlar", ordering="_tests")
    def tests(self, obj):
        return obj._tests

    @admin.display(description="Javoblar", ordering="_answered")
    def answered(self, obj):
        return obj._answered

    @admin.display(description="To‘g‘ri (1-urinishda)")
    def accuracy(self, obj):
        return f"{round(100 * obj._correct / obj._answered)}%" if obj._answered else "—"


class PaymentAdminAddForm(forms.ModelForm):
    tg_id = forms.IntegerField(
        label="Telegram ID", min_value=1,
        help_text="Raqamli ID, masalan 123456789. Bilish uchun u odam Telegramda @userinfobot ga yozsin. "
                  "Agar u botdan foydalangan bo‘lsa, shu profili admin qilinadi.")

    class Meta:
        model = PaymentAdminProfile
        fields = ("tg_id", "first_name")
        labels = {"first_name": "Ism (ixtiyoriy)"}
        help_texts = {"first_name": "U botga kirganda Telegramdagi ismi bilan almashadi."}

    def validate_unique(self):
        pass  # mavjud foydalanuvchi bo'lsa xato emas — u admin qilinadi (save_model)


@admin.register(PaymentAdminProfile)
class PaymentAdminProfileAdmin(admin.ModelAdmin):
    """Cheklarni tasdiqlaydigan odamlar. Qo'shish uchun Telegram ID kifoya."""
    list_display = ("full_name", "tg_id", "username_link", "last_seen", "is_blocked")
    search_fields = ("first_name", "last_name", "username", "tg_id")
    actions = ["revoke"]

    def get_queryset(self, request):
        return super().get_queryset(request).filter(is_admin=True)

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = PaymentAdminAddForm
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        if obj is None:
            return ("tg_id", "first_name")
        return ("tg_id", "full_name", "username_link", "last_seen", "is_admin", "is_blocked")

    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else ("tg_id", "full_name", "username_link", "last_seen")

    def has_delete_permission(self, request, obj=None):
        return False  # profil o'chirilmaydi (natijalari bilan birga ketadi) — faqat adminlikdan chiqariladi

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    @admin.action(description="Tanlanganlarni adminlikdan chiqarish")
    def revoke(self, request, queryset):
        n = queryset.update(is_admin=False)
        self.message_user(request, f"{n} ta profil adminlikdan chiqarildi.")

    @admin.display(description="Ism", ordering="first_name")
    def full_name(self, obj):
        return f"{obj.first_name} {obj.last_name}".strip() or "—"

    @admin.display(description="Username", ordering="username")
    def username_link(self, obj):
        if not obj.username:
            return "—"
        return format_html('<a href="https://t.me/{0}" target="_blank" rel="noopener">@{0}</a>', obj.username)

    def save_model(self, request, obj, form, change):
        if change:
            return super().save_model(request, obj, form, change)
        existing = TelegramUser.objects.filter(tg_id=obj.tg_id).first()
        if existing is not None:  # botdan foydalangan odam — o'sha profil admin qilinadi
            existing.is_admin = True
            existing.save(update_fields=["is_admin"])
            obj.__dict__.update({k: v for k, v in existing.__dict__.items() if k != "_state"})
            obj._state.adding = False
        else:
            obj.is_admin = True
            obj.free_left = BillingSettings.get().free_questions
            super().save_model(request, obj, form, change)
        ok = tg.safe("sendMessage", chat_id=obj.tg_id,
                     text="Siz to‘lov admini etib tayinlandingiz.\n"
                          "Foydalanuvchilar yuborgan chek rasmlari shu chatga keladi: «Tasdiqlash»ni bosib, "
                          "kartaga tushgan summani yozasiz yoki «Rad etish»ni bosasiz.")
        if ok:
            messages.success(request, "Bot bu profilga xabar yubordi — cheklar unga kelaveradi.")
        else:
            messages.warning(request, "Bot bu profilga xabar yubora olmadi. U botga kirib /start bosishi kerak "
                                      "(Telegram ID to‘g‘riligini ham tekshiring) — shundan keyin cheklar unga keladi.")


class SessionQuestionInline(ReadOnlyInline):
    model = SessionQuestion
    fields = ("index", "question", "answered", "first_try_correct", "wrong_tries")
    readonly_fields = fields
    show_change_link = False
    verbose_name_plural = "Savollar"

    @admin.display(description="Xato urinishlar")
    def wrong_tries(self, obj):
        return len(obj.tried)


@admin.register(QuizSession)
class QuizSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "title_col", "mode", "progress", "percent_col", "bonus", "started_at", "finished_at")
    list_filter = ("mode", "is_mixed", "topic__module", "started_at")
    search_fields = ("user__first_name", "user__last_name", "user__username", "user__tg_id")
    list_select_related = ("user", "topic")
    readonly_fields = ("user", "topic", "is_mixed", "mode", "total", "position", "correct_count", "bonus",
                       "started_at", "finished_at")
    inlines = [SessionQuestionInline]
    date_hierarchy = "started_at"

    def has_add_permission(self, request):
        return False

    @admin.display(description="Test")
    def title_col(self, obj):
        return obj.title

    @admin.display(description="Javob berilgan")
    def progress(self, obj):
        return f"{obj.position} / {obj.total}"

    @admin.display(description="Natija", ordering="correct_count")
    def percent_col(self, obj):
        return f"{obj.percent}%" if obj.position else "—"


class TopicInline(admin.TabularInline):
    model = Topic
    extra = 0
    fields = ("code", "order", "title", "is_active")
    show_change_link = True


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ("number", "title", "topic_count")
    list_display_links = ("number", "title")
    inlines = [TopicInline]

    @admin.display(description="Mavzular")
    def topic_count(self, obj):
        return obj.topics.count()


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "module", "question_count", "is_active")
    list_display_links = ("code", "title")
    list_filter = ("module", "is_active")
    list_editable = ("is_active",)
    search_fields = ("code", "title")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_q=Count("questions"))

    @admin.display(description="Savollar", ordering="_q")
    def question_count(self, obj):
        return obj._q


class ExplanationInline(admin.StackedInline):
    model = QuestionExplanation
    extra = 0
    max_num = 1
    fields = ("text",)
    verbose_name_plural = "Izoh (to‘g‘ri javob nega to‘g‘ri)"


class HasExplanationFilter(admin.SimpleListFilter):
    title = "izoh"
    parameter_name = "izoh"

    def lookups(self, request, model_admin):
        return [("1", "Izohi bor"), ("0", "Izohi yo‘q")]

    def queryset(self, request, queryset):
        if self.value() in ("0", "1"):
            return queryset.filter(explanation__isnull=self.value() == "0")
        return queryset


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("short_text", "topic", "has_explanation", "is_hard", "is_active")
    list_filter = ("is_hard", "is_active", HasExplanationFilter, "topic__module", "topic")
    list_editable = ("is_hard",)
    inlines = [ExplanationInline]
    search_fields = ("text", "correct", "wrong1", "wrong2", "wrong3")
    list_select_related = ("topic",)
    list_per_page = 50

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("explanation")

    @admin.display(description="Savol")
    def short_text(self, obj):
        return obj.text[:110]

    @admin.display(description="Izoh", boolean=True)
    def has_explanation(self, obj):
        return hasattr(obj, "explanation")


# ------------------------------------------------------------------ hisob-kitob


@admin.register(Card)
class CardAdmin(admin.ModelAdmin):
    list_display = ("number", "bank", "holder", "is_active", "order")
    list_editable = ("is_active", "order")


@admin.register(BillingSettings)
class BillingSettingsAdmin(admin.ModelAdmin):
    list_display = ("__str__",)

    def has_add_permission(self, request):
        return not BillingSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    """Cheklar ro'yxati. Asosiy tasdiqlash Telegram bot orqali bo'ladi; bu yerdan ham tasdiqlash yoki
    rad etish mumkin: "Tekshirilmoqda" holatidagi chekni ochib, summani yozing va holatini o'zgartiring."""
    list_display = ("id", "user", "status", "amount_col", "created_at", "reviewed_by", "reviewed_at", "thumb")
    list_filter = ("status", "created_at")
    search_fields = ("user__first_name", "user__last_name", "user__username", "user__tg_id")
    list_select_related = ("user", "reviewed_by")
    date_hierarchy = "created_at"
    fields = ("user", "preview", "note", "status", "amount", "reject_reason", "referrer", "promo_bonus",
              "reviewed_by", "reviewed_at", "created_at")

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        base = ("user", "preview", "note", "referrer", "promo_bonus", "reviewed_by", "reviewed_at", "created_at")
        if obj is not None and obj.status != Payment.PENDING:  # qaror qabul qilingan — o'zgartirib bo'lmaydi
            return base + ("status", "amount", "reject_reason")
        return base

    @admin.display(description="Summa", ordering="amount")
    def amount_col(self, obj):
        return billing.money(obj.amount) if obj.amount else "—"

    def _img(self, obj, height):
        url = reverse("receipt_image", args=[obj.pk])
        return format_html('<a href="{0}" target="_blank"><img src="{0}" style="height:{1}px;border-radius:6px"></a>',
                           url, height)

    @admin.display(description="Chek")
    def thumb(self, obj):
        return self._img(obj, 48)

    @admin.display(description="Chek rasmi")
    def preview(self, obj):
        return self._img(obj, 520)

    def save_model(self, request, obj, form, change):
        """Holat o'zgartirilganda pul qo'shish / rad etish umumiy xizmat orqali bajariladi
        (bot orqali tasdiqlash bilan bir xil: balans, adminlardagi xabar, foydalanuvchiga xabar)."""
        old = Payment.objects.get(pk=obj.pk)
        if old.status != Payment.PENDING or obj.status == Payment.PENDING:
            messages.info(request, "Holat o‘zgarmadi.")
            return
        if obj.status == Payment.APPROVED:
            if not obj.amount or not billing.MIN_AMOUNT <= obj.amount <= billing.MAX_AMOUNT:
                messages.error(request, "Tasdiqlash uchun hisobga qo‘shiladigan summani kiriting.")
                return
            done = billing.approve_payment(obj.pk, obj.amount)
            if done:
                messages.success(request, f"{done.user} hisobiga {billing.money(obj.amount)} qo‘shildi.")
        elif obj.status == Payment.REJECTED:
            billing.reject_payment(obj.pk, reason=obj.reject_reason)
            messages.warning(request, "Chek rad etildi, foydalanuvchiga xabar yuborildi.")


# ------------------------------------------------------------------ hisobni to'ldirishga kirganlar


class ReceiptAfterFilter(admin.SimpleListFilter):
    title = "chek"
    parameter_name = "receipt"

    def lookups(self, request, model_admin):
        return [("no", "Chek yubormaganlar"), ("yes", "Chek yuborganlar")]

    def queryset(self, request, queryset):
        if self.value() == "no":
            return queryset.filter(_sent=False)
        if self.value() == "yes":
            return queryset.filter(_sent=True)
        return queryset


@admin.register(TopupVisit)
class TopupVisitAdmin(admin.ModelAdmin):
    """Kim hisobni to'ldirish joyiga kirgan (botda tugmani bosgan, ilovada «Hisob»ni ochgan yoki mablag'i tugagan).
    «Chek yubormaganlar» filtri — kirgan, lekin shundan keyin chek yubormaganlar (masalan, pul o'tkazib, chekni unutganlar)."""
    list_display = ("user_link", "contact", "source", "created_at", "count", "receipt_after", "balance")
    list_filter = (ReceiptAfterFilter, "source", "created_at")
    search_fields = ("user__first_name", "user__last_name", "user__username", "user__tg_id", "user__phone")
    list_select_related = ("user",)
    date_hierarchy = "created_at"
    list_per_page = 100

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        later = Payment.objects.filter(user=OuterRef("user"), created_at__gte=OuterRef("created_at"))
        return super().get_queryset(request).annotate(_sent=Exists(later))

    @admin.display(description="Foydalanuvchi", ordering="user__first_name")
    def user_link(self, obj):
        url = reverse("admin:quiz_telegramuser_change", args=[obj.user_id])
        return format_html('<a href="{}">{}</a>', url, obj.user.display_name or obj.user.tg_id)

    @admin.display(description="Aloqa")
    def contact(self, obj):
        u = obj.user
        parts = []
        if u.username:
            parts.append(format_html('<a href="https://t.me/{0}" target="_blank" rel="noopener">@{0}</a>', u.username))
        if u.phone:
            parts.append(format_html("+{}", u.phone))
        parts.append(format_html("ID {}", u.tg_id))
        return format_html(" · ".join("{}" for _ in parts), *parts)

    @admin.display(description="Shundan keyin chek", boolean=True, ordering="_sent")
    def receipt_after(self, obj):
        return obj._sent

    @admin.display(description="Balans", ordering="user__balance")
    def balance(self, obj):
        return billing.money(obj.user.balance)


# ------------------------------------------------------------------ yangilik yuborish


class BroadcastForm(forms.ModelForm):
    audience = forms.ChoiceField(
        label="Kimga", choices=Broadcast.AUDIENCES, widget=forms.RadioSelect,
        help_text="Avval «Sinov»ni tanlab, xabar qanday ko‘rinishini tekshirib olish mumkin. "
                  "«Hammaga» tanlansa, saqlash bosilishi bilan yuboriladi — qaytarib bo‘lmaydi.")

    class Meta:
        model = Broadcast
        fields = ("text", "button", "audience")
        widgets = {"text": forms.Textarea(attrs={"rows": 12, "cols": 80})}
        help_texts = {
            "text": "Oddiy matn (emoji mumkin). Foydalanuvchiga aynan shu ko‘rinishda boradi. "
                    "Rasm/video biriktirilsa, matnsiz ham yuborish mumkin.",
            "button": "Ixtiyoriy. Tanlansa, xabarning eng tagida shu tugma turadi va bosilganda botdagi o‘sha menyu ochiladi.",
        }

    def clean(self):
        data = super().clean()
        if data.get("button") and not (data.get("text") or "").strip():
            self.add_error("text", "Tugma tanlangan bo‘lsa, matn ham yozilishi kerak.")
        return data


class BroadcastMediaFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        files = [f.cleaned_data["file"] for f in self.forms
                 if getattr(f, "cleaned_data", None) and f.cleaned_data.get("file") and not f.cleaned_data.get("DELETE")]
        for f in files:
            kind = broadcast.media_kind(f.name)
            if kind is None:
                raise forms.ValidationError(f"«{f.name}»: faqat rasm (jpg, png, webp) yoki video (mp4, mov) yuborish mumkin.")
            limit = broadcast.MAX_PHOTO_BYTES if kind == BroadcastMedia.PHOTO else broadcast.MAX_VIDEO_BYTES
            if f.size > limit:
                raise forms.ValidationError(f"«{f.name}» juda katta: {'rasm' if kind == BroadcastMedia.PHOTO else 'video'} "
                                            f"{limit // (1024 * 1024)} MB dan oshmasligi kerak.")
        if len(files) > broadcast.MAX_MEDIA:
            raise forms.ValidationError(f"Ko‘pi bilan {broadcast.MAX_MEDIA} ta rasm/video biriktirish mumkin.")
        if not files and not (self.instance.text or "").strip():
            raise forms.ValidationError("Xabar matnini yozing yoki kamida bitta rasm/video biriktiring.")


class BroadcastMediaInline(admin.TabularInline):
    model = BroadcastMedia
    formset = BroadcastMediaFormSet
    fields = ("file",)
    extra = 3
    max_num = 10

    def has_change_permission(self, request, obj=None):
        return obj is None  # yuborilgandan keyin o'zgartirilmaydi

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request, obj=None):
        return obj is None

    def get_extra(self, request, obj=None, **kwargs):
        return 3 if obj is None else 0


@admin.register(Broadcast)
class BroadcastAdmin(admin.ModelAdmin):
    """Yangilik yozib, bot orqali foydalanuvchilarga yuborish. "Qo'shish" → matn (va/yoki rasm, video) →
    tugma (ixtiyoriy) → kimga → Saqlash."""
    form = BroadcastForm
    inlines = [BroadcastMediaInline]
    list_display = ("short", "media_count", "button", "audience", "status", "progress", "created_at", "finished_at")
    list_filter = ("status", "audience")
    actions = ["send_to_all", "resume"]

    def get_fields(self, request, obj=None):
        if obj is None:
            return ("text", "button", "audience")
        return ("text", "button", "audience", "status", "progress", "created_at", "finished_at")

    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else ("status", "progress", "created_at", "finished_at")

    def has_change_permission(self, request, obj=None):
        return False  # yuborilgan xabarni o'zgartirib bo'lmaydi (faqat ko'rish)

    @admin.display(description="Xabar")
    def short(self, obj):
        return obj.text[:70] or "(matnsiz)"

    @admin.display(description="Rasm/video")
    def media_count(self, obj):
        return obj.media.count() or "—"

    @admin.display(description="Yetib bordi")
    def progress(self, obj):
        note = " — to‘xtab qolgan, «Davom ettirish»ni bosing" if broadcast.is_stalled(obj) else ""
        return f"{obj.sent} / {obj.total} (yetib bormadi: {obj.failed}){note}"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        count = broadcast.recipients(obj).count()
        # rasm/videolar (inline) shu so'rov ichida keyinroq saqlanadi; yuborish hammasi saqlangach boshlanadi
        transaction.on_commit(lambda: broadcast.start(obj.pk))
        messages.success(request, f"Yangilik {count} kishiga yuborilmoqda. Holatini shu ro‘yxatda ko‘rasiz "
                                  "(sahifani yangilang).")

    def save_formset(self, request, form, formset, change):
        for item in formset.save(commit=False):
            if isinstance(item, BroadcastMedia):
                item.kind = broadcast.media_kind(item.file.name) or BroadcastMedia.PHOTO
            item.save()
        formset.save_m2m()

    @admin.action(description="Shu xabarni HAMMAGA yuborish (sinovdan keyin)")
    def send_to_all(self, request, queryset):
        if queryset.count() != 1:
            return self.message_user(request, "Bitta yangilikni tanlang.", messages.ERROR)
        src = queryset.get()
        copy = Broadcast.objects.create(text=src.text, button=src.button, audience=Broadcast.ALL)
        for m in src.media.all():  # fayl va Telegram identifikatori bilan birga (qayta yuklanmaydi)
            BroadcastMedia.objects.create(broadcast=copy, file=m.file.name, kind=m.kind, file_id=m.file_id)
        transaction.on_commit(lambda: broadcast.start(copy.pk))
        self.message_user(request, f"Yangilik {broadcast.recipients(copy).count()} kishiga yuborilmoqda.")

    @admin.action(description="To‘xtab qolgan yuborishni davom ettirish")
    def resume(self, request, queryset):
        stalled = [b for b in queryset if broadcast.is_stalled(b)]
        for b in stalled:
            broadcast.start(b.pk)
        self.message_user(request, f"{len(stalled)} ta yuborish davom ettirildi." if stalled
                          else "Tanlanganlar orasida to‘xtab qolgan yuborish yo‘q.")


# ------------------------------------------------------------------ hozir onlayn

_each_context = admin.site.each_context


def _each_context_with_online(request):
    """Admin panelning har bir sahifasi tepasida: ilovani hozir ochib turganlar soni (faqat kirgan xodimlarga)."""
    context = _each_context(request)
    if request.user.is_active and request.user.is_staff:
        context["site_header"] = f"{admin.site.site_header} · 🟢 Hozir onlayn: {presence.online_count()}"
    return context


admin.site.each_context = _each_context_with_online
