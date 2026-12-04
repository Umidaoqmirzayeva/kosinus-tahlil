# Kosinus Tahlil

**Saytni ochish:** https://umidaoqmirzayeva.github.io/kosinus-tahlil/

Tizim to'liq brauzerda ishlaydi: Python yoki dastur o'rnatish shart emas, telefonda ham ochiladi.

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/Umidaoqmirzayeva/kosinus-tahlil?quickstart=1)
— Streamlit (Python) versiyasini GitHub serverida ishga tushirish.

O'zbek tilidagi matnlarning **kosinus o'xshashligini** (cosine similarity) 0% dan 100% gacha aniqlovchi veb-tizim.
Matnlar lemmatizator yordamida lemmaga keltiriladi, korpus asosida TF-IDF vaznlari hisoblanadi va ikki vektor
orasidagi burchak kosinusi topiladi. Loyiha kompyuter lingvistikasi yo'nalishida bajarilgan.

## Imkoniyatlar

| Bo'lim | Vazifasi |
|---|---|
| **Lemmatizator** | Matnni lemmaga keltirish: qo'shimchalar, turkumlar, lemmalangan matn; joriy lotin / yangi alifbo / kirill |
| **Statistika** | TTR, hapax legomena, Zipf qonuni, gap va so'z uzunligi taqsimoti, turkumlar, hujjatlar jadvali |
| **Bosh sahifa** | Korpus statistikasi va tezkor solishtirish |
| **Ikki matn** | Ikki matnni solishtirish: foiz, shkala, TF-IDF vektorlari, morfologik tahlil, har bir so'zning o'xshashlikka hissasi |
| **Antiplagiat** | Bitta matnni ko'plab fayllar (.txt, .docx, .xlsx) bilan solishtirish va reyting |
| **Gaplar xaritasi** | Gaplar darajasidagi o'xshashlik issiqlik xaritasi (heatmap) |
| **Indekslash** | Korpusning lemma va so'z shakli indeksi, konkordans, AND / OR qidiruv |
| **Sinonimlar** | Sinonimlar lug'atini tahrirlash (`sinonimlar.txt`) |
| **Lemma tuzatish** | Lemmatizator xatolarini avtomatik va qo'lda tuzatish (`lemma_tuzatish.txt`) |

Qo'shimcha: yangi o'zbek alifbosi (Ö, Ğ, Ş, Ç) bilan yozilgan matnlarni tanish, kirill yozuvini lotinga avtomatik o'girish, unigramma / bigramma rejimi, TF yoki TF-IDF vazni,
kunduzgi va tungi rejim, natijalarni CSV ga yuklab olish.

## Usul

1. **Oldindan qayta ishlash:** kichik harfga o'tkazish, tutuq belgilarini (o‘, oʻ, o') bir xil ko'rinishga keltirish,
   kirill → lotin.
2. **Lemmatizatsiya:** har bir so'z o'zbek tili lemmatizatori orqali lemmaga keltiriladi (`kitoblarni → kitob`).
3. **Vektorlashtirish:**

   TF = n / jami so'zlar,  IDF = ln(N / DF),  TF-IDF = TF × IDF

4. **Kosinus o'xshashlik:**

   cos(A, B) = (A · B) / (‖A‖ × ‖B‖), natija × 100%

## O'rnatish va ishga tushirish

**GitHub Codespaces (eng oson):** README boshidagi tugmani bosing. Agar dastur oynasi o'zi ochilmasa,
pastdagi **PORTS** yorlig'ida `8501` qatoridagi globus belgisini bosing.

Talab: **Python 3.10+** ([python.org](https://www.python.org/downloads/), o'rnatishda "Add Python to PATH" ni belgilang).

**Windows:** `ISHGA_TUSHIRISH.bat` faylini ikki marta bosing. Birinchi marta kutubxonalar avtomatik o'rnatiladi.

**Istalgan tizimda (terminal orqali):**

```bash
git clone https://github.com/Umidaoqmirzayeva/kosinus-tahlil.git
cd kosinus-tahlil
pip install -r requirements.txt
streamlit run app.py
```

Brauzerda `http://localhost:8501` manzili ochiladi.

## Loyiha tuzilishi

```
index.html             veb-sayt (GitHub Pages, brauzerda ishlaydi)
sayt/lemmatizator.js   lemmatizatorning JavaScript nusxasi (Python bilan 100% mos)
sayt/malumot.js        lug'at va korpus (sayt/yasash.py yaratadi)
sayt/yasash.py         malumot.js ni panel.py va korpus/ dan qayta yaratish skripti
app.py                 Streamlit (Python) versiyasi
panel.py               o'zbek tili lemmatizatori (lug'at fayl ichiga joylangan)
korpus/                IDF va indeks uchun matnlar korpusi (.txt / .docx)
sinonimlar.txt         sinonimlar lug'ati
lemma_tuzatish.txt     lemma xatolarini qo'lda tuzatish ro'yxati
requirements.txt       kerakli kutubxonalar
.streamlit/config.toml interfeys ranglari
.devcontainer/         GitHub Codespaces sozlamasi (brauzerda ishga tushirish)
ISHGA_TUSHIRISH.bat    Windows uchun bir bosishda ishga tushirish
```

## Texnologiyalar

Python · Streamlit · scikit-learn · NumPy · pandas · Altair

## Cheklovlar

- Kosinus o'xshashlik so'zlarning ma'nosini emas, shaklini (lemmasini) solishtiradi; sinonimlar faqat
  `sinonimlar.txt` dagi guruhlar orqali hisobga olinadi.
- Lemmatizator qoidalarga asoslangan, ba'zi so'zlarda xato qilishi mumkin; ular `lemma_tuzatish.txt` orqali tuzatiladi.
