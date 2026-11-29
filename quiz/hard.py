"""Qiyin savollar: oylik ("tushgan testlar") to'plamlarida eng qiyin savollar alohida belgilanadi
va shu to'plamlardan tuzilgan har bir testning ma'lum ulushi (HARD_PERCENT) ulardan olinadi.

Qiyinlik bahosi:
  - savol qancha uzun bo'lsa (matni + variantlari), shuncha qiyin;
  - to'g'ri javob eng uzun variant bo'lmasa — yana qiyinroq ("eng uzunini belgilash" usuli ish bermaydi).
Har bir to'plamda bahosi eng yuqori bo'lgan HARD_PERCENT foiz savol "qiyin" deb belgilanadi.
Belgini admin paneldan (Savollar → "Qiyin savol") qo'lda o'zgartirish mumkin.
"""
import random

from .models import Module, Question, Topic

HARD_PERCENT = 20        # testdagi (va to'plamdagi) qiyin savollar ulushi, %
NOT_LONGEST_BONUS = 1.3  # to'g'ri javob eng uzun variant bo'lmasa, baho shuncha marta oshadi


def difficulty(q):
    options = q.options
    score = len(q.text) + sum(len(o) for o in options)
    if any(len(o) > len(q.correct) for o in options[1:]):
        score *= NOT_LONGEST_BONUS
    return score


def exam_topics():
    return Topic.objects.filter(is_active=True, module__display=Module.BUTTONS)


def mark_topic(topic, percent=HARD_PERCENT):
    """To'plamdagi eng qiyin `percent` foiz savolni belgilaydi (qolganlaridan belgini oladi). Qaytaradi: (qiyin, jami)."""
    questions = list(topic.questions.filter(is_active=True))
    k = round(len(questions) * percent / 100)
    ranked = sorted(questions, key=lambda q: (-difficulty(q), q.id))
    hard_ids = [q.id for q in ranked[:k]]
    topic.questions.exclude(id__in=hard_ids).filter(is_hard=True).update(is_hard=False)
    Question.objects.filter(id__in=hard_ids, is_hard=False).update(is_hard=True)
    return len(hard_ids), len(questions)


def mark_missing(percent=HARD_PERCENT):
    """Hali birorta qiyin savoli belgilanmagan oylik to'plamlarni belgilaydi (qo'lda qilingan belgilarga tegmaydi)."""
    done = []
    for topic in exam_topics():
        if not topic.questions.filter(is_active=True, is_hard=True).exists():
            done.append((topic, *mark_topic(topic, percent)))
    return done


def hard_count(n):
    return round(n * HARD_PERCENT / 100)


def pick(hard_ids, normal_ids, n):
    """n ta savol: HARD_PERCENT foizi qiyinlardan, qolgani oddiylardan (yetmasa — bir-birining hisobidan to'ldiriladi)."""
    hard_ids, normal_ids = list(hard_ids), list(normal_ids)
    random.shuffle(hard_ids)
    random.shuffle(normal_ids)
    k = min(len(hard_ids), hard_count(n))
    rest = normal_ids[:max(n - k, 0)]
    k = min(len(hard_ids), n - len(rest))
    ids = hard_ids[:k] + rest
    random.shuffle(ids)
    return ids
