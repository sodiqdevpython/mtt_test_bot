"""Oylik ("tushgan testlar") to'plamlaridagi qiyin savollarni belgilaydi.

    python manage.py mark_hard            (faqat hali belgilanmagan to'plamlar)
    python manage.py mark_hard --reset    (hammasini qaytadan hisoblaydi — qo'lda qilingan belgilar o'chadi)

Qoidasi: quiz/hard.py
"""
from django.core.management.base import BaseCommand

from quiz import hard


class Command(BaseCommand):
    help = "Oylik to'plamlardagi qiyin savollarni belgilaydi (eng uzun va to'g'ri javobi eng uzun bo'lmagan savollar)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Barcha oylik to'plamlarni qaytadan belgilash")
        parser.add_argument("--percent", type=int, default=hard.HARD_PERCENT, help="Qiyin savollar ulushi, %%")

    def handle(self, reset, percent, **opts):
        if reset:
            done = [(t, *hard.mark_topic(t, percent)) for t in hard.exam_topics()]
        else:
            done = hard.mark_missing(percent)
        for topic, n_hard, total in done:
            self.stdout.write(f"{topic.code:>5}  {n_hard:>3} / {total:<4} qiyin  {topic.title}")
        if not done:
            self.stdout.write("Barcha oylik to'plamlar allaqachon belgilangan (qaytadan hisoblash: --reset).")
