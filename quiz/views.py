import random
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_exempt
from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from . import billing, hard, presence, promo, track
from .models import (BillingSettings, Module, Payment, Question, QuestionExplanation, QuizSession,
                     SessionQuestion, Topic, TopupVisit)
from .serializers import AnswerSerializer, StartSessionSerializer

STATIC_DIR = Path(__file__).resolve().parent / "static" / "quiz"


@xframe_options_exempt  # Telegram Web (brauzer) ilovani iframe ichida ochadi
def index(request):
    version = max(int(p.stat().st_mtime) for p in STATIC_DIR.iterdir())
    return render(request, "quiz/index.html", {"v": version})


# ------------------------------------------------------------------ yordamchilar


def first_unanswered(s):
    return s.items.filter(answered=False).order_by("index").values_list("index", flat=True).first()


def is_paid_topic(topic):
    """Pullik faqat oylik ("tushgan testlar") to'plamlari; mavzular bo'yicha savollar hamma uchun bepul."""
    return topic is not None and topic.module.display == Module.BUTTONS


def is_paid_session(s):
    """Test pullikmi: oylik to'plam yoki oylar aralashi (label faqat shunda qo'yiladi)."""
    return bool(s.label) if s.is_mixed or s.topic_id is None else is_paid_topic(s.topic)


def session_payload(s):
    """position — javob berilgan savollar soni; current — javob berilmagan birinchi savol."""
    return {"id": s.id, "mode": s.mode, "total": s.total, "position": s.position,
            "title": s.title, "topic": None if s.is_mixed else s.topic_id, "mixed": s.is_mixed,
            "paid": is_paid_session(s),
            "done": s.is_complete, "closed": s.finished_at is not None,
            "current": None if s.is_complete else first_unanswered(s)}


def topic_label(topic):
    """Aralash testda savol qaysi mavzudan ekani (kod faqat ma'ruza mavzularida ko'rsatiladi)."""
    display = topic.module.display
    if display == Module.MENU:
        return f"{topic.module.title} — {topic.title}"
    if display == Module.BUTTONS:
        return topic.title
    return f"{topic.code}. {topic.title}"


def explanation_of(q):
    try:
        return q.explanation.text
    except QuestionExplanation.DoesNotExist:
        return ""


def question_payload(s, index=None):
    """Bitta savol holati (index berilmasa — javob berilmagan birinchi savol).

    To'g'ri javob o'rni va izoh brauzerga FAQAT savolga javob berib bo'lingandan keyin yuboriladi.
    """
    if index is None:
        index = first_unanswered(s)
        if index is None:
            return None
    item = (s.items.select_related("question__topic__module", "question__explanation")
            .filter(index=index).first())
    if item is None:
        return None
    q = item.question
    opts = q.options
    data = {
        "index": item.index,
        "text": q.text,
        "options": [opts[int(c)] for c in item.order],
        "tried": [int(c) for c in item.tried],
        "topic": topic_label(q.topic) if s.is_mixed else "",
        "answered": item.answered,
    }
    if item.answered:
        data["correct_position"] = item.order.index("0")
        data["explanation"] = explanation_of(q)
    return data


def open_question(s, index, user):
    """Savol foydalanuvchiga ko'rsatilishidan oldin chaqiriladi: birinchi marta ko'rilayotgan bo'lsa, haq olinadi.

    Haq savolni KO'RGANLIK uchun olinadi (javob berish shart emas) — aks holda savollarni bepul varaqlab
    chiqish mumkin bo'lardi. Qaytaradi: True — ko'rsatish mumkin; False — mablag' yetmaydi yoki test yopilgan.
    """
    with transaction.atomic():
        item = (SessionQuestion.objects.select_for_update().select_related("question__topic__module")
                .filter(session=s, index=index).first())
        if item is None or item.cost is not None:
            return True  # yo'q savol (404 ni chaqiruvchi qaytaradi) yoki haqi allaqachon olingan
        if s.finished_at:
            return False  # yopilgan testning ko'rilmagan savollari ochilmaydi
        if not is_paid_topic(item.question.topic):
            cost = 0  # mavzu savoli — bepul (bepul savollar hisobidan ham yechilmaydi)
        else:
            cost = billing.charge_question(user.pk)
        if cost is None:
            return False
        item.cost = cost
        item.save(update_fields=["cost"])
    return True


def payment_required(user):
    track.topup(user, TopupVisit.NO_MONEY)
    user.refresh_from_db()
    return Response({"code": "payment_required", "detail": "Hisobingizda mablag‘ yetarli emas.",
                     "account": billing.account_payload(user)}, status=402)


def exam_mix_title():
    """Tushgan testlar aralashining nomi: to'plam nomlarining birinchi so'zlaridan ("Sentabr–Oktabr aralash")."""
    titles = list(Topic.objects.filter(is_active=True, module__display=Module.BUTTONS)
                  .order_by("module__number", "order").values_list("title", flat=True))
    months = [t.split()[0] for t in titles if t.split()]
    if len(months) >= 2 and len(set(months)) == len(months):
        return "–".join(months) + " aralash"
    return "Tushgan testlar aralash"


def pick_mixed(n, exam_only=False):
    """Barcha mavzulardan (yoki faqat tushgan testlardan) imkon qadar teng taqsimlab n ta savol tanlaydi.

    Bir xil savol bir nechta to'plamda bo'lishi mumkin (masalan, "Nozima" qismlari boshqa to'plamlarni
    takrorlaydi) — aralash testga har bir savol matni faqat bir marta tushadi.
    """
    # Oylar aralashida savollar ikki guruhga ajraladi: qiyin va oddiy (testning HARD_PERCENT foizi qiyinlardan)
    groups, seen = {True: defaultdict(list), False: defaultdict(list)}, set()
    pool = Question.objects.filter(is_active=True, topic__is_active=True)
    if exam_only:
        pool = pool.filter(topic__module__display=Module.BUTTONS)
    else:  # umumiy aralash test — faqat (bepul) mavzu savollaridan; oylik savollar unga tushmaydi
        pool = pool.exclude(topic__module__display=Module.BUTTONS)
    rows = (pool.order_by("topic__module__number", "topic__order", "id")
            .values_list("id", "topic_id", "text", "is_hard"))
    for qid, tid, text, is_hard in rows:
        key = "".join(ch for ch in text.lower() if ch.isalnum())
        if key in seen:
            continue
        seen.add(key)
        groups[bool(is_hard and exam_only)][tid].append(qid)

    def draw(by_topic, k):
        """Mavzular bo'yicha imkon qadar teng taqsimlab k ta savol oladi (olinganlar ro'yxatdan chiqariladi)."""
        for ids in by_topic.values():
            random.shuffle(ids)
        topics, out = [t for t in by_topic if by_topic[t]], []
        while len(out) < k and topics:
            random.shuffle(topics)
            for t in list(topics):
                if len(out) >= k:
                    break
                out.append(by_topic[t].pop())
                if not by_topic[t]:
                    topics.remove(t)
        return out

    chosen = draw(groups[True], hard.hard_count(n)) if exam_only else []
    chosen += draw(groups[False], n - len(chosen))
    chosen += draw(groups[True], n - len(chosen))  # oddiy savollar yetmasa — qolgan qiyinlardan to'ldiriladi
    random.shuffle(chosen)
    return chosen


def random_order(n=4):
    order = list("0123"[:n])
    random.shuffle(order)
    return "".join(order)


# ------------------------------------------------------------------ API


@api_view(["GET"])
def home(request):
    user = request.user
    topics = (Topic.objects.filter(is_active=True).select_related("module")
              .annotate(n=Count("questions", filter=Q(questions__is_active=True)))
              .filter(n__gt=0).order_by("module__number", "order"))

    best = {}
    done = QuizSession.objects.filter(user=user, is_mixed=False, topic__isnull=False, total__gt=0,
                                      position=F("total")).values_list("topic_id", "correct_count", "total")
    for tid, correct, total in done:
        best[tid] = max(best.get(tid, 0), round(100 * correct / total))

    modules, exam, menus, total = [], None, {}, 0
    for t in topics:
        item = {"id": t.id, "code": t.code, "title": t.title, "count": t.n, "best": best.get(t.id)}
        total += t.n
        if t.module.display == Module.BUTTONS:  # "Tushgan testlar" — har bir to'plam alohida tugma
            if exam is None:
                exam = {"title": t.module.title, "count": 0, "topics": []}
            exam["topics"].append({**item, "exam": True})
            exam["count"] += t.n
            continue
        if t.module.display == Module.MENU:  # bitta tugma ("Nozima"), ichida qismlar
            group = menus.setdefault(t.module.number, {"title": t.module.title, "count": 0, "topics": []})
            group["topics"].append({**item, "group": t.module.title})
            group["count"] += t.n
            continue
        if not modules or modules[-1]["number"] != t.module.number:
            modules.append({"number": t.module.number, "title": t.module.title, "topics": []})
        modules[-1]["topics"].append(item)

    # tugallanmagan test: savol ko'rilgan (haqi olingan) bo'lsa, javob berilmagan bo'lsa ham davom ettirish mumkin
    active = (QuizSession.objects.filter(user=user, finished_at__isnull=True)
              .select_related("topic__module").order_by("-started_at").first())
    return Response({
        "user": {"name": user.first_name or str(user)},
        "modules": modules,
        "exam": exam,
        "menus": list(menus.values()),
        "exam_mix": ({"title": exam_mix_title(), "count": exam["count"]}
                     if exam and len(exam["topics"]) > 1 else None),
        "account": billing.account_payload(user),
        "online": presence.online_count() if user.is_admin else None,  # faqat to'lov adminlariga ko'rinadi
        "total": total,
        "mixed_total": total - (exam["count"] if exam else 0),  # "Aralash test" faqat (bepul) mavzu savollaridan
        "resume": session_payload(active) if active else None,
    })


@api_view(["GET"])
def ping(request):
    """Ilova ochiq turganda vaqti-vaqti bilan chaqiriladi: foydalanuvchi "onlayn" deb belgilanadi (auth ichida).
    To'lov adminlariga hozir onlayn bo'lganlar soni qaytariladi."""
    return Response({"online": presence.online_count()} if request.user.is_admin else {})


@api_view(["POST"])
def start_session(request):
    ser = StartSessionSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    topic = ser.validated_data.get("topic")
    mode = ser.validated_data["mode"]
    count = ser.validated_data.get("count")

    if topic:
        rows = list(topic.questions.filter(is_active=True).values_list("id", "is_hard"))
        if topic.module.display == Module.BUTTONS:  # oylik to'plam: testning 20% qismi qiyin savollardan
            ids = hard.pick([i for i, h in rows if h], [i for i, h in rows if not h], count or len(rows))
        else:
            ids = [i for i, _ in rows]
            random.shuffle(ids)
            if count:
                ids = ids[:count]
    else:
        exam_only = ser.validated_data.get("pool") == "exam"
        ids = pick_mixed(count or 30, exam_only=exam_only)
    if not ids:
        return Response({"detail": "Savollar topilmadi."}, status=400)
    paid = is_paid_topic(topic) if topic else exam_only
    if paid and not billing.account_payload(request.user)["can_answer"]:  # birinchi savolni ko'rsatishga ham mablag' yo'q
        return payment_required(request.user)

    with transaction.atomic():
        # Bir vaqtda faqat bitta tugallanmagan test bo'ladi
        old = QuizSession.objects.filter(user=request.user, finished_at__isnull=True)
        old.filter(position=0).exclude(items__cost__gt=0).delete()  # pul yechilgan testlar hisobot uchun saqlanadi
        old.update(finished_at=timezone.now())
        label = exam_mix_title() if topic is None and ser.validated_data.get("pool") == "exam" else ""
        s = QuizSession.objects.create(user=request.user, topic=topic, is_mixed=topic is None, label=label,
                                       mode=mode, total=len(ids))
        three = set(Question.objects.filter(id__in=ids, wrong3="").values_list("id", flat=True))
        SessionQuestion.objects.bulk_create(
            SessionQuestion(session=s, question_id=qid, index=i, order=random_order(3 if qid in three else 4))
            for i, qid in enumerate(ids))
        open_question(s, 0, request.user)  # birinchi savol darhol ko'rsatiladi — haqi shu yerda olinadi
    request.user.refresh_from_db()
    return Response({"session": session_payload(s), "question": question_payload(s),
                     "account": billing.account_payload(request.user)}, status=201)


@api_view(["GET"])
def session_detail(request, pk):
    s = get_object_or_404(QuizSession.objects.select_related("topic__module"), pk=pk, user=request.user)
    current = None if s.is_complete else first_unanswered(s)
    if current is not None and not s.finished_at and not open_question(s, current, request.user):
        return payment_required(request.user)
    request.user.refresh_from_db()
    return Response({"session": session_payload(s), "question": question_payload(s),
                     "account": billing.account_payload(request.user)})


@api_view(["GET"])
def question(request, pk, index):
    """Istalgan savolni ko'rish — oldingi/keyingi savolga o'tish uchun."""
    s = get_object_or_404(QuizSession.objects.select_related("topic__module"), pk=pk, user=request.user)
    if not s.items.filter(index=index).exists():
        return Response({"detail": "Savol topilmadi."}, status=404)
    if not open_question(s, index, request.user):
        if s.finished_at:
            return Response({"detail": "Bu test yopilgan."}, status=400)
        return payment_required(request.user)
    request.user.refresh_from_db()
    return Response({"session": session_payload(s), "question": question_payload(s, index),
                     "account": billing.account_payload(request.user)})


@api_view(["POST"])
def answer(request, pk):
    ser = AnswerSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    index, position = ser.validated_data["index"], ser.validated_data["position"]

    with transaction.atomic():
        s = get_object_or_404(QuizSession.objects.select_for_update().select_related("topic__module"),
                              pk=pk, user=request.user)
        item = s.items.select_related("question").filter(index=index).first()
        if item is None:
            return Response({"detail": "Savol topilmadi."}, status=404)
        if item.answered or s.finished_at:
            # Bu savolga allaqachon javob berilgan yoki test yopilgan — joriy holatni qaytaramiz
            return Response({"stale": True, "session": session_payload(s),
                             "question": question_payload(s, index)})

        if position >= len(item.order):
            return Response({"detail": "Bunday variant yo‘q."}, status=400)

        if item.cost is None:  # odatda haq savol ko'rsatilganda olingan bo'ladi; bu — eski testlar uchun zaxira
            cost = billing.charge_question(request.user.pk) if is_paid_topic(item.question.topic) else 0
            if cost is None:
                request.user.refresh_from_db()
                return Response({"code": "payment_required",
                                 "detail": "Hisobingizda mablag‘ yetarli emas.",
                                 "account": billing.account_payload(request.user)}, status=402)
            item.cost = cost
        is_correct = item.order[position] == "0"
        resolved = False

        if s.mode == QuizSession.STRICT:  # mashq: to'g'ri topilmaguncha savol ochiq qoladi
            if is_correct:
                item.first_try_correct = item.tried == ""
                resolved = True
            elif str(position) not in item.tried:
                item.tried += str(position)
        else:  # imtihon: bitta urinish
            item.first_try_correct = is_correct
            resolved = True
            if not is_correct:
                item.tried = str(position)

        if resolved:
            item.answered = True
            item.answered_at = timezone.now()
            s.position += 1
            if item.first_try_correct:
                s.correct_count += 1
            if s.is_complete:
                s.finished_at = timezone.now()
            s.save(update_fields=["position", "correct_count", "finished_at"])
        item.save(update_fields=["tried", "answered", "first_try_correct", "answered_at", "cost"])
        if resolved and s.is_complete:  # test tugadi — yaxshi natija uchun pulning bir qismi qaytariladi
            billing.grant_bonus(s)

    request.user.refresh_from_db()
    return Response({
        "correct": is_correct,
        "resolved": resolved,
        "account": billing.account_payload(request.user),
        "session": session_payload(s),
        # yangilangan holat: javob berilgan bo'lsa to'g'ri javob o'rni va izoh bilan
        "question": question_payload(s, index),
    })


@api_view(["GET"])
def result(request, pk):
    s = get_object_or_404(QuizSession.objects.select_related("topic__module"), pk=pk, user=request.user)
    missed = (s.items.filter(answered=True, first_try_correct=False)
              .select_related("question__explanation"))
    return Response({
        "session": session_payload(s),
        "answered": s.position,
        "correct": s.correct_count,
        "wrong": s.position - s.correct_count,
        "percent": s.percent,
        "mistakes": [{"text": i.question.text, "correct": i.question.correct,
                      "explanation": explanation_of(i.question)} for i in missed],
        # shu testga sarflangan pul va (natija yaxshi bo'lsa) hisobga qaytarilgan bonus
        "spent": billing.session_spent(s),
        "bonus": s.bonus or 0,
        "account": billing.account_payload(request.user),
    })


# ------------------------------------------------------------------ natijalar

def period_start(period):
    """Davr boshi (Toshkent vaqti bilan): bugun 00:00, shu hafta dushanbasi, shu oyning 1-kuni."""
    now = timezone.localtime()
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "day":
        return day
    if period == "week":
        return day - timedelta(days=day.weekday())
    if period == "month":
        return day.replace(day=1)
    return None


@api_view(["GET"])
def my_stats(request):
    """Foydalanuvchining o'z natijalari: umumiy ko'rsatkichlar va oxirgi testlar."""
    user = request.user
    mine = SessionQuestion.objects.filter(session__user=user, answered=True)
    correct = Count("id", filter=Q(first_try_correct=True))

    def summary(start):
        a = (mine.filter(answered_at__gte=start) if start else mine).aggregate(answered=Count("id"), correct=correct)
        a["percent"] = round(100 * a["correct"] / a["answered"]) if a["answered"] else 0
        return a

    sessions = QuizSession.objects.filter(user=user, position__gt=0)
    recent = sessions.select_related("topic__module").order_by("-started_at")[:20]
    return Response({
        "name": user.display_name,
        "today": summary(period_start("day")),
        "week": summary(period_start("week")),
        "month": summary(period_start("month")),
        "all": summary(None),
        "tests": sessions.count(),
        "recent": [{
            "id": s.id, "title": s.title, "mode": s.mode, "answered": s.position, "total": s.total,
            "correct": s.correct_count, "percent": s.percent, "done": s.is_complete,
            "active": s.finished_at is None,
            "date": timezone.localtime(s.finished_at or s.started_at).isoformat(),
        } for s in recent],
    })


# ------------------------------------------------------------------ hisob va to'lovlar


def payment_payload(p):
    return {"id": p.id, "status": p.status, "amount": p.amount, "reason": p.reject_reason,
            "date": timezone.localtime(p.created_at).isoformat()}


@api_view(["GET"])
def account(request):
    """Hisob holati, to'lov kartalari va foydalanuvchining oxirgi cheklari."""
    user = request.user
    # kim hisobni to'ldirishga kirganini yozib boramiz (?from=tab|paywall; refresh — chek yuborilgandan keyingi yangilash)
    came_from = request.query_params.get("from", "tab")
    if came_from != "refresh":
        track.topup(user, TopupVisit.WEB_PAYWALL if came_from == "paywall" else TopupVisit.WEB_TAB)
    spent = (SessionQuestion.objects.filter(session__user=user, cost__gt=0)
             .aggregate(n=Count("id"), total=Sum("cost")))
    return Response({
        "account": billing.account_payload(user),
        "note": BillingSettings.get().note,
        "cards": billing.cards_payload(),
        "payments": [payment_payload(p) for p in user.payments.all()[:15]],
        "spent": {"questions": spent["n"] or 0, "total": spent["total"] or 0},
        "bonus_total": QuizSession.objects.filter(user=user).aggregate(t=Sum("bonus"))["t"] or 0,
        "promo": promo.payload(user),
    })


@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser])
def create_payment(request):
    """Chek rasmini qabul qiladi va adminlarga tasdiqlash uchun yuboradi."""
    f = request.FILES.get("receipt")
    if f is None:
        return Response({"detail": "Chek rasmini tanlang."}, status=400)
    if f.size > billing.MAX_RECEIPT_BYTES:
        return Response({"detail": "Rasm hajmi 8 MB dan oshmasligi kerak."}, status=400)
    try:
        payment = billing.create_payment(request.user, f.read(), note=request.data.get("note", ""))
    except billing.ReceiptError as e:
        return Response({"detail": str(e)}, status=400)
    return Response({"payment": payment_payload(payment)}, status=201)


@api_view(["POST", "DELETE"])
def promo_code(request):
    """Do'stining promokodini kiritish (POST {code}) yoki olib tashlash (POST {clear: true} / DELETE)."""
    if request.method == "DELETE" or request.data.get("clear"):
        billing.clear_promo(request.user)
    else:
        try:
            billing.apply_promo(request.user, str(request.data.get("code", "")))
        except promo.PromoError as e:
            return Response({"detail": str(e)}, status=400)
    request.user.refresh_from_db()
    return Response({"promo": promo.payload(request.user)})


@staff_member_required
def receipt_image(request, pk):
    """Chek rasmi — faqat Django admin'ga kirgan xodimlar uchun (ochiq havola emas)."""
    payment = get_object_or_404(Payment, pk=pk)
    try:
        return FileResponse(payment.receipt.open("rb"), content_type="image/jpeg")
    except FileNotFoundError:
        raise Http404("Rasm topilmadi")
