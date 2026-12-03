# -*- coding: utf-8 -*-
"""
Lemmatizatsiya + TF-IDF asosida matnlarning kosinus o'xshashligini aniqlash tizimi.

Imkoniyatlar:
  1. Ikki matnni solishtirish (ekran ikki yarimga bo'lingan)
  2. Antiplagiat: bitta matnni ko'plab fayllar bilan solishtirish
  3. Gaplar darajasidagi issiqlik xaritasi (heatmap)
  4. Sinonimlar lug'ati (sinonimlar.txt)
  5. Kirill yozuvini lotinga avtomatik o'girish
  6. N-gramma rejimi (1 so'z, 2 so'z birikmasi yoki ikkalasi)
  7. Korpusni indekslash: lemma va so'z shakli indeksi, konkordans, AND/OR qidiruv
  8. Lemma xatolarini tuzatish, kunduzgi / tungi rejim

Lemmatizatsiya va korpus DF -> foydalanuvchining lemmatizatori (panel.py)
Kosinus o'xshashlik        -> scikit-learn
Veb-interfeys              -> Streamlit

Ishga tushirish:  streamlit run app.py
"""

import base64
import csv
import glob
import html
import importlib.util
import io
import math
import os
import re
import sys
from collections import Counter

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from sklearn.metrics.pairwise import cosine_similarity

PAPKA = os.path.dirname(os.path.abspath(__file__))
SINONIM_FAYL = os.path.join(PAPKA, "sinonimlar.txt")

# =============================================================================
# 1. LEMMATIZATORNI YUKLASH
# =============================================================================

def lemmatizator_faylini_topish():
    """Avval panel.py, bo'lmasa nomida 'lemmatizator' bor boshqa .py fayl qidiriladi."""
    nomzodlar = [os.path.join(PAPKA, "panel.py")]
    nomzodlar += sorted(glob.glob(os.path.join(PAPKA, "*emmatizator*.py")))
    for f in nomzodlar:
        if os.path.exists(f) and os.path.basename(f).lower() != "lemmatizator.py":
            return f
    return None


@st.cache_resource(show_spinner="Lemmatizator va lug'at yuklanmoqda...")
def lemmatizatorni_yuklash():
    fayl = lemmatizator_faylini_topish()
    if fayl is None:
        return None
    spec = importlib.util.spec_from_file_location("uz_panel", fayl)
    P = importlib.util.module_from_spec(spec)
    sys.modules["uz_panel"] = P
    spec.loader.exec_module(P)
    os.chdir(PAPKA)
    korpus = sorted(glob.glob("*Chastotali*.xlsx") + glob.glob("*Corpus*.xlsx"))
    korpus = [f for f in korpus if not f.startswith("~$")]
    P.LUG = P.lugat_yuklash(korpus[0] if korpus else None)
    return P


# =============================================================================
# 2. KIRILL -> LOTIN TRANSLITERATSIYASI
# =============================================================================

KIRILL = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p",
    "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch",
    "ш": "sh", "щ": "sh", "ъ": "'", "ь": "", "ы": "i", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
UNLILAR = set("аеёиоуўэюяaeiou")
KIRILL_RE = re.compile(r"[а-яёўқғҳА-ЯЁЎҚҒҲ]")


def kirillmi(matn: str) -> bool:
    return len(KIRILL_RE.findall(matn)) > 0.3 * max(1, len(re.findall(r"\w", matn)))


def lotinga(matn: str) -> str:
    natija = []
    for i, ch in enumerate(matn):
        kichik = ch.lower()
        if kichik == "е":
            oldingi = matn[i - 1].lower() if i > 0 else " "
            lot = "ye" if (not oldingi.isalpha() or oldingi in UNLILAR) else "e"
        elif kichik in KIRILL:
            lot = KIRILL[kichik]
        else:
            natija.append(ch)
            continue
        if ch != kichik and lot:                       # bosh harfni saqlash
            lot = lot[0].upper() + lot[1:]
        natija.append(lot)
    return "".join(natija)


# =============================================================================
# 3a. LEMMA XATOLARINI TUZATISH
# =============================================================================
# Lemmatizator ba'zan so'z o'zagining bir qismini qo'shimcha deb kesib yuboradi:
#   muallim -> muall (+im),  yaxshi -> yaxsh (+i),  bola -> bol (+a)
# Ikki usul bilan tuzatiladi:
#   1) AVTOMATIK: lemma korpus lug'atida yo'q, lekin lemma + kesilgan qo'shimcha
#      lug'atda bor bo'lsa (yaxsh yo'q, yaxshi bor) -> yaxshi.
#   2) QO'LDA: lemma_tuzatish.txt fayli. Unda kesilmasligi kerak bo'lgan asos so'zlar
#      (bola) yoki "so'z = lemma" ko'rinishidagi aniq moslashlar yoziladi.

TUZATISH_FAYL = os.path.join(PAPKA, "lemma_tuzatish.txt")
AVTO_QOSHIMCHALAR = {"i", "a", "im", "in", "ing", "iz"}   # o'zakdan "yeyilishi" mumkin bo'lganlar
STANDART_TUZATISH = "bola\n"


def tuzatish_matnini_oqish():
    if os.path.exists(TUZATISH_FAYL):
        return open(TUZATISH_FAYL, encoding="utf-8").read()
    return STANDART_TUZATISH


@st.cache_data(show_spinner=False)
def tuzatish_qoidalari(_P, matn: str):
    """(asos so'zlar ro'yxati — uzunlari birinchi, aniq moslashlar lug'ati)"""
    asoslar, xarita = [], {}
    for qator in matn.splitlines():
        qator = qator.strip()
        if not qator or qator.startswith("#"):
            continue
        if "=" in qator:
            soz, lemma = (_P.L.normal(x.strip()) for x in qator.split("=", 1))
            xarita[soz] = lemma
        else:
            asoslar.append(_P.L.normal(qator))
    return tuple(sorted(set(asoslar), key=len, reverse=True)), xarita


def lemma_tuzat(P, soz, lemma, qism, tz_matn, avto):
    """Tuzatilgan lemma va tuzatish turini qaytaradi ('' — tuzatilmagan)."""
    asoslar, xarita = tuzatish_qoidalari(P, tz_matn)
    if soz in xarita:
        return xarita[soz], "qo'lda (moslash)"
    for a in asoslar:
        if soz.startswith(a) and len(lemma) < len(a) and a.startswith(lemma):
            return a, "qo'lda (asos so'z)"
    if avto and qism:
        q0 = qism[0].lstrip("-")
        nomzod = lemma + q0
        lugat = P.LUG.sozlar
        if (lemma not in lugat and q0 in AVTO_QOSHIMCHALAR
                and soz.startswith(nomzod) and lugat.get(nomzod, 0) >= 3):
            return nomzod, "avtomatik"
    return lemma, ""


def lemma_ol(P, soz, tz_matn, avto):
    w = P.L.normal(soz)
    l, q, _ = P.L.lemma(w, P.LUG)
    return lemma_tuzat(P, w, l, q, tz_matn, avto)[0]


# =============================================================================
# 3b. SINONIMLAR LUG'ATI
# =============================================================================

STANDART_SINONIMLAR = "katta, ulkan, buyuk\nchiroyli, go'zal\no'qituvchi, ustoz, muallim\n"


def sinonim_matnini_oqish():
    if os.path.exists(SINONIM_FAYL):
        return open(SINONIM_FAYL, encoding="utf-8").read()
    return STANDART_SINONIMLAR


@st.cache_data(show_spinner=False)
def sinonim_xaritasi(_P, matn: str, tz_matn: str, avto: bool):
    """Har bir qatordagi so'zlar lemmaga keltiriladi va birinchi so'z lemmasiga tenglashtiriladi."""
    xarita, guruhlar = {}, []
    for qator in matn.splitlines():
        qator = qator.strip()
        if not qator or qator.startswith("#"):
            continue
        sozlar = [s.strip() for s in qator.split(",") if s.strip()]
        lemmalar = [lemma_ol(_P, s, tz_matn, avto) for s in sozlar]
        if len(lemmalar) < 2:
            continue
        for l in lemmalar:
            xarita[l] = lemmalar[0]
        guruhlar.append(lemmalar)
    return xarita, guruhlar


# =============================================================================
# 4. TAHLIL, VEKTORLASHTIRISH VA KOSINUS
# =============================================================================

@st.cache_data(show_spinner=False, max_entries=2000)
def _tahlil(_P, matn: str, tz_matn: str, avto: bool):
    return tahlil_xom(_P, matn, tz_matn, avto)


def tahlil_xom(_P, matn, tz_matn, avto):
    """Keshsiz tahlil (katta korpus fayllari xotirada saqlanmasligi uchun)."""
    t = _P.tahlil(matn)
    sozlar = [b for b in t["bolaklar"] if "lemma" in b]
    for b in sozlar:
        yangi, tur = lemma_tuzat(_P, _P.L.normal(b["t"]), b["lemma"],
                                 [q["q"] for q in b["qism"]], tz_matn, avto)
        if tur:
            b["lemma_asl"], b["lemma"], b["tuzatish"] = b["lemma"], yangi, tur
    return {"bolaklar": t["bolaklar"], "sozlar": sozlar, "turkum": dict(t["stat"]["turkum"])}


def tahlil_qil(P, matn, s):
    return _tahlil(P, matn, s.tz_matn, s.avto)


class Sozlama:
    def __init__(self, asos, ngram, vazn, sinonim, P, df, N,
                 tz_matn="", avto=True, ortacha_idf=True):
        self.asos, self.ngram, self.vazn, self.sinonim = asos, ngram, vazn, sinonim
        self.P, self.df, self.N = P, df, N
        self.tz_matn, self.avto = tz_matn, avto
        self.ortacha_idf = ortacha_idf   # True: bigramma IDF = so'zlar IDF o'rtachasi

    def kalit(self, b):
        """So'zning vektordagi birligi: lemma yoki so'z shakli (+ sinonim almashtirish)."""
        if self.asos == "Lemma":
            l = b["lemma"]
            return self.sinonim.get(l, l)
        return self.P.L.normal(b["t"])


# --- Korpus papkasi: haqiqiy DF (bigrammalar uchun ham) ---------------------

KORPUS_PAPKA = os.path.join(PAPKA, "korpus")


def korpus_imzosi():
    """Korpus fayllari ro'yxati (nomi, o'zgargan vaqti, hajmi) — kesh kaliti uchun."""
    fayllar = []
    for kengaytma in ("*.txt", "*.docx", "*.xlsx"):           # ichki papkalar ham o'qiladi
        fayllar += glob.glob(os.path.join(KORPUS_PAPKA, "**", kengaytma), recursive=True)
    return tuple(sorted((os.path.relpath(f, KORPUS_PAPKA), os.path.getmtime(f), os.path.getsize(f))
                        for f in fayllar if not os.path.basename(f).startswith("~$")))


@st.cache_data(show_spinner="Korpus papkasidagi hujjatlar tahlil qilinmoqda (bir marta)...")
def korpus_df(_P, imzo, asos, sinonim_items, tz_matn, avto, translit):
    """Har bir hujjatdagi birlik va bigrammalar to'plamidan DF ni hisoblaydi."""
    s = Sozlama(asos, (1,), "TF", dict(sinonim_items), _P, {}, 1, tz_matn, avto)
    df = Counter()
    for nomi, _, _ in imzo:
        yol = os.path.join(KORPUS_PAPKA, nomi)
        try:
            with open(yol, "rb") as f:
                matn = _P.fayldan_matn(nomi, base64.b64encode(f.read()).decode())
        except Exception:
            continue
        matn = tayyorla(matn, translit)[0]
        b = birliklar(tahlil_xom(_P, matn, s.tz_matn, s.avto), s)
        df.update(set(b) | {" ".join(b[i:i + 2]) for i in range(len(b) - 1)})
    return len(imzo), dict(df)


# --- Korpus indeksi (teskari indeks: lemma / so'z shakli -> gaplar) -----------

INDEKS_KESH = os.path.join(PAPKA, "indeks_kesh.pkl")
GAP_OXIRI = re.compile(r"[.!?…]|\n")


def hujjat_nomi(nomi):
    """https___t.me_daryo_lotin_20260601_20260630.txt -> daryo_lotin"""
    n = os.path.splitext(os.path.basename(nomi))[0]
    n = re.sub(r"\.txt$", "", n)
    n = re.sub(r"^https?_+t\.me_+", "", n)
    n = re.sub(r"_\d{8}_\d{8}.*$", "", n)
    return n or nomi


def _indeks_qur(P, imzo, tz_matn, avto, translit):
    import time
    boshi = time.time()
    s = Sozlama("Lemma", (1,), "TF", {}, P, {}, 1, tz_matn, avto)
    hujjatlar, gaplar = [], []          # gaplar: (hujjat_id, matn)
    lemma_ix, shakl_ix = {}, {}         # birlik -> {gap_id: soni}
    tokenlar = 0
    for h_id, (nomi, _, _) in enumerate(imzo):
        try:
            with open(os.path.join(KORPUS_PAPKA, nomi), "rb") as f:
                matn = P.fayldan_matn(nomi, base64.b64encode(f.read()).decode())
        except Exception:
            hujjatlar.append({"nomi": hujjat_nomi(nomi), "fayl": nomi, "gaplar": 0, "tokenlar": 0})
            continue
        matn = tayyorla(matn, translit)[0]
        t = tahlil_xom(P, matn, s.tz_matn, s.avto)
        h_gap, h_tok = 0, 0
        joriy, lem, shk = [], [], []

        def yop():
            nonlocal h_gap
            matn_gap = "".join(joriy).strip()
            if lem and matn_gap:
                g_id = len(gaplar)
                gaplar.append((h_id, matn_gap))
                for l in lem:
                    d = lemma_ix.setdefault(l, {})
                    d[g_id] = d.get(g_id, 0) + 1
                for w in shk:
                    d = shakl_ix.setdefault(w, {})
                    d[g_id] = d.get(g_id, 0) + 1
                h_gap += 1
            joriy.clear(); lem.clear(); shk.clear()

        for b in t["bolaklar"]:
            joriy.append(b["t"])
            if "lemma" in b:
                lem.append(b["lemma"])
                shk.append(P.L.normal(b["t"]))
                h_tok += 1
            elif GAP_OXIRI.search(b["t"]):
                yop()
        yop()
        tokenlar += h_tok
        hujjatlar.append({"nomi": hujjat_nomi(nomi), "fayl": nomi, "gaplar": h_gap, "tokenlar": h_tok})
    return {"hujjatlar": hujjatlar, "gaplar": gaplar, "lemma": lemma_ix, "shakl": shakl_ix,
            "tokenlar": tokenlar, "vaqt": round(time.time() - boshi, 1)}


@st.cache_resource(show_spinner="Korpus indekslanmoqda (birinchi marta 20–40 soniya)...", max_entries=3)
def korpus_indeksi(_P, imzo, tz_matn, avto, translit):
    """Indeks diskka (indeks_kesh.pkl) saqlanadi: keyingi ishga tushirishda bir zumda yuklanadi."""
    import pickle
    imzo_kalit = (imzo, tz_matn, avto, translit)
    try:
        with open(INDEKS_KESH, "rb") as f:
            saqlangan = pickle.load(f)
        if saqlangan.get("imzo") == imzo_kalit:
            saqlangan["indeks"]["keshdan"] = True
            return saqlangan["indeks"]
    except Exception:
        pass
    indeks = _indeks_qur(_P, imzo, tz_matn, avto, translit)
    try:
        with open(INDEKS_KESH, "wb") as f:
            pickle.dump({"imzo": imzo_kalit, "indeks": indeks}, f, protocol=pickle.HIGHEST_PROTOCOL)
    except OSError:
        pass
    indeks["keshdan"] = False
    return indeks


def sozlama_yasash(P, asos, ngram, vazn, sinonim_yoq, manba, tz_matn, avto,
                   sinonim_matn, translit):
    xarita = (sinonim_xaritasi(P, sinonim_matn, tz_matn, avto)[0]
              if (sinonim_yoq and asos == "Lemma") else {})
    if manba == "korpus":
        N, df = korpus_df(P, korpus_imzosi(), asos, tuple(sorted(xarita.items())),
                          tz_matn, avto, translit)
        ortacha = False
    else:
        N, ortacha = P.HUJJAT["N"], True
        if asos == "Lemma":
            # tuzatilgan lemma (muallim) ichki lemma DF da bo'lmasa so'z DF dan olinadi
            df = dict(P.HUJJAT["soz"])
            df.update(P.HUJJAT["lemma"])
            for l, asosiy in xarita.items():        # sinonim guruhining DF i = eng katta DF
                df[asosiy] = max(df.get(asosiy, 0), df.get(l, 0))
        else:
            df = P.HUJJAT["soz"]
    s = Sozlama(asos, ngram, vazn, xarita, P, df, N, tz_matn, avto, ortacha)
    s.cfg = dict(asos=asos, ngram=ngram, vazn=vazn, sinonim_yoq=sinonim_yoq, manba=manba,
                 tz_matn=tz_matn, avto=avto, sinonim_matn=sinonim_matn, translit=translit)
    return s


def variant(s: Sozlama, **ozgarish):
    """Shu sozlamaning bir qismi o'zgartirilgan nusxasi (qiyosiy ko'rsatkichlar uchun)."""
    cfg = dict(s.cfg)
    cfg.update(ozgarish)
    return sozlama_yasash(s.P, **cfg)


def birliklar(tahlil, s: Sozlama):
    return [s.kalit(b) for b in tahlil["sozlar"]]


def idf(birlik, s: Sozlama):
    """IDF = ln(N/DF).
    Korpus papkasi ishlatilsa bigramma DF haqiqiy hisoblangan bo'ladi.
    Ichki korpusda bigramma DF yo'q -> IDF = so'zlar IDF larining o'rtachasi."""
    qism = birlik.split(" ")
    if len(qism) == 1 or not s.ortacha_idf:
        return math.log(s.N / max(s.df.get(birlik, 0), 1))
    return sum(math.log(s.N / max(s.df.get(q, 0), 1)) for q in qism) / len(qism)


def vektor_tuz(birlik_royxat, s: Sozlama, vazn=None):
    vazn = vazn or s.vazn
    grammalar = []
    for n in s.ngram:
        grammalar += [" ".join(birlik_royxat[i:i + n]) for i in range(len(birlik_royxat) - n + 1)]
    sanoq = Counter(grammalar)
    jami = sum(sanoq.values()) or 1
    vektor, jadval = {}, []
    for k, n in sanoq.items():
        tf = n / jami
        i = idf(k, s)
        vektor[k] = tf * i if vazn == "TF-IDF" else tf
        jadval.append({"birlik": k, "n": n, "TF": round(tf, 4),
                       "DF": s.df.get(k, 0) if (" " not in k or not s.ortacha_idf) else "—",
                       "IDF": round(i, 4), "TF-IDF": round(tf * i, 4)})
    jadval.sort(key=lambda r: -r["TF-IDF"])
    return vektor, jadval


def kosinus(v1: dict, v2: dict):
    lugat = sorted(set(v1) | set(v2))
    if not lugat:
        return 0.0, lugat, np.zeros((2, 0))
    A = np.array([[v1.get(k, 0.0) for k in lugat], [v2.get(k, 0.0) for k in lugat]])
    if not A[0].any() or not A[1].any():
        return 0.0, lugat, A
    return float(cosine_similarity(A[0:1], A[1:2])[0][0]), lugat, A


def solishtir(b1, b2, s: Sozlama):
    """Ikki birliklar ro'yxatini solishtiradi. TF-IDF nol bo'lsa TF ga o'tadi."""
    v1, j1 = vektor_tuz(b1, s)
    v2, j2 = vektor_tuz(b2, s)
    cos, lugat, A = kosinus(v1, v2)
    tf_ga_otildi = False
    if s.vazn == "TF-IDF" and A.size and (not A[0].any() or not A[1].any()):
        v1, _ = vektor_tuz(b1, s, "TF")
        v2, _ = vektor_tuz(b2, s, "TF")
        cos, lugat, A = kosinus(v1, v2)
        tf_ga_otildi = True
    foiz = round(min(max(cos, 0.0), 1.0) * 100, 2)
    return {"foiz": foiz, "cos": cos, "v1": v1, "v2": v2, "j1": j1, "j2": j2,
            "lugat": lugat, "A": A, "tf": tf_ga_otildi}


def jaccard(s1: set, s2: set) -> float:
    return len(s1 & s2) / len(s1 | s2) if s1 | s2 else 0.0


def ulush_jadvali(v1, v2):
    n1 = math.sqrt(sum(x * x for x in v1.values()))
    n2 = math.sqrt(sum(x * x for x in v2.values()))
    if not n1 or not n2:
        return []
    q = [{"birlik": k, "1-matn vazni": round(v1[k], 4), "2-matn vazni": round(v2[k], 4),
          "ulush, %": round(v1[k] * v2[k] / (n1 * n2) * 100, 2)} for k in set(v1) & set(v2)]
    return sorted(q, key=lambda r: -r["ulush, %"])


def baho(foiz):
    if foiz >= 90:
        return "Matnlar deyarli bir xil", "#00a65a"
    if foiz >= 70:
        return "Matnlar juda o'xshash", "#00a65a"
    if foiz >= 40:
        return "Matnlar o'rtacha o'xshash", "#f39c12"
    if foiz >= 15:
        return "Matnlar kam o'xshash", "#dd4b39"
    return "Matnlar deyarli o'xshash emas", "#dd4b39"


def gaplarga_bol(matn):
    gaplar = [g.strip() for g in re.split(r"(?<=[.!?…])\s+|\n+", matn)]
    return [g for g in gaplar if re.search(r"\w", g)]


# =============================================================================
# 5. DIZAYN: boshqaruv paneli uslubi (yon menyu, ko'k yuqori panel), kunduzgi / tungi rejim
# =============================================================================

RANGLAR = {"ko'k": "#3c8dbc", "moviy": "#00c0ef", "yashil": "#00a65a", "sariq": "#f39c12",
           "qizil": "#dd4b39", "binafsha": "#605ca8"}

MAVZULAR = {
    "kunduzgi": dict(bg="#ecf0f5", panel="#ffffff", ink="#333333", muted="#777777", line="#d2d6de",
                     input="#ffffff", bar="#e4e8ee", header="#3c8dbc", logo="#367fa9",
                     sb="#222d32", sb_active="#1e282c", sb_text="#b8c7ce", sb_sub="#2c3b41",
                     soft="#e8f1f8", grid="#e5e8ec", callout="#fcf8e3", callout_line="#f39c12",
                     callout_ink="#8a6d3b"),
    "tungi": dict(bg="#16191d", panel="#22262b", ink="#e3e6ea", muted="#9aa3ad", line="#363b42",
                  input="#1b1f23", bar="#1d2126", header="#25506d", logo="#1e4560",
                  sb="#111417", sb_active="#0b0d0f", sb_text="#a4b0b8", sb_sub="#181c20",
                  soft="#1f3242", grid="#30353b", callout="#2b2618", callout_line="#c98a1a",
                  callout_ink="#e0c48a"),
}

CSS_SHABLON = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Source+Sans+3:wght@400;600;700&display=swap');
:root{
  --bg:%(bg)s; --panel:%(panel)s; --ink:%(ink)s; --muted:%(muted)s; --line:%(line)s; --input:%(input)s;
  --bar:%(bar)s; --header:%(header)s; --logo:%(logo)s; --sb:%(sb)s; --sb-active:%(sb_active)s;
  --sb-text:%(sb_text)s; --sb-sub:%(sb_sub)s; --soft:%(soft)s; --callout:%(callout)s;
  --callout-line:%(callout_line)s; --callout-ink:%(callout_ink)s;
  --accent:#3c8dbc; --aqua:#00c0ef; --green:#00a65a; --yellow:#f39c12; --red:#dd4b39; --purple:#605ca8;
}
html, body, .stApp{font-family:"Source Sans 3","Source Sans Pro","Segoe UI",system-ui,sans-serif}
/* Ikonka shrifti hech qachon almashtirilmasin */
[data-testid="stIconMaterial"], .material-symbols-rounded, span[translate="no"][aria-hidden="true"]{
  font-family:"Material Symbols Rounded" !important; font-weight:normal !important; font-style:normal !important;
  letter-spacing:normal !important; text-transform:none !important; white-space:nowrap; direction:ltr;
  -webkit-font-feature-settings:"liga"; font-feature-settings:"liga"}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"]{background:var(--bg) !important; color:var(--ink)}
header[data-testid="stHeader"]{background:transparent !important; height:50px; pointer-events:none}
header[data-testid="stHeader"] *{pointer-events:auto; color:#fff !important}
[data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"], #MainMenu, footer{display:none !important}
.block-container{max-width:100% !important; padding:0 22px 60px !important}

/* ---------- Matn va vidjetlar ranglari (tungi rejim uchun) ---------- */
.stApp .stMarkdown, .stApp .stMarkdown p, .stApp .stMarkdown li,
.stApp [data-testid="stWidgetLabel"] *, .stApp [data-testid="stCheckbox"] label *,
.stApp [role="radiogroup"] label *, .stApp [data-testid="stExpander"] summary *,
.stApp [data-testid="stSlider"] *, .stApp [data-baseweb="tab"] *, .stApp .katex{color:var(--ink)}
.stTextArea textarea, .stTextInput input{background:var(--input) !important; color:var(--ink) !important;
  font-size:15px !important; line-height:1.55 !important; -webkit-text-fill-color:var(--ink)}
[data-baseweb="textarea"], [data-baseweb="input"], [data-baseweb="base-input"]{background:var(--input) !important;
  border-color:var(--line) !important; border-radius:3px !important}
[data-baseweb="textarea"]:focus-within, [data-baseweb="input"]:focus-within{border-color:var(--accent) !important}
[data-testid="stFileUploaderDropzone"]{background:var(--input) !important; border:1px dashed var(--line) !important; border-radius:3px}
[data-testid="stFileUploaderDropzone"] *, [data-testid="stFileUploaderFile"] *{color:var(--muted) !important}
[data-testid="stExpander"] details{background:var(--panel) !important; border:1px solid var(--line) !important; border-radius:3px !important}

/* ---------- Tugmalar ---------- */
.stButton button, .stDownloadButton button{border-radius:3px !important; border:1px solid var(--line) !important;
  background:var(--panel) !important; color:var(--ink) !important}
.stButton button p, .stDownloadButton button p{color:inherit !important}
.stButton button[kind="primary"], [data-testid="stBaseButton-primary"]{background:var(--accent) !important;
  border-color:#367fa9 !important; color:#fff !important; font-weight:600}
.stButton button:hover, .stDownloadButton button:hover{filter:brightness(.95)}

/* ---------- Yorliqlar ---------- */
[data-baseweb="tab-list"]{gap:2px; border-bottom:1px solid var(--line); background:transparent}
[data-baseweb="tab"]{padding:8px 14px !important; background:transparent !important}
[data-baseweb="tab"] *{color:var(--muted) !important}
[data-baseweb="tab"][aria-selected="true"] *{color:var(--ink) !important; font-weight:600}
[data-baseweb="tab-highlight"]{background:var(--accent) !important}
[data-baseweb="tab-border"]{display:none}

/* ---------- Yon menyu ---------- */
section[data-testid="stSidebar"]{background:var(--sb) !important; width:250px !important; min-width:250px !important}
section[data-testid="stSidebar"] > div{background:var(--sb) !important}
[data-testid="stSidebarHeader"]{height:0 !important; padding:0 !important; min-height:0 !important}
[data-testid="stSidebarCollapseButton"]{position:absolute; right:6px; top:10px; z-index:5}
[data-testid="stSidebarCollapseButton"] *{color:#fff !important}
[data-testid="stSidebarUserContent"]{padding:0 0 30px !important}
section[data-testid="stSidebar"] .stMarkdown p, section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] label *, section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] *,
section[data-testid="stSidebar"] summary *{color:var(--sb-text) !important}
.sb-logo{background:var(--logo); color:#fff; height:50px; display:flex; align-items:center; justify-content:center;
  font-size:20px; letter-spacing:.2px}
.sb-logo b{font-weight:700; margin-left:5px}
.sb-sarlavha{color:#4b646f; background:var(--sb-active); font-size:12px; padding:10px 15px; letter-spacing:.3px}
section[data-testid="stSidebar"] [data-testid="stRadio"].st-key-sahifa,
section[data-testid="stSidebar"] .st-key-sahifa{margin:0 !important}
.st-key-sahifa [role="radiogroup"]{gap:0 !important; width:100%}
.st-key-sahifa [role="radiogroup"] > label{margin:0 !important; padding:12px 15px 12px 12px !important; width:100% !important;
  border-left:3px solid transparent; cursor:pointer; transition:background .15s}
.st-key-sahifa [role="radiogroup"] > label > div:first-child{display:none !important}
.st-key-sahifa [role="radiogroup"] > label:hover{background:var(--sb-active)}
.st-key-sahifa [role="radiogroup"] > label:hover *{color:#fff !important}
.st-key-sahifa [role="radiogroup"] > label:has(input:checked){background:var(--sb-active); border-left-color:var(--accent)}
.st-key-sahifa [role="radiogroup"] > label:has(input:checked) *{color:#fff !important}
.st-key-sahifa [role="radiogroup"] > label p{font-size:15px !important}
.st-key-sahifa [data-testid="stWidgetLabel"]{display:none}
section[data-testid="stSidebar"] [data-testid="stExpander"] details{background:var(--sb-sub) !important; border:none !important;
  border-radius:0 !important; margin:10px 0 0}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary{padding:12px 15px}
section[data-testid="stSidebar"] .stRadio, section[data-testid="stSidebar"] .stCheckbox{padding:0 4px}
section[data-testid="stSidebar"] .tk{color:#8aa4af !important}

/* ---------- Yuqori panel va yo'l ko'rsatkich ---------- */
.topbar{background:var(--header); color:#fff; height:50px; margin:0 -22px; padding:0 18px 0 60px;
  display:flex; align-items:center; justify-content:flex-end}
.topbar .o{text-align:right; line-height:1.15}
.topbar .o b{display:block; font-size:15px; font-weight:600; letter-spacing:.3px}
.topbar .o span{font-size:12.5px; opacity:.9}
.st-key-yolbar{background:var(--bar); border-radius:3px; padding:4px 15px !important; margin:16px 0 4px}
.st-key-yolbar [data-testid="stHorizontalBlock"]{align-items:center}
.yol{color:var(--ink); font-size:14px; display:flex; align-items:center; gap:6px}
.yol .s{color:var(--muted)}
.st-key-yolbar [data-testid="stCheckbox"], .st-key-yolbar .stToggle{justify-content:flex-end; display:flex}
.sahifa-sarlavha{margin:14px 0 18px; font-size:24px; color:var(--ink); font-weight:400}
.sahifa-sarlavha small{font-size:15px; color:var(--muted); margin-left:8px}
svg.i{width:16px; height:16px; stroke:currentColor; fill:none; stroke-width:2; stroke-linecap:round;
  stroke-linejoin:round; vertical-align:-3px}

/* ---------- Kartochkalar (box) ---------- */
[class*="st-key-karta"]{background:var(--panel) !important; border:none !important; border-top:3px solid var(--line) !important;
  border-radius:3px !important; box-shadow:0 1px 1px rgba(0,0,0,.1); padding:12px 16px 16px !important}
[class*="st-key-karta"][class*="kok"]{border-top-color:var(--accent) !important}
[class*="st-key-karta"][class*="yashil"]{border-top-color:var(--green) !important}
[class*="st-key-karta"][class*="sariq"]{border-top-color:var(--yellow) !important}
[class*="st-key-karta"][class*="binafsha"]{border-top-color:var(--purple) !important}
.box-sarlavha{font-size:17px; color:var(--ink); padding:2px 0 10px; margin:0 -16px 12px; padding-left:16px;
  border-bottom:1px solid var(--line); display:flex; align-items:center; gap:8px}

/* ---------- Info-box ---------- */
.iboxlar{display:grid; grid-template-columns:repeat(4,1fr); gap:15px; margin:0 0 18px}
.ibox{display:flex; background:var(--panel); border-radius:2px; box-shadow:0 1px 1px rgba(0,0,0,.1); min-height:84px}
.ibox .ic{width:72px; display:grid; place-items:center; color:#fff; border-radius:2px 0 0 2px; flex:none}
.ibox .ic svg{width:30px; height:30px; stroke:#fff; fill:none; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round}
.ibox .tx{padding:12px 14px; min-width:0}
.ibox .tx small{display:block; text-transform:uppercase; font-size:12.5px; color:var(--muted); letter-spacing:.3px}
.ibox .tx b{display:block; font-size:22px; font-weight:700; color:var(--ink); font-variant-numeric:tabular-nums}
.ibox .tx i{display:block; font-style:normal; font-size:12.5px; color:var(--muted); white-space:nowrap;
  overflow:hidden; text-overflow:ellipsis}
@media (max-width:1100px){.iboxlar{grid-template-columns:repeat(2,1fr)}}
/* Bosiladigan info-box: ustiga ko'rinmas tugma yopiladi */
.ibox{transition:box-shadow .15s, transform .15s}
[class*="st-key-ibx_"]{position:relative; gap:0 !important}
[class*="st-key-ibx_"] [data-testid="stElementContainer"]:has(.stButton),
[class*="st-key-ibx_"] .element-container:has(.stButton){position:absolute !important; inset:0; z-index:3; margin:0 !important}
[class*="st-key-ibx_"] .stButton, [class*="st-key-ibx_"] .stButton > div{width:100%; height:100%}
[class*="st-key-ibx_"] .stButton button{width:100% !important; height:100% !important; opacity:0 !important; cursor:pointer}
[class*="st-key-ibx_"]:hover .ibox{box-shadow:0 4px 10px rgba(0,0,0,.18); transform:translateY(-2px)}
[class*="st-key-ibx_"] .ibox .tx small::after{content:" →"; opacity:0; transition:opacity .15s}
[class*="st-key-ibx_"]:hover .ibox .tx small::after{opacity:1}

/* ---------- Natija ---------- */
.natija{background:var(--panel); border-radius:3px; box-shadow:0 1px 1px rgba(0,0,0,.1); padding:18px 20px;
  margin:6px 0 18px; border-top:3px solid var(--accent)}
.natija .yuqori{display:flex; align-items:baseline; gap:16px; flex-wrap:wrap}
.natija .foiz{font-size:46px; font-weight:700; font-variant-numeric:tabular-nums; line-height:1}
.natija .baho{font-size:18px; font-weight:600; color:var(--ink)}
.natija .izoh{color:var(--muted); font-size:13.5px; margin-left:auto}
.trk{background:var(--soft); border-radius:3px; height:14px; margin-top:16px; overflow:hidden}
.trk .fill{height:14px; border-radius:3px}
.shkala{display:flex; justify-content:space-between; color:var(--muted); font-size:12px; margin-top:4px}

/* ---------- Ogohlantirish (callout) ---------- */
.eslatma{background:var(--callout); border:1px solid var(--callout-line); color:var(--callout-ink);
  border-radius:3px; padding:10px 15px; font-size:14.5px; margin:6px 0 14px}
.eslatma b{color:inherit}
.eslatma.xato{background:rgba(221,75,57,.08); border-color:var(--red); color:var(--red)}
.eslatma.info{background:rgba(60,141,188,.08); border-color:var(--accent); color:var(--ink)}

/* ---------- Matn ko'rinishi ---------- */
.out{line-height:2.0; padding:12px 14px; border:1px solid var(--line); border-radius:3px; background:var(--input);
  max-height:320px; overflow:auto; font-size:15px; color:var(--ink)}
.w{border-bottom:2px solid var(--soft); cursor:default}
.w:hover{background:var(--soft)}
.u{background:var(--soft); color:var(--accent); font-weight:600; border-radius:2px; padding:0 3px;
  border-bottom:2px solid var(--accent)}
.yorliq{font-weight:600; margin:14px 0 8px; font-size:14.5px; color:var(--ink)}
.tk{color:var(--muted); font-size:13.5px}

/* ---------- Jadvallar ---------- */
.jw{overflow:auto; border:1px solid var(--line); border-radius:3px; background:var(--panel)}
.jw table{width:100%; border-collapse:collapse; font-size:14px; margin:0; color:var(--ink)}
.jw th, .jw td{text-align:left; padding:7px 10px; border:none; border-bottom:1px solid var(--line); vertical-align:top; color:var(--ink)}
.jw th{color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; letter-spacing:.03em;
  position:sticky; top:0; background:var(--panel); z-index:1}
.jw tr:nth-child(even) td{background:rgba(127,127,127,.04)}
.jw td.num{text-align:right; font-variant-numeric:tabular-nums}
.jw td.lem{color:var(--accent); font-weight:600}
.jw tr:last-child td{border-bottom:none}
.barw{background:var(--soft); border-radius:2px; height:8px; min-width:60px}
.barw div{background:var(--accent); height:8px; border-radius:2px}
.chip{font-size:12px; padding:1px 8px; border-radius:3px; color:#fff; white-space:nowrap; font-weight:600}
.formula{background:var(--input); border:1px solid var(--line); border-radius:3px; padding:10px 14px;
  display:grid; gap:3px; font-size:14px; margin-bottom:12px; color:var(--ink)}
.bosh{color:var(--muted); text-align:center; padding:30px}
.qadam{display:flex; gap:12px; padding:8px 0; border-bottom:1px solid var(--line); color:var(--ink); font-size:14.5px}
.qadam:last-child{border-bottom:none}
.qadam .n{width:26px; height:26px; border-radius:50%; background:var(--accent); color:#fff; display:grid;
  place-items:center; font-size:13px; font-weight:700; flex:none}
</style>
"""

IKONKA = {
    "uy": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "papka": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "hujjat": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h6"/>',
    "panjara": '<path d="M5 9h14M5 15h14M10 3L8 21M16 3l-2 18"/>',
    "baza": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "kitob": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>',
    "kalit": '<path d="M14.7 6.3a4 4 0 1 0 3 3L21 6l-3-3z"/><path d="M11 13l-8 8M6 18l2 2"/>',
    "qidiruv": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
    "foiz": '<path d="M19 5L5 19"/><circle cx="7" cy="7" r="2.5"/><circle cx="17" cy="17" r="2.5"/>',
    "tarozi": '<path d="M12 3v18M5 21h14M5 7h14M5 7l-3 7a4 4 0 0 0 6 0zM19 7l-3 7a4 4 0 0 0 6 0z"/>',
    "kesishma": '<circle cx="9" cy="12" r="6"/><circle cx="15" cy="12" r="6"/>',
    "ogoh": '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>',
    "toza": '<circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/>',
    "grafik": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
}


def ikonka(nom, sinf="i"):
    return f"<svg class='{sinf}' viewBox='0 0 24 24'>{IKONKA[nom]}</svg>"


def mavzu():
    return MAVZULAR["tungi" if st.session_state.get("tungi") else "kunduzgi"]


def css_qosh():
    css = CSS_SHABLON
    for k, v in mavzu().items():
        css = css.replace(f"%({k})s", v)
    st.markdown(css, unsafe_allow_html=True)


def e(x):
    return html.escape(str(x), quote=True)


def eslatma(matn, tur=""):
    st.markdown(f"<div class='eslatma {tur}'>{matn}</div>", unsafe_allow_html=True)


def box_sarlavha(matn, ik=None):
    st.markdown(f"<div class='box-sarlavha'>{ikonka(ik) if ik else ''}{matn}</div>", unsafe_allow_html=True)


def infoboxlar(qatorlar):
    """qatorlar: [(ikonka, rang, nomi, qiymat, izoh), ...]"""
    ichi = "".join(
        f"<div class='ibox'><div class='ic' style='background:{RANGLAR[rang]}'>"
        f"<svg viewBox='0 0 24 24'>{IKONKA[ik]}</svg></div>"
        f"<div class='tx'><small>{e(nom)}</small><b>{e(qiymat)}</b>"
        + (f"<i title='{e(iz)}'>{e(iz)}</i>" if iz else "") + "</div></div>"
        for ik, rang, nom, qiymat, iz in qatorlar)
    st.markdown(f"<div class='iboxlar'>{ichi}</div>", unsafe_allow_html=True)


def ibox_html(ik, rang, nom, qiymat, iz):
    return (f"<div class='ibox'><div class='ic' style='background:{RANGLAR[rang]}'>"
            f"<svg viewBox='0 0 24 24'>{IKONKA[ik]}</svg></div>"
            f"<div class='tx'><small>{e(nom)}</small><b>{e(qiymat)}</b>"
            + (f"<i title='{e(iz)}'>{e(iz)}</i>" if iz else "") + "</div></div>")


def sahifaga_ot(kalit):
    st.session_state["sahifa"] = kalit


def bosiladigan_infoboxlar(qatorlar):
    """qatorlar: [(ikonka, rang, nomi, qiymat, izoh, sahifa_kaliti), ...] — bosilganda o'sha bo'limga o'tadi."""
    ustunlar = st.columns(len(qatorlar), gap="small")
    for i, (ustun, (ik, rang, nom, qiymat, iz, kalit)) in enumerate(zip(ustunlar, qatorlar)):
        with ustun:
            with st.container(key=f"ibx_{i}_{kalit}"):
                st.markdown(ibox_html(ik, rang, nom, qiymat, iz), unsafe_allow_html=True)
                st.button(nom, key=f"ibx_btn_{i}", on_click=sahifaga_ot, args=(kalit,),
                          help=f"{SAHIFALAR[kalit][1]} bo'limiga o'tish")
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)


def jadval(qatorlar, sonli=(), lem=(), chiziq=None, balandlik=360, cheklov=500, html_ustun=()):
    """Uslubli HTML jadval."""
    if not qatorlar:
        st.markdown("<div class='bosh'>Ma'lumot yo'q</div>", unsafe_allow_html=True)
        return
    ustunlar = list(qatorlar[0].keys())
    eng = max((abs(float(q[chiziq])) for q in qatorlar if isinstance(q.get(chiziq), (int, float))),
              default=0) if chiziq else 0
    bosh = "".join(f"<th style='text-align:{'right' if u in sonli else 'left'}'>{e(u)}</th>" for u in ustunlar)
    if chiziq:
        bosh += "<th style='width:18%'></th>"
    tana = []
    for q in qatorlar[:cheklov]:
        hujayra = []
        for u in ustunlar:
            sinf = "num" if u in sonli else ("lem" if u in lem else "")
            hujayra.append(f"<td class='{sinf}'>{q[u] if u in html_ustun else e(q[u])}</td>")
        if chiziq:
            kenglik = (float(q[chiziq]) / eng * 100) if eng else 0
            hujayra.append(f"<td><div class='barw'><div style='width:{kenglik:.1f}%'></div></div></td>")
        tana.append("<tr>" + "".join(hujayra) + "</tr>")
    qoshimcha = (f"<div class='tk' style='padding:6px 10px'>Dastlabki {cheklov} qator ko'rsatildi "
                 f"(jami {len(qatorlar)}).</div>") if len(qatorlar) > cheklov else ""
    st.markdown(f"<div class='jw' style='max-height:{balandlik}px'><table><thead><tr>{bosh}</tr></thead>"
                f"<tbody>{''.join(tana)}</tbody></table>{qoshimcha}</div>", unsafe_allow_html=True)


def natija_kartochkasi(foiz, izoh=""):
    matn_baho, rang = baho(foiz)
    st.markdown(
        f"<div class='natija' style='border-top-color:{rang}'><div class='yuqori'>"
        f"<div class='foiz' style='color:{rang}'>{foiz:.2f}%</div>"
        f"<div class='baho'>{e(matn_baho)}</div><div class='izoh'>{e(izoh)}</div></div>"
        f"<div class='trk'><div class='fill' style='width:{foiz:.2f}%;background:{rang}'></div></div>"
        f"<div class='shkala'><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div>"
        f"</div>", unsafe_allow_html=True)


def grafik_mavzu(grafik):
    m = mavzu()
    return (grafik.configure(background="transparent")
            .configure_axis(labelColor=m["muted"], titleColor=m["muted"], gridColor=m["grid"],
                            domainColor=m["line"], tickColor=m["line"])
            .configure_legend(labelColor=m["muted"], titleColor=m["muted"])
            .configure_view(strokeWidth=0))


def belgilangan_matn(bolaklar, umumiy, s: Sozlama):
    qism = []
    for b in bolaklar:
        t = e(b["t"]).replace("\n", "<br>")
        if "lemma" in b:
            k = s.kalit(b)
            izoh = f"lemma: {b['lemma']} | turkum: {b['turkum']}"
            if k != b["lemma"] and s.asos == "Lemma":
                izoh += f" | sinonim: {k}"
            sinf = "u" if k in umumiy else "w"
            qism.append(f"<span class='{sinf}' title='{e(izoh)}'>{t}</span>")
        else:
            qism.append(t)
    return "<div class='out'>" + "".join(qism) + "</div>"


def fayldan_oqish(P, f):
    return P.fayldan_matn(f.name, base64.b64encode(f.getvalue()).decode())


def fayl_yuklanganda(idx):
    P = lemmatizatorni_yuklash()
    f = st.session_state.get(f"fayl{idx}")
    if f is not None and P is not None:
        try:
            st.session_state[f"matn{idx}"] = fayldan_oqish(P, f)
        except Exception as x:
            st.session_state[f"xato{idx}"] = str(x)


def tayyorla(matn, translit):
    """Kerak bo'lsa kirilldan lotinga o'giradi. (matn, o'girildimi) qaytaradi."""
    if translit and kirillmi(matn):
        return lotinga(matn), True
    return matn, False


def csv_bayt(jadval_qatorlari, sarlavha_qatorlari=()):
    b = io.StringIO()
    w = csv.writer(b)
    for q in sarlavha_qatorlari:
        w.writerow(q)
    if jadval_qatorlari:
        w.writerow(list(jadval_qatorlari[0].keys()))
        for q in jadval_qatorlari:
            w.writerow([re.sub(r"<[^>]+>", "", str(x)) for x in q.values()])
    return b.getvalue().encode("utf-8-sig")


NAMUNA1 = "Talabalar universitetda kompyuter lingvistikasini o'rganadilar. Ustoz ularga ulkan bilim berdi."
NAMUNA2 = "Talaba universitetda kompyuter lingvistikasi fanini o'rganadi. O'qituvchi talabalarga katta ilm berdi."


def namuna_qoy():
    st.session_state["matn1"], st.session_state["matn2"] = NAMUNA1, NAMUNA2
    st.session_state["hisoblandi"] = True


def tozala():
    st.session_state["matn1"] = st.session_state["matn2"] = ""
    st.session_state["hisoblandi"] = False


# =============================================================================
# 6. SAHIFALAR
# =============================================================================

def karta(nom, rang="kok"):
    """Rangli yuqori chiziqli oq kartochka (box)."""
    return st.container(border=True, key=f"karta_{rang}_{nom}")


def sahifa_bosh(P, s: Sozlama, translit):
    N = s.N
    bosiladigan_infoboxlar([
        ("papka", "moviy", "Korpus hujjatlari", N,
         "ichki korpus" if s.ortacha_idf else "korpus/ papkasi", "indeks"),
        ("hujjat", "yashil", "Lug'atdagi so'zlar", f"{len(P.LUG.sozlar):,}".replace(",", " "),
         "lemmatizator lug'ati", "indeks"),
        ("kitob", "sariq", "Sinonim guruhlari",
         len(sinonim_xaritasi(P, st.session_state["sinonim_matn"], s.tz_matn, s.avto)[1]),
         "sinonimlar.txt", "sinonim"),
        ("kalit", "qizil", "Tuzatish qoidalari",
         sum(len(x) for x in tuzatish_qoidalari(P, s.tz_matn)), "lemma_tuzatish.txt", "tuzatish"),
    ])
    ngram_nomi = {(1,): "unigramma", (2,): "bigramma", (1, 2): "uni + bigramma"}[s.ngram]
    eslatma(f"Joriy sozlamalar: <b>{e(s.asos.lower())}</b> · <b>{ngram_nomi}</b> · <b>{s.vazn}</b> · "
            f"IDF manbai: <b>{'ichki korpus' if s.ortacha_idf else 'korpus/ papkasi'}</b>. "
            "Sozlamalarni chap menyudagi «Sozlamalar» bo'limida o'zgartirish mumkin.")

    chap, ong = st.columns(2, gap="medium")
    with chap:
        with karta("tezkor", "kok"):
            box_sarlavha("Tezkor solishtirish", "qidiruv")
            st.session_state.setdefault("tez1", "Talabalar universitetda kompyuter lingvistikasini o'rganadilar.")
            st.session_state.setdefault("tez2", "Talaba universitetda kompyuter lingvistikasi fanini o'rganadi.")
            st.text_input("1-gap", key="tez1", placeholder="1-gapni yozing")
            st.text_input("2-gap", key="tez2", placeholder="2-gapni yozing")
            if st.button("Solishtirish", type="primary", key="tez_btn"):
                a, b = (tayyorla(st.session_state[k], translit)[0] for k in ("tez1", "tez2"))
                ta, tb = tahlil_qil(P, a, s), tahlil_qil(P, b, s)
                if ta["sozlar"] and tb["sozlar"]:
                    natija_kartochkasi(solishtir(birliklar(ta, s), birliklar(tb, s), s)["foiz"],
                                       "Batafsil tahlil: «Ikki matn» bo'limi")
                else:
                    eslatma("Ikkala gapni ham kiriting.")
    with ong:
        with karta("qanday", "binafsha"):
            box_sarlavha("Tizim qanday ishlaydi", "grafik")
            qadamlar = [
                "Matn tozalanadi: kichik harf, tutuq belgilari, kirill → lotin.",
                "Har bir so'z lemmatizator orqali lemmaga keltiriladi (kitoblarni → kitob).",
                "Sinonimlar bitta lemmaga tenglashtiriladi, lemma xatolari tuzatiladi.",
                "Har bir matn TF-IDF vektoriga aylantiriladi: TF = n / jami, IDF = ln(N / DF).",
                "Ikki vektor orasidagi burchak kosinusi hisoblanadi: cos = A·B / (‖A‖·‖B‖).",
                "Natija 0% dan 100% gacha foizda chiqariladi.",
            ]
            st.markdown("".join(f"<div class='qadam'><div class='n'>{i}</div><div>{e(q)}</div></div>"
                                for i, q in enumerate(qadamlar, 1)), unsafe_allow_html=True)


def sahifa_ikki_matn(P, s: Sozlama, translit):
    chap, ong = st.columns(2, gap="medium")
    for idx, ustun in ((1, chap), (2, ong)):
        with ustun:
            with karta(f"matn{idx}", "kok"):
                box_sarlavha(f"{idx}-matn", "hujjat")
                st.text_area(f"{idx}-matn", key=f"matn{idx}", height=220, label_visibility="collapsed",
                             placeholder=f"{idx}-gapni yoki matnni kiriting (lotin yoki kirill)")
                st.file_uploader("Fayldan yuklash (.txt, .docx, .xlsx)", type=["txt", "docx", "xlsx"],
                                 key=f"fayl{idx}", on_change=fayl_yuklanganda, args=(idx,))
                if st.session_state.get(f"xato{idx}"):
                    eslatma("Faylni o'qib bo'lmadi: " + e(st.session_state.pop(f"xato{idx}")), "xato")

    b1, b2, b3, _ = st.columns([2.2, 1.3, 1, 3])
    if b1.button("O'xshashlikni hisoblash", type="primary", width="stretch"):
        st.session_state["hisoblandi"] = True
    b2.button("Namuna matn", on_click=namuna_qoy, width="stretch")
    b3.button("Tozalash", on_click=tozala, width="stretch")

    if not st.session_state.get("hisoblandi"):
        return
    m1, m2 = st.session_state.get("matn1", ""), st.session_state.get("matn2", "")
    if not m1.strip() or not m2.strip():
        eslatma("Iltimos, ikkala matnni ham kiriting.")
        return

    (m1, k1), (m2, k2) = tayyorla(m1, translit), tayyorla(m2, translit)
    t1, t2 = tahlil_qil(P, m1, s), tahlil_qil(P, m2, s)
    if not t1["sozlar"] or not t2["sozlar"]:
        eslatma("Matnlarda so'z topilmadi.")
        return
    b1, b2 = birliklar(t1, s), birliklar(t2, s)
    r = solishtir(b1, b2, s)

    s_shakl = variant(s, asos="So'z shakli", ngram=(1,), sinonim_yoq=False, avto=False, tz_matn="")
    foiz_shakl = solishtir(birliklar(t1, s_shakl), birliklar(t2, s_shakl), s_shakl)["foiz"]
    s_sinonimsiz = variant(s, sinonim_yoq=False)
    foiz_sinonimsiz = solishtir(birliklar(t1, s_sinonimsiz), birliklar(t2, s_sinonimsiz),
                                s_sinonimsiz)["foiz"] if s.asos == "Lemma" else r["foiz"]
    umumiy = set(b1) & set(b2)
    jac = round(jaccard(set(b1), set(b2)) * 100, 2)
    ulush = ulush_jadvali(r["v1"], r["v2"])
    foiz = r["foiz"]

    ngram_nomi = {(1,): "unigramma", (2,): "bigramma", (1, 2): "uni + bigramma"}[s.ngram]
    natija_kartochkasi(foiz, f"Kosinus o'xshashlik · {s.asos.lower()} · {ngram_nomi} · "
                             f"{'TF' if r['tf'] else s.vazn}")
    if r["tf"]:
        eslatma("TF-IDF vektorlaridan biri nolga teng bo'ldi (barcha so'zlar korpusning har bir "
                "hujjatida uchraydi). Shuning uchun hisob TF bo'yicha bajarildi.")
    infoboxlar([
        ("foiz", "moviy", "Lemmasiz (so'z shakli)", f"{foiz_shakl:.2f}%",
         f"lemmatizatsiya ta'siri: {foiz - foiz_shakl:+.2f}%"),
        ("kitob", "yashil", "Sinonimlarsiz", f"{foiz_sinonimsiz:.2f}%",
         f"sinonimlar ta'siri: {foiz - foiz_sinonimsiz:+.2f}%"),
        ("kesishma", "sariq", "Jaccard", f"{jac:.2f}%", "umumiy / jami birliklar"),
        ("baza", "qizil", "Umumiy birliklar", len(umumiy), f"1-matn: {len(set(b1))} · 2-matn: {len(set(b2))}"),
    ])

    chap, ong = st.columns(2, gap="medium")
    for idx, ustun, t, jad, kirill in ((1, chap, t1, r["j1"], k1), (2, ong, t2, r["j2"], k2)):
        with ustun:
            with karta(f"tahlil{idx}", "yashil"):
                box_sarlavha(f"{idx}-matn tahlili", "panjara")
                if kirill:
                    st.markdown("<div class='tk'>Matn kirill yozuvidan lotinga o'girildi.</div>",
                                unsafe_allow_html=True)
                st.markdown(belgilangan_matn(t["bolaklar"], {u for g in umumiy for u in g.split(" ")}, s),
                            unsafe_allow_html=True)
                st.markdown("<div class='tk' style='margin:6px 0 4px'>Ko'k rangda — ikkala matnda ham "
                            "uchragan birliklar. So'z ustiga sichqonchani olib borsangiz, lemmasi ko'rinadi.</div>",
                            unsafe_allow_html=True)
                bolim = st.tabs([f"{s.vazn} vektori", "Morfologik tahlil", "So'z turkumlari"])
                with bolim[0]:
                    jadval(jad, sonli=("n", "TF", "DF", "IDF", "TF-IDF"), lem=("birlik",), chiziq="TF-IDF")
                with bolim[1]:
                    jadval([{"so'z": b["t"], "lemma": b["lemma"],
                             "qo'shimchalar": " + ".join(q["q"].lstrip("-") for q in b["qism"]) or "—",
                             "turkum": b["turkum"],
                             "tuzatish": (f"{b['lemma_asl']} → {b['lemma']} ({b['tuzatish']})"
                                          if b.get("tuzatish") else "")} for b in t["sozlar"]],
                           lem=("lemma",))
                with bolim[2]:
                    jadval([{"turkum": k, "soni": v} for k, v in
                            sorted(t["turkum"].items(), key=lambda x: -x[1])],
                           sonli=("soni",), chiziq="soni")

    with karta("ulush", "sariq"):
        box_sarlavha("O'xshashlikka har bir umumiy birlikning hissasi", "grafik")
        if ulush:
            st.markdown("<div class='tk' style='margin-bottom:8px'>Ulushlar yig'indisi umumiy kosinus "
                        "foiziga teng: cos = Σ aₖbₖ / (‖A‖·‖B‖).</div>", unsafe_allow_html=True)
            jadval(ulush, sonli=("1-matn vazni", "2-matn vazni", "ulush, %"), lem=("birlik",),
                   chiziq="ulush, %", balandlik=300)
        else:
            st.markdown("<div class='bosh'>Umumiy birlik yo'q, shuning uchun o'xshashlik 0%.</div>",
                        unsafe_allow_html=True)

    with st.expander("Kosinusni hisoblash bosqichlari"):
        A = r["A"]
        n1, n2 = np.linalg.norm(A[0]), np.linalg.norm(A[1])
        st.markdown(
            "<div class='formula'>"
            "<div><b>TF</b> = birlikning matndagi soni / matndagi jami birliklar</div>"
            f"<div><b>IDF</b> = ln( N / DF ), &nbsp;N = {s.N} (korpusdagi hujjatlar soni)</div>"
            "<div><b>cos(A, B)</b> = (A · B) / (‖A‖ × ‖B‖)</div></div>", unsafe_allow_html=True)
        jadval([{"birlik": k, "A (1-matn)": round(float(a), 4), "B (2-matn)": round(float(b), 4)}
                for k, a, b in zip(r["lugat"], A[0], A[1])],
               sonli=("A (1-matn)", "B (2-matn)"), lem=("birlik",), balandlik=260)
        st.latex(rf"A\cdot B={A[0] @ A[1]:.4f},\quad \|A\|={n1:.4f},\quad \|B\|={n2:.4f}")
        st.latex(rf"\cos={A[0] @ A[1]:.4f}/({n1:.4f}\times{n2:.4f})={r['cos']:.4f}"
                 rf"\;\Rightarrow\;{foiz:.2f}\%")

    st.download_button("Natijani CSV faylga yuklab olish",
                       csv_bayt(ulush, [["Kosinus, %", foiz], ["Lemmasiz, %", foiz_shakl],
                                        ["Sinonimlarsiz, %", foiz_sinonimsiz], ["Jaccard, %", jac],
                                        ["1-matn", m1], ["2-matn", m2], []]),
                       file_name="oxshashlik_natijasi.csv", mime="text/csv")


def sahifa_antiplagiat(P, s: Sozlama, translit):
    FOIZ = "o'xshashlik, %"
    with karta("plagiat", "kok"):
        box_sarlavha("Bitta matnni ko'plab fayllar bilan solishtirish", "qidiruv")
        st.markdown("<div class='tk' style='margin-bottom:8px'>Boshlang'ich qiymat sifatida «Ikki matn» "
                    "bo'limidagi 1-matn olinadi. Uni shu yerda o'zgartirish ham mumkin.</div>",
                    unsafe_allow_html=True)
        if not st.session_state.get("plagiat_matn"):
            st.session_state["plagiat_matn"] = st.session_state.get("matn1", "")
        asosiy = st.text_area("Tekshiriladigan matn", height=150, key="plagiat_matn")
        fayllar = st.file_uploader("Solishtiriladigan fayllar (bir nechtasini birdaniga tanlang)",
                                   type=["txt", "docx", "xlsx"], accept_multiple_files=True,
                                   key="plagiat_fayllar")
        c1, c2 = st.columns([3, 1])
        st.session_state.setdefault("plagiat_chegara", 60)
        chegara = c1.slider("Plagiat chegarasi, %", 10, 100, key="plagiat_chegara")
        c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        bosildi = c2.button("Tekshirish", type="primary", key="plagiat_btn", width="stretch")
    if not bosildi:
        return
    if not asosiy.strip() or not fayllar:
        eslatma("Matnni kiriting va kamida bitta fayl yuklang.")
        return

    b0 = birliklar(tahlil_qil(P, tayyorla(asosiy, translit)[0], s), s)
    natijalar = []
    jarayon = st.progress(0.0, text="Fayllar tekshirilmoqda...")
    for i, f in enumerate(fayllar):
        try:
            b = birliklar(tahlil_qil(P, tayyorla(fayldan_oqish(P, f), translit)[0], s), s)
            r = solishtir(b0, b, s)
            holat = (f"<span class='chip' style='background:{RANGLAR['qizil']}'>Ehtimoliy plagiat</span>"
                     if r["foiz"] >= chegara else
                     f"<span class='chip' style='background:{RANGLAR['yashil']}'>Toza</span>")
            natijalar.append({"fayl": f.name, FOIZ: r["foiz"], "holat": holat,
                              "umumiy birliklar": len(set(b0) & set(b)),
                              "eng muhim umumiy so'zlar": ", ".join(
                                  q["birlik"] for q in ulush_jadvali(r["v1"], r["v2"])[:5])})
        except Exception as x:
            natijalar.append({"fayl": f.name, FOIZ: 0.0,
                              "holat": f"<span class='chip' style='background:{RANGLAR['sariq']}'>Xato</span>",
                              "umumiy birliklar": 0, "eng muhim umumiy so'zlar": str(x)})
        jarayon.progress((i + 1) / len(fayllar), text=f"{i + 1}/{len(fayllar)} fayl tekshirildi")
    jarayon.empty()
    natijalar.sort(key=lambda r: -r[FOIZ])

    eng = natijalar[0]
    natija_kartochkasi(eng[FOIZ], f"Eng yuqori o'xshashlik: {eng['fayl']}")
    shubhali = sum(1 for r in natijalar if r[FOIZ] >= chegara)
    infoboxlar([("papka", "moviy", "Tekshirilgan fayllar", len(natijalar), ""),
                ("ogoh", "qizil", "Chegaradan yuqori", shubhali, f"chegara: {chegara}%"),
                ("foiz", "sariq", "O'rtacha o'xshashlik", f"{np.mean([r[FOIZ] for r in natijalar]):.2f}%", ""),
                ("toza", "yashil", "Toza fayllar", len(natijalar) - shubhali, "")])
    with karta("plagiat_natija", "yashil"):
        box_sarlavha("Natijalar", "grafik")
        jadval(natijalar, sonli=(FOIZ, "umumiy birliklar"), lem=("fayl",), chiziq=FOIZ,
               balandlik=420, html_ustun=("holat",))
    st.download_button("Antiplagiat hisobotini CSV ga yuklab olish", csv_bayt(natijalar),
                       file_name="antiplagiat_hisoboti.csv", mime="text/csv")


def sahifa_gaplar(P, s: Sozlama, translit):
    m1, m2 = st.session_state.get("matn1", ""), st.session_state.get("matn2", "")
    if not m1.strip() or not m2.strip():
        eslatma("Avval <b>Ikki matn</b> bo'limida ikkala matnni kiriting. 1-matnning har bir gapi "
                "2-matnning har bir gapi bilan solishtiriladi.")
        return
    g1 = gaplarga_bol(tayyorla(m1, translit)[0])[:40]
    g2 = gaplarga_bol(tayyorla(m2, translit)[0])[:40]
    b1 = [birliklar(tahlil_qil(P, g, s), s) for g in g1]
    b2 = [birliklar(tahlil_qil(P, g, s), s) for g in g2]

    qatorlar = []
    for i, x in enumerate(b1):
        for j, y in enumerate(b2):
            qatorlar.append({"1-matn gapi": i + 1, "2-matn gapi": j + 1,
                             "foiz": solishtir(x, y, s)["foiz"] if x and y else 0.0,
                             "1-gap": g1[i], "2-gap": g2[j]})
    df = pd.DataFrame(qatorlar)
    m = mavzu()

    with karta("xarita", "kok"):
        box_sarlavha("Gaplar darajasidagi o'xshashlik xaritasi", "panjara")
        st.markdown(f"<div class='tk' style='margin-bottom:8px'>1-matn: {len(g1)} ta gap · 2-matn: "
                    f"{len(g2)} ta gap. Katak ustiga sichqonchani olib borsangiz, gaplar ko'rinadi.</div>",
                    unsafe_allow_html=True)
        asos = alt.Chart(df).encode(
            x=alt.X("2-matn gapi:O", title="2-matn gaplari", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("1-matn gapi:O", title="1-matn gaplari"))
        xarita = asos.mark_rect(stroke=m["panel"], strokeWidth=2, cornerRadius=2).encode(
            color=alt.Color("foiz:Q", scale=alt.Scale(domain=[0, 100], range=[m["input"], RANGLAR["ko'k"]]),
                            title="%"),
            tooltip=["1-gap", "2-gap", alt.Tooltip("foiz:Q", title="o'xshashlik, %", format=".2f")])
        raqam = asos.mark_text(fontSize=11).encode(
            text=alt.Text("foiz:Q", format=".0f"),
            color=alt.condition("datum.foiz > 55", alt.value("white"), alt.value(m["ink"])))
        st.altair_chart(grafik_mavzu((xarita + raqam).properties(height=max(250, 34 * len(g1)))),
                        width="stretch")

    with karta("juftlar", "yashil"):
        box_sarlavha("Eng o'xshash gap juftliklari", "qidiruv")
        st.session_state.setdefault("gap_chegara", 50)
        chegara = st.slider("Chegara, %", 0, 100, key="gap_chegara")
        juft = df[df["foiz"] >= chegara].sort_values("foiz", ascending=False)
        st.markdown(f"<div class='yorliq'>{chegara}% dan yuqori: {len(juft)} ta juftlik</div>",
                    unsafe_allow_html=True)
        jadval([{"o'xshashlik, %": q["foiz"], "1-matn gapi": q["1-gap"], "2-matn gapi": q["2-gap"]}
                for q in juft.to_dict("records")], sonli=("o'xshashlik, %",), balandlik=420)


@st.cache_resource(show_spinner=False, max_entries=6)
def birlik_statistikasi(_ix, tur, kalit):
    """Har bir lemma / so'z shakli: jami uchrash, gaplar soni, hujjatlar soni (DF)."""
    gaplar = _ix["gaplar"]
    qatorlar = []
    for k, post in _ix[tur].items():
        qatorlar.append({"birlik": k, "jami": sum(post.values()), "gaplar": len(post),
                         "hujjatlar (DF)": len({gaplar[g][0] for g in post})})
    qatorlar.sort(key=lambda r: (-r["jami"], r["birlik"]))
    return qatorlar


def gapni_belgila(P, matn, maqsad, tur, s):
    """Gapdagi qidirilgan lemma / shakllarni ko'k rang bilan belgilaydi."""
    natija, i = [], 0
    for m in P.SOZ_RE.finditer(matn):
        natija.append(e(matn[i:m.start()]))
        soz = m.group()
        kalit = (lemma_ol(P, soz, s.tz_matn, s.avto) if tur == "lemma" else P.L.normal(soz))
        natija.append(f"<span class='u'>{e(soz)}</span>" if kalit in maqsad else e(soz))
        i = m.end()
    natija.append(e(matn[i:]))
    return "".join(natija)


def gaplar_jadvali(P, ix, gap_idlar, maqsad, tur, s, cheklov=100):
    hujjatlar = ix["hujjatlar"]
    jadval([{"№": n, "hujjat": hujjatlar[ix["gaplar"][g][0]]["nomi"],
             "gap": gapni_belgila(P, ix["gaplar"][g][1][:600], maqsad, tur, s)}
            for n, g in enumerate(sorted(gap_idlar)[:cheklov], 1)],
           sonli=("№",), lem=("hujjat",), html_ustun=("gap",), balandlik=460)
    if len(gap_idlar) > cheklov:
        st.markdown(f"<div class='tk' style='margin-top:6px'>Dastlabki {cheklov} ta gap ko'rsatildi "
                    f"(jami {len(gap_idlar)}).</div>", unsafe_allow_html=True)


def indeks_bolimi(P, ix, tur, s, nom):
    """Lemma yoki so'z shakli indeksi: eng ko'p uchraganlar va bitta birlik bo'yicha qidiruv."""
    kalit = f"{len(ix['gaplar'])}-{ix['tokenlar']}-{tur}"
    chap, ong = st.columns([1, 1.4], gap="medium")
    with chap:
        with karta(f"top_{tur}", "kok"):
            box_sarlavha(f"Eng ko'p uchragan {nom}lar", "grafik")
            statistika = birlik_statistikasi(ix, tur, kalit)
            st.markdown(f"<div class='tk' style='margin-bottom:8px'>Jami: {len(statistika):,} ta {nom}"
                        .replace(",", " ") + "</div>", unsafe_allow_html=True)
            jadval(statistika[:300], sonli=("jami", "gaplar", "hujjatlar (DF)"), lem=("birlik",),
                   chiziq="jami", balandlik=520)
    with ong:
        with karta(f"izla_{tur}", "yashil"):
            box_sarlavha(f"{nom.capitalize()} bo'yicha qidirish", "qidiruv")
            soz = st.text_input(f"So'z kiriting", key=f"ix_soz_{tur}",
                                placeholder="masalan: kitoblarni" if tur == "lemma" else "masalan: kitobni")
            if not soz.strip():
                st.markdown("<div class='bosh'>So'z kiriting: qaysi hujjat va gaplarda uchrashi ko'rsatiladi.</div>",
                            unsafe_allow_html=True)
                return
            w = tayyorla(soz.strip(), True)[0]
            k = lemma_ol(P, w, s.tz_matn, s.avto) if tur == "lemma" else P.L.normal(w)
            post = ix[tur].get(k, {})
            if not post:
                eslatma(f"«{e(k)}» korpusda uchramadi.")
                return
            h_soni = Counter()
            for g, n in post.items():
                h_soni[ix["gaplar"][g][0]] += n
            infoboxlar([
                ("kalit", "moviy", nom.capitalize(), k, f"kiritilgan: {soz.strip()}"),
                ("foiz", "yashil", "Jami uchrash", sum(post.values()), ""),
                ("hujjat", "sariq", "Gaplar", len(post), ""),
                ("papka", "qizil", "Hujjatlar (DF)", len(h_soni), f"N = {len(ix['hujjatlar'])}"),
            ])
            bolim = st.tabs(["Gaplar (konkordans)", "Hujjatlar bo'yicha"])
            with bolim[0]:
                gaplar_jadvali(P, ix, post.keys(), {k}, tur, s)
            with bolim[1]:
                jadval([{"hujjat": ix["hujjatlar"][h]["nomi"], "uchrash": n}
                        for h, n in h_soni.most_common()], sonli=("uchrash",), lem=("hujjat",),
                       chiziq="uchrash", balandlik=420)


def sahifa_indeks(P, s: Sozlama, translit):
    imzo = korpus_imzosi()
    if not imzo:
        eslatma("Indekslash uchun app.py yonida <b>korpus</b> papkasini yarating va unga .txt / .docx "
                "matnlarni joylang.")
        return
    ix = korpus_indeksi(P, imzo, s.tz_matn, s.avto, translit)

    infoboxlar([
        ("papka", "moviy", "Hujjatlar", len(ix["hujjatlar"]), "korpus/ papkasi"),
        ("hujjat", "yashil", "Gaplar", f"{len(ix['gaplar']):,}".replace(",", " "), ""),
        ("panjara", "sariq", "So'z shakllari", f"{len(ix['shakl']):,}".replace(",", " "), ""),
        ("baza", "qizil", "Lemmalar", f"{len(ix['lemma']):,}".replace(",", " "), ""),
    ])
    holat = "diskdagi keshdan yuklandi" if ix.get("keshdan") else f"{ix['vaqt']} s da qurildi"
    c1, c2 = st.columns([5, 1])
    c1.markdown(f"<div class='eslatma info' style='margin:0'>Indeks: <b>{len(ix['shakl']):,}</b> so'z shakli va "
                f"<b>{len(ix['lemma']):,}</b> lemma kaliti, <b>{ix['tokenlar']:,}</b> token · {holat}.</div>"
                .replace(",", " "), unsafe_allow_html=True)
    if c2.button("Qayta qurish", width="stretch", help="Korpus o'zgargan bo'lsa indeksni yangidan quradi"):
        try:
            os.remove(INDEKS_KESH)
        except OSError:
            pass
        korpus_indeksi.clear()
        st.rerun()

    bolimlar = st.tabs(["Qidiruv", "Lemma indeksi", "So'z shakli indeksi", "Hujjatlar"])
    with bolimlar[0]:
        with karta("qidiruv", "kok"):
            box_sarlavha("Gaplarni qidirish", "qidiruv")
            c1, c2 = st.columns([4, 1.3])
            sorov = c1.text_input("So'zlar", key="ix_sorov", label_visibility="collapsed",
                                  placeholder="So'zlarni vergul bilan yozing: pensiya, oylik")
            rejim = c2.radio("Rejim", ["AND", "OR"], key="ix_rejim", horizontal=True,
                             label_visibility="collapsed")
            st.markdown("<div class='tk'>So'zlar lemmaga keltirilib qidiriladi (kitoblarni → kitob). "
                        "<b>AND</b> — barcha so'zlar bor gaplar, <b>OR</b> — kamida bittasi bor gaplar.</div>",
                        unsafe_allow_html=True)
            sozlar = [x.strip() for x in sorov.split(",") if x.strip()]
            if sozlar:
                lemmalar = {lemma_ol(P, tayyorla(x, True)[0], s.tz_matn, s.avto) for x in sozlar}
                toplamlar = [set(ix["lemma"].get(l, {})) for l in lemmalar]
                topildi = (set.intersection(*toplamlar) if rejim == "AND" else set.union(*toplamlar))
                st.markdown(f"<div class='yorliq'>Lemmalar: {e(', '.join(sorted(lemmalar)))} · "
                            f"topilgan gaplar: {len(topildi)}</div>", unsafe_allow_html=True)
                if topildi:
                    gaplar_jadvali(P, ix, topildi, lemmalar, "lemma", s)
                    st.download_button("Natijani CSV ga yuklab olish", csv_bayt(
                        [{"hujjat": ix["hujjatlar"][ix["gaplar"][g][0]]["nomi"], "gap": ix["gaplar"][g][1]}
                         for g in sorted(topildi)]), file_name="qidiruv_natijasi.csv", mime="text/csv")
    with bolimlar[1]:
        indeks_bolimi(P, ix, "lemma", s, "lemma")
    with bolimlar[2]:
        indeks_bolimi(P, ix, "shakl", s, "so'z shakli")
    with bolimlar[3]:
        with karta("hujjatlar", "kok"):
            box_sarlavha("Korpus hujjatlari", "papka")
            jadval([{"№": i, "hujjat": h["nomi"], "gaplar": h["gaplar"], "tokenlar": h["tokenlar"],
                     "fayl": h["fayl"]} for i, h in enumerate(ix["hujjatlar"], 1)],
                   sonli=("№", "gaplar", "tokenlar"), lem=("hujjat",), chiziq="tokenlar", balandlik=560)


def sahifa_sinonimlar(P, s: Sozlama, translit):
    chap, ong = st.columns(2, gap="medium")
    with chap:
        with karta("sinonim", "kok"):
            box_sarlavha("Sinonimlar lug'ati", "kitob")
            st.markdown("<div class='tk' style='margin-bottom:8px'>Har bir qatorda bir guruh, so'zlar "
                        "vergul bilan ajratiladi. Guruhdagi barcha so'zlar birinchi so'zga tenglashtiriladi "
                        "va lemmatizator orqali lemmaga keltiriladi.</div>", unsafe_allow_html=True)
            st.text_area("Sinonimlar", key="sinonim_matn", height=340, label_visibility="collapsed")
            if st.button("sinonimlar.txt fayliga saqlash", type="primary"):
                with open(SINONIM_FAYL, "w", encoding="utf-8") as f:
                    f.write(st.session_state["sinonim_matn"])
                eslatma("Saqlandi.", "info")
    with ong:
        with karta("sinonim_guruh", "yashil"):
            _, guruhlar = sinonim_xaritasi(P, st.session_state["sinonim_matn"], s.tz_matn, s.avto)
            box_sarlavha(f"Lemmaga keltirilgan guruhlar ({len(guruhlar)} ta)", "baza")
            jadval([{"asosiy lemma": g[0], "sinonimlar": ", ".join(g[1:])} for g in guruhlar],
                   lem=("asosiy lemma",), balandlik=420)


def sahifa_tuzatish(P, s: Sozlama, translit):
    chap, ong = st.columns(2, gap="medium")
    with chap:
        with karta("tuzatish", "kok"):
            box_sarlavha("Lemma xatolarini tuzatish", "kalit")
            st.markdown(
                "<div class='tk'>Lemmatizator ba'zan o'zakning bir qismini qo'shimcha deb kesadi "
                "(muallim → muall, bola → bol). Tuzatish ikki usulda ishlaydi:</div>"
                "<div class='formula' style='margin-top:8px'>"
                "<div><b>Avtomatik</b> — lemma korpus lug'atida yo'q, lekin lemma + kesilgan qo'shimcha "
                "lug'atda bor bo'lsa (yaxsh yo'q, yaxshi bor), lemma tiklanadi.</div>"
                "<div><b>Qo'lda</b> — kesilmasligi kerak bo'lgan asos so'z (bola) yoki aniq moslash "
                "(so'z = lemma, masalan: dedi = de).</div></div>", unsafe_allow_html=True)
            st.text_area("Tuzatishlar", key="tuzatish_matn", height=220, label_visibility="collapsed")
            if st.button("lemma_tuzatish.txt fayliga saqlash", type="primary"):
                with open(TUZATISH_FAYL, "w", encoding="utf-8") as f:
                    f.write(st.session_state["tuzatish_matn"])
                eslatma("Saqlandi.", "info")
    with ong:
        with karta("sinov", "yashil"):
            box_sarlavha("Tekshirib ko'rish", "qidiruv")
            st.session_state.setdefault("tuzatish_sinov", "muallim yaxshi bolalar o'qituvchilarga kitoblarni")
            sinov = st.text_input("So'zlarni yozing", key="tuzatish_sinov")
            qatorlar = []
            for soz in sinov.split():
                w = P.L.normal(soz)
                asl, qism, _ = P.L.lemma(w, P.LUG)
                yangi, tur = lemma_tuzat(P, w, asl, qism, s.tz_matn, s.avto)
                qatorlar.append({"so'z": soz, "lemmatizator": asl, "tuzatilgan": yangi,
                                 "tuzatish turi": tur or "—"})
            jadval(qatorlar, lem=("tuzatilgan",))


# =============================================================================
# 7. ASOSIY DASTUR
# =============================================================================

SAHIFALAR = {
    "bosh": (":material/home:", "Bosh sahifa", "umumiy ma'lumot va tezkor solishtirish", sahifa_bosh),
    "ikki": (":material/compare_arrows:", "Ikki matn", "ikki matnning kosinus o'xshashligi", sahifa_ikki_matn),
    "plagiat": (":material/plagiarism:", "Antiplagiat", "matnni ko'plab fayllar bilan solishtirish",
                sahifa_antiplagiat),
    "gaplar": (":material/grid_on:", "Gaplar xaritasi", "gaplar darajasidagi o'xshashlik", sahifa_gaplar),
    "indeks": (":material/database:", "Indekslash", "korpus indeksi, konkordans va qidiruv", sahifa_indeks),
    "sinonim": (":material/menu_book:", "Sinonimlar", "sinonimlar lug'atini tahrirlash", sahifa_sinonimlar),
    "tuzatish": (":material/build:", "Lemma tuzatish", "lemmatizator xatolarini tuzatish", sahifa_tuzatish),
}

# Sahifa almashganda ham saqlanib qolishi kerak bo'lgan maydonlar
SAQLANADIGAN = ("ix_sorov", "ix_rejim", "ix_soz_lemma", "ix_soz_shakl", "matn1", "matn2", "sinonim_matn", "tuzatish_matn", "plagiat_matn", "tez1", "tez2",
                "tuzatish_sinov", "plagiat_chegara", "gap_chegara", "hisoblandi",
                "s_asos", "s_ngram", "s_vazn", "s_manba", "s_translit", "s_sinonim", "s_avto", "tungi")


def mavzu_faylini_yarat():
    yol = os.path.join(PAPKA, ".streamlit", "config.toml")
    if os.path.exists(yol):
        return
    try:
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        with open(yol, "w", encoding="utf-8") as f:
            f.write('[theme]\nbase = "light"\nprimaryColor = "#3c8dbc"\nbackgroundColor = "#ecf0f5"\n'
                    'secondaryBackgroundColor = "#ffffff"\ntextColor = "#333333"\nfont = "sans serif"\n\n'
                    '[client]\ntoolbarMode = "minimal"\n\n[browser]\ngatherUsageStats = false\n')
    except OSError:
        pass


def main():
    st.set_page_config(page_title="Kosinus Tahlil", layout="wide", initial_sidebar_state="expanded")
    for k in SAQLANADIGAN:                       # sahifa almashganda qiymatlar o'chib ketmasin
        if k in st.session_state:
            st.session_state[k] = st.session_state[k]
    mavzu_faylini_yarat()
    css_qosh()

    P = lemmatizatorni_yuklash()
    if P is None:
        eslatma("Lemmatizator topilmadi. Lemmatizator faylini <b>panel.py</b> nomi bilan app.py "
                "joylashgan papkaga qo'ying va sahifani yangilang.", "xato")
        st.stop()
    st.session_state.setdefault("sinonim_matn", sinonim_matnini_oqish())
    st.session_state.setdefault("tuzatish_matn", tuzatish_matnini_oqish())

    # ---------------- Yon menyu ----------------
    imzo = korpus_imzosi()
    with st.sidebar:
        st.markdown("<div class='sb-logo'>Kosinus<b>Tahlil</b></div>"
                    "<div class='sb-sarlavha'>ASOSIY MENYU</div>", unsafe_allow_html=True)
        sahifa = st.radio("Menyu", list(SAHIFALAR), key="sahifa", label_visibility="collapsed",
                          format_func=lambda k: f"{SAHIFALAR[k][0]}&nbsp;&nbsp;{SAHIFALAR[k][1]}")
        with st.expander(":material/tune: Sozlamalar"):
            asos = st.radio("Vektor birligi", ["Lemma", "So'z shakli"], key="s_asos",
                            help="Lemma: kitoblar, kitobni → kitob. So'z shakli: o'zgarishsiz.")
            ngram_nomi = st.radio("N-gramma", ["Unigramma (1 so'z)", "Bigramma (2 so'z)", "Ikkalasi (1+2)"],
                                  key="s_ngram", help="Bigramma so'zlar tartibini ham hisobga oladi.")
            ngram = {"U": (1,), "B": (2,), "I": (1, 2)}[ngram_nomi[0]]
            vazn = st.radio("Vazn", ["TF-IDF", "TF"], key="s_vazn")
            manba_nomi = st.radio("IDF manbai", [f"Ichki korpus (N={P.HUJJAT['N']})",
                                                 f"korpus/ papkasi (N={len(imzo)})"],
                                  key="s_manba", disabled=not imzo,
                                  help="korpus/ papkasidagi matnlardan DF haqiqiy hisoblanadi.")
            manba = "korpus" if (imzo and manba_nomi.startswith("korpus")) else "ichki"
            for k in ("s_translit", "s_sinonim", "s_avto"):
                st.session_state.setdefault(k, True)
            translit = st.checkbox("Kirill → lotin", key="s_translit")
            sinonim_yoq = st.checkbox("Sinonimlar", key="s_sinonim", disabled=asos != "Lemma")
            avto = st.checkbox("Lemma avto-tuzatish", key="s_avto")
            if manba == "ichki" and 2 in ngram:
                st.markdown("<div class='tk'>Ichki korpusda bigramma DF yo'q: IDF so'zlar IDF larining "
                            "o'rtachasi sifatida olinadi.</div>", unsafe_allow_html=True)

    s = sozlama_yasash(P, asos, ngram, vazn, sinonim_yoq, manba,
                       st.session_state["tuzatish_matn"], avto,
                       st.session_state["sinonim_matn"], translit)

    # ---------------- Yuqori panel ----------------
    st.markdown(f"<div class='topbar'><div class='o'><b>KOMPYUTER LINGVISTIKASI</b>"
                f"<span>{s.N} hujjat · {len(P.LUG.sozlar):,} so'z · kosinus o'xshashlik</span></div></div>"
                .replace(",", " "), unsafe_allow_html=True)
    belgi, nomi, izoh, funksiya = SAHIFALAR[sahifa]
    with st.container(key="yolbar"):
        c1, c2 = st.columns([4, 1])
        c1.markdown(f"<div class='yol'>{ikonka('uy')} Bosh sahifa"
                    + (f" <span class='s'>/</span> <span class='s'>{e(nomi)}</span>" if sahifa != "bosh" else "")
                    + "</div>", unsafe_allow_html=True)
        c2.toggle("Tungi rejim", key="tungi")
    st.markdown(f"<div class='sahifa-sarlavha'>{e(nomi)}<small>{e(izoh)}</small></div>",
                unsafe_allow_html=True)

    funksiya(P, s, translit)


if __name__ == "__main__":
    main()
