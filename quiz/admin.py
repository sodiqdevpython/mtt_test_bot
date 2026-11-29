from django.contrib import admin, messages
from django.urls import reverse
from django.db.models import Count, Q
from django.utils.html import format_html

from . import billing
from .models import (BillingSettings, Card, Module, Payment, Question, QuestionExplanation, QuizSession,
                     SessionQuestion, TelegramUser, Topic)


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


@admin.register(TelegramUser)
class TelegramUserAdmin(admin.ModelAdmin):
    list_display = ("full_name", "username_link", "tg_id", "balance_col", "free_left", "paid_total",
                    "answered", "accuracy", "last_seen", "is_admin", "is_blocked")
    list_filter = ("is_admin", "unlimited", "is_blocked", "created_at", "last_seen")
    search_fields = ("first_name", "last_name", "username", "tg_id")
    readonly_fields = ("tg_id", "first_name", "last_name", "username", "language_code",
                       "created_at", "last_seen")
    fieldsets = (
        (None, {"fields": readonly_fields}),
        ("Hisob", {"fields": ("balance", "free_left", "unlimited")}),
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
    list_display = ("user", "title_col", "mode", "progress", "percent_col", "started_at", "finished_at")
    list_filter = ("mode", "is_mixed", "topic__module", "started_at")
    search_fields = ("user__first_name", "user__last_name", "user__username", "user__tg_id")
    list_select_related = ("user", "topic")
    readonly_fields = ("user", "topic", "is_mixed", "mode", "total", "position", "correct_count",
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
    list_display = ("short_text", "topic", "has_explanation", "is_active")
    list_filter = ("is_active", HasExplanationFilter, "topic__module", "topic")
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
    fields = ("user", "preview", "note", "status", "amount", "reject_reason", "reviewed_by", "reviewed_at", "created_at")

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        base = ("user", "preview", "note", "reviewed_by", "reviewed_at", "created_at")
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
