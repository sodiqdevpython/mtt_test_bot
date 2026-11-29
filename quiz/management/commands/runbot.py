"""Telegram botni ishga tushiradi (long polling).

    python manage.py runbot

Bot /start ga Web App tugmasi bilan javob beradi, chek rasmlarini qabul qilib adminlarga yuboradi va
adminlarning "Tasdiqlash" / "Rad etish" tugmalarini qayta ishlaydi (mantiq: quiz/bot.py).
.env faylida BOT_TOKEN va WEBAPP_URL (https://...) bo'lishi shart.
"""
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from quiz import bot, tg


class Command(BaseCommand):
    help = "Telegram botni ishga tushiradi (long polling)."

    def handle(self, **opts):
        if not settings.BOT_TOKEN:
            raise CommandError(".env faylida BOT_TOKEN yo'q")
        url = settings.WEBAPP_URL
        if not url.startswith("https://"):
            raise CommandError(".env faylida WEBAPP_URL yo'q yoki https:// bilan boshlanmaydi "
                               "(Telegram Web App faqat HTTPS manzilda ochiladi)")

        while True:  # tarmoq vaqtincha uzilsa bot yiqilmasin — qayta urinamiz
            try:
                me = tg.api("getMe")
                tg.api("setMyCommands", commands=bot.COMMANDS)
                tg.api("setChatMenuButton",
                       menu_button={"type": "web_app", "text": "Testlar", "web_app": {"url": url}})
                tg.api("deleteWebhook")
                # bot profilidagi tanishtiruv matni (muhim emas — xato bo'lsa bot baribir ishlaydi)
                tg.safe("setMyDescription", description=bot.bot_description())
                tg.safe("setMyShortDescription", short_description=bot.SHORT_DESCRIPTION)
                break
            except tg.TgError as e:
                self.stderr.write(f"! Telegram bilan aloqa yo'q, 5 soniyadan keyin qayta urinaman: {e}")
                time.sleep(5)
        self.stdout.write(self.style.SUCCESS(f"@{me['username']} ishlayapti. Web App: {url}  (to'xtatish: Ctrl+C)"))

        offset = None
        while True:
            try:
                updates = tg.api("getUpdates", http_timeout=40, offset=offset, timeout=30,
                                 allowed_updates=["message", "callback_query"])
            except tg.TgError as e:
                self.stderr.write(f"! {e}")
                time.sleep(3)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                try:
                    bot.handle_update(u, url)
                except Exception as e:  # bitta xabardagi xato botni to'xtatmasin
                    self.stderr.write(f"! {type(e).__name__}: {e}")
