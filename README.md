# Pullik test bot (Telegram Web App)

Telegram bot ichida ochiladigan test ilovasi: oylik «tushgan testlar», oylar aralashi, mavzular bo‘yicha testlar.
Har bir javob berilgan savol pullik; foydalanuvchi hisobini karta orqali to‘ldiradi, chekni adminlar tasdiqlaydi.
Backend — Django + Django REST Framework, baza — SQLite.

## Hisob-kitob qoidalari

- **Mavzular bo‘yicha testlar va «Aralash test» — hamma uchun bepul.** Pullik faqat oylik («imtihonda tushgan») to‘plamlar va oylar aralashi. Quyidagi narx, bepul savollar va bonus qoidalari faqat ularga tegishli. «Aralash test»ga oylik savollar tushmaydi.
- **1 ta savol — 500 so‘m.** Pul savol foydalanuvchiga **birinchi marta ko‘rsatilganda** yechiladi — javob berish shart emas (aks holda savollarni bepul varaqlab chiqish mumkin bo‘lardi). Ko‘rilgan savolga qaytish, unga javob berish va «Mashq» rejimidagi qayta urinishlar — qo‘shimcha haqsiz. Savollar oldindan yuklab qo‘yilmaydi.
- **Yangi foydalanuvchiga 3 ta savol bepul.**
- Bepul savollar tugab, balans yetmasa — keyingi savol ko‘rsatilmaydi (yangi test ham boshlanmaydi) va «Hisobni to‘ldirish» oynasi chiqadi.
- Savol matnini ilovada belgilab nusxalab bo‘lmaydi. Skrinshotni to‘liq taqiqlab bo‘lmaydi — Telegram Web App'larga bunday imkoniyat bermaydi.
- Narx va bepul savollar soni admin panelda o‘zgartiriladi: **Hisob-kitob sozlamalari**.
  (Bepul savollar soni faqat yangi qo‘shiladigan foydalanuvchilarga ta’sir qiladi.)

## Bonus: yaxshi natija uchun pul qaytadi

Test oxirigacha ishlanib, natija **80% va undan yuqori** bo‘lsa, shu testga sarflangan pulning **20% qismi** avtomatik foydalanuvchi hisobiga qaytariladi va natija sahifasida «Siz … so‘m ishlab oldingiz!» deb ko‘rsatiladi.

- Faqat pullik savollar hisobga olinadi (bepul savollarga bonus yo‘q); bitta testga bonus bir marta beriladi.
- «Mashq» rejimida natija birinchi urinishdagi to‘g‘ri javoblar bo‘yicha hisoblanadi.
- Sozlamalar admin panelda, **Narx sozlamalari**: qaytariladigan ulush (0 — o‘chirilgan), eng kam natija, testdagi eng kam savollar soni (masalan 10 qo‘yilsa, kichik testlarga bonus berilmaydi).
- Berilgan bonuslar **Test urinishlari** ro‘yxatidagi «Bonus» ustunida ko‘rinadi.

## Promokod (do‘stlarni taklif qilish)

- Foydalanuvchi botdagi **«🎁 Promokod»** tugmasini bosib, o‘z telefon raqamini yuboradi (faqat Telegram tasdiqlagan o‘z kontakti qabul qilinadi). Raqamining 998 dan keyingi qismi — uning promokodi (masalan `901234567`).
- Boshqa foydalanuvchi shu promokodni kiritadi: botda («Hisobni to‘ldirish» → «Promokodim bor», yoki shunchaki raqamni yozib yuboradi) yoki ilovaning «Hisob» bo‘limida. Kod uning profilida saqlanadi.
- Shundan keyin uning **har bir tasdiqlangan to‘lovida** to‘lovchiga ham, promokod egasiga ham to‘lov summasining **30%** qismi qo‘shimcha tushadi. Masalan: 10 000 so‘m to‘lov → to‘lovchiga 13 000, promokod egasiga 3 000. Bonus faqat admin to‘lovni tasdiqlagandan keyin beriladi; ikkalasiga ham bot xabar yuboradi.
- O‘z promokodini o‘zi ishlata olmaydi. Promokod bir martalik emas — har bir to‘lovda ishlaydi.
- Adminlarga chek kelganda promokod va uning egasi ko‘rsatiladi. Foiz admin panelda: **Narx sozlamalari → Promokod: qo‘shimcha ulush** (0 — o‘chirilgan). Foydalanuvchi profilida telefon raqami, promokodi va u kiritgan promokod egasi ko‘rinadi; to‘lovda — promokod egasi va berilgan bonus.

## Hisobni to‘ldirish qanday ishlaydi

1. Foydalanuvchi ilovadagi **Hisob** bo‘limida karta raqam(lar)ini ko‘radi va pul o‘tkazadi.
2. «Chek rasmini yuborish» tugmasini bosib rasmni tanlaydi — rasm tanlanishi bilan o‘zi yuboriladi, alohida «yuborish» tugmasi yo‘q (yoki rasmni to‘g‘ridan-to‘g‘ri botga yuboradi).
3. Rasm barcha **to‘lov adminlari**ga Telegram orqali keladi: «✅ Tasdiqlash» va «❌ Rad etish» tugmalari bilan.
4. Admin «Tasdiqlash»ni bosadi → bot summani so‘raydi → admin raqam yozadi (masalan `50000`) →
   shu summa foydalanuvchi balansiga qo‘shiladi va unga xabar boradi.
5. «Rad etish» bosilsa — foydalanuvchiga xabar boradi, u chekni qaytadan yuborishi mumkin.

Bitta chekni faqat bitta admin hal qiladi; qolgan adminlardagi xabar ham «tasdiqlandi / rad etildi» deb yangilanadi.
Bitta foydalanuvchida bir vaqtda ko‘pi bilan 3 ta tekshirilmagan chek bo‘lishi mumkin.

## Admin panel (`/admin/`)

| Bo‘lim | Nima qilinadi |
|--------|---------------|
| **Kartalar** | Pul o‘tkaziladigan karta(lar): bank, raqam, egasi. Bir nechta bo‘lsa — hammasi ko‘rinadi. «Faol» belgisini olib tashlasangiz, yashiriladi. |
| **To‘lov adminlari** | Cheklarni tasdiqlaydigan odamlar — Telegram ID bo‘yicha qo‘shiladi. |
| **Foydalanuvchilar** | Balans, bepul savollar, «To‘lov admini» belgisi, «Cheksiz» (pul yechilmaydi), bloklash. |
| **To‘lovlar** | Barcha cheklar, rasmi, kim va qachon tasdiqlagani. Bu yerdan ham tasdiqlash / rad etish mumkin. |
| **Hisob-kitob sozlamalari** | Savol narxi, yangi foydalanuvchiga bepul savollar soni, qo‘shimcha ko‘rsatma matni. |

**To‘lov adminini qo‘shish:** admin panelda **To‘lov adminlari → Qo‘shish**, u yerga odamning **Telegram ID** raqami yoziladi
(bilish uchun u Telegramda `@userinfobot` ga yozsin). Bot unga darhol xabar yuborib ko‘radi:
yetib bormasa, admin panel ogohlantiradi — u odam botga kirib `/start` bosishi kerak (Telegram botga o‘zi yozmagan
odamga xabar yuborishga ruxsat bermaydi). Adminlikdan chiqarish: ro‘yxatda belgilab, «Tanlanganlarni adminlikdan chiqarish».

## Hisobni to‘ldirishga kirganlar

Kim to‘lov qilmoqchi bo‘lgani yozib boriladi: botda «Hisobni to‘ldirish» tugmasi bosilganda, ilovada «Hisob» bo‘limi ochilganda (alohida — «mablag‘ yetarli emas» oynasidagi tugmadan) va mablag‘i tugab to‘lov oynasi chiqqanda. 10 daqiqa ichidagi takroriy kirishlar bitta yozuvda sanaladi.

Admin panelda **Hisobni to‘ldirishga kirganlar**: foydalanuvchi, aloqa (username, telefon, Telegram ID), qayerdan, qachon, shundan keyin chek yuborgan-yubormagani va balansi. **«Chek yubormaganlar»** filtri — kirgan, lekin shundan keyin chek yubormaganlar (masalan, pul o‘tkazib, chekni yuborishni unutganlar).

## Yangilik yuborish

Admin panelda **Yangilik yuborish → Qo‘shish**:

1. **Matn** (ixtiyoriy, agar rasm/video bo‘lsa) — oddiy matn, emoji mumkin.
2. **Rasm va videolar** (ixtiyoriy) — 10 tagacha: rasm (jpg, png, webp; 10 MB gacha), video (mp4, mov; 20 MB gacha).
   Bitta bo‘lsa — matn uning tagida izoh bo‘lib ketadi; bir nechta bo‘lsa — albom.
3. **Xabar ostidagi tugma** (ixtiyoriy) — «Testni ochish», «Hisobni to‘ldirish», «Balansim» yoki «Promokod».
   Bosilganda botdagi o‘sha menyu ochiladi (masalan, «Hisobni to‘ldirish» — kartalar va chek yuborish ko‘rsatmasi).
4. **Kimga** — «Sinov: faqat to‘lov adminlariga» yoki «Hammaga». Saqlash bosilishi bilan yuboriladi (sekundiga ~20 ta).

Qanday ko‘rinishda boradi: matn → bitta xabar; 1 ta rasm/video → media + izoh + tugma; albom → matn qisqa va tugmasiz
bo‘lsa albom izohida, aks holda albomdan keyin alohida matnli xabar va uning ostida tugma (Telegram albomga tugma
qo‘yishga ruxsat bermaydi; izoh 1024 belgidan uzun bo‘lsa ham matn alohida ketadi). Fayl Telegramga bir marta yuklanadi,
qolganlarga qayta yuklanmaydi.

Avval «Sinov» bilan ko‘rinishini tekshirib, keyin ro‘yxatda shu yangilikni belgilab «Shu xabarni HAMMAGA yuborish» amalini
bosish mumkin. Ro‘yxatda nechta odamga yetib borgani ko‘rinadi (botni bloklaganlarga yetib bormaydi). Server qayta ishga
tushib, yuborish to‘xtab qolsa — «To‘xtab qolgan yuborishni davom ettirish» amali qolgan joyidan davom ettiradi;
yangilikni o‘chirish yuborishni to‘xtatadi.

## Pastki menyu yangilanganda

Telegramda pastki menyu (klaviatura) faqat bot xabar yuborganda almashadi, shuning uchun avval `/start` bosganlarda eski menyu qolib ketadi. Ikki yo‘l bilan yangilanadi, qayta `/start` bosish shart emas:

- **O‘zi:** foydalanuvchi botga istalgan narsa yozsa yoki eski tugmani bossa, bot javobdan keyin bir marta «Menyu yangilandi» xabari bilan yangi menyuni yuboradi (`quiz/bot.py`: `MENU_VERSION` — menyu o‘zgartirilganda oshiriladi).
- **Hammaga birdan:** **Yangilik yuborish**da tugma sifatida «⌨️ Pastki menyuni yangilash» tanlansa, xabar bilan birga hammada yangi menyu chiqadi (ilovadan boshqa hech narsa bosmaydiganlarda ham).

## Hozir onlayn

Ilova (Web App) ochiq va ko‘rinib turganda har 45 soniyada serverga belgi yuboradi; oxirgi 2 daqiqada ko‘ringanlar «onlayn» hisoblanadi (bot chatiga yozish hisobga kirmaydi). Son ko‘rinadigan joylar:

- **Admin panel** — har bir sahifaning tepasida «🟢 Hozir onlayn: N»; **Foydalanuvchilar** ro‘yxatida «Onlayn» ustuni va «Hozir onlayn» filtri (kimlar ekanini ko‘rish uchun).
- **Ilova** — faqat to‘lov adminlariga bosh sahifada «Hozir onlayn: N kishi». Oddiy foydalanuvchilarga ko‘rinmaydi.

## Botdagi menyu

Chatning pastida doim menyu turadi:

- **📝 Test ishlash** (`/test`) — tepada, butun qatorni egallagan asosiy tugma. Bosilganda bot «Testni ochish» tugmali xabar yuboradi. (Telegram klaviatura tugmasidan to‘g‘ridan-to‘g‘ri ochilgan Web App'ga foydalanuvchi ma’lumotini bermaydi, shuning uchun ilova xabar ostidagi tugma orqali ochiladi.)

- **💳 Hisobni to‘ldirish** (`/tolov`) — balans, karta raqam(lar)i (ustiga bosilsa nusxalanadi) va ko‘rsatma;
  shundan keyin foydalanuvchi chek rasmini shu chatga yuboradi.
- **💰 Balansim** (`/balans`) — balans, bepul savollar, tekshirilayotgan cheklar.
- **🎁 Promokod** (`/promokod`) — eng pastda: o‘z promokodini olish (raqam yuborish) va ulashish.

## Testlar

- **Oylik testlar** — har bir oy alohida tugma: «Sentabr oyi testlari», «Oktabr oyi testlari».
  Savollari `savollar/0.1.xlsx`, `savollar/0.2.xlsx` (yangi oy — `0.3.xlsx`; nomi `quiz/topic_titles.py` da).
- **Oylar aralashi** («Sentabr–Oktabr aralash») — barcha oylik to‘plamlardan aralash savollar; yangi oy qo‘shilsa, nomi o‘zi yangilanadi.
- **Qiyin savollar** — har bir oylik to‘plamda eng qiyin 20% savol belgilangan (eng uzun savollar; to‘g‘ri javobi
  eng uzun variant bo‘lmasa — yana qiyinroq hisoblanadi). Oylik test yoki oylar aralashidan tuzilgan har bir testning
  20% qismi shu qiyin savollardan olinadi (10 ta savoldan 2 tasi). Belgini admin panelda o‘zgartirish mumkin:
  **Savollar** ro‘yxatidagi «Qiyin savol» katakchasi. Qaytadan avtomatik hisoblash: `python manage.py mark_hard --reset`
  (qoidasi `quiz/hard.py` da; yangi oy qo‘shilganda `import_questions` o‘zi belgilaydi).
- **Aralash test** — barcha mavzulardan.
- **Mavzular** — modullar bo‘yicha ma’ruza savollari (izohlari bilan).
- Rejimlar: **Mashq** (to‘g‘ri topilmaguncha davom etadi) va **Imtihon** (har savolga bitta urinish).
- «Natijalarim» — har kim faqat o‘z natijalarini ko‘radi. Reyting yo‘q: oddiy foydalanuvchilar bir-birini ko‘rmaydi
  (barcha foydalanuvchilar faqat admin panelda ko‘rinadi).

## Ishga tushirish

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py import_questions        # savollar/ papkasidagi Excel fayllardan savollarni yuklaydi
python manage.py createsuperuser         # admin panel uchun login/parol
```

`.env` faylida (namuna — `.env.example`):

| O‘zgaruvchi  | Nima uchun |
|--------------|------------|
| `BOT_TOKEN`  | BotFather bergan token (bu loyiha uchun **alohida bot**) |
| `WEBAPP_URL` | Ilova ochiladigan **HTTPS** manzil (Telegram faqat HTTPS da ochadi) |
| `SECRET_KEY` | Django maxfiy kaliti |
| `DEBUG`      | Serverda `0` bo‘lsin |
| `DEV_USER_ID`| Faqat `DEBUG=1` da: brauzerda Telegramsiz sinash uchun (masalan `1`) |

Ikkita jarayon ishlab turishi kerak:

```bash
python manage.py runserver 0.0.0.0:8000   # sayt + API (serverda gunicorn ishlating)
python manage.py runbot                   # Telegram bot (cheklar va tasdiqlash shu orqali)
```

Lokal sinov (Telegramsiz, brauzerda): `python run_local.py` → http://localhost:8000

Chek rasmlari `media/receipts/` papkasida saqlanadi (gitga kirmaydi) va faqat admin panelga kirgan xodimlarga ko‘rinadi.
Serverda bazani (`db.sqlite3`) va `media/` papkasini zaxiralab turing — balanslar shu yerda.

## Savollarni yangilash

```bash
python manage.py import_questions                # faqat yangi savollarni qo‘shadi
python manage.py import_questions --replace      # mavzu savollarini o‘chirib, qaytadan yuklaydi
```

Excel fayl nomi mavzu kodi bilan boshlanishi kerak (`1.1 ...xlsx`). Ustunlar:
`Savol | Option A (to‘g‘ri) | Option B | Option C | Option D | Izoh (ixtiyoriy)`.

## Serverda (VPS)

Loyiha `/home/mtt_test_bot` papkasida, alohida `mttbot` foydalanuvchisi nomidan ishlaydi — eski bot
(`/home/maktabgacha_talim_test`, `:8443`) bilan yonma-yon, bir-biriga xalaqit bermaydi.
Manzil: `https://app.mtttestbot.xyz` (admin panel — `https://app.mtttestbot.xyz/admin/`).

Sayt internetga **Cloudflare Tunnel** orqali chiqadi: `cloudflared` xizmati (tunnel `mtt_test`) `app.mtttestbot.xyz` ni serverdagi `http://localhost:8444` ga uzatadi. HTTPS sertifikati Cloudflare tomonda — serverda sertifikat ham, ochiq port ham yo‘q (gunicorn faqat `127.0.0.1` da tinglaydi).

| Nima | Qayerda |
|------|---------|
| Sayt + API (gunicorn, `127.0.0.1:8444`) | `systemctl status mtt-web` |
| Cloudflare Tunnel | `systemctl status cloudflared` |
| Telegram bot | `systemctl status mtt-bot` |
| Sozlamalar (bot tokeni, `WEBAPP_URL` shu yerda) | `/home/mtt_test_bot/.env` |
| Baza va chek rasmlari | `/home/mtt_test_bot/db.sqlite3`, `/home/mtt_test_bot/media/` |
| Loglar | `journalctl -u mtt-web -f`, `journalctl -u mtt-bot -f` |

Bot tokenini qo‘yish yoki almashtirish: `.env` dagi `BOT_TOKEN=` qatorini to‘ldiring, keyin

```bash
systemctl restart mtt-web && systemctl enable --now mtt-bot
```

Yangi versiyani serverga chiqarish:

```bash
cd /home/mtt_test_bot
runuser -u mttbot -- git pull
runuser -u mttbot -- venv/bin/pip install -r requirements.txt
runuser -u mttbot -- venv/bin/python manage.py migrate
runuser -u mttbot -- venv/bin/python manage.py import_questions
runuser -u mttbot -- venv/bin/python manage.py collectstatic --noinput
systemctl restart mtt-web mtt-bot
```

Boshlang‘ich ma’lumotlar (foydalanuvchilar, ularning natijalari, savollar) eski loyiha bazasidan ko‘chirilgan;
shundan keyin ikkala loyiha bazasi alohida yuradi.
