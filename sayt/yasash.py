# -*- coding: utf-8 -*-
"""
GitHub Pages sayti uchun ma'lumot faylini (sayt/malumot.js) yaratadi.

Brauzerda lemmatizator JavaScript'da ishlaydi (sayt/lemmatizator.js). Unga kerakli lug'at
(so'zlar chastotasi, ot va fe'l o'zaklari, so'z oilalari) panel.py dan olinadi.
Korpus hujjatlari gaplarga ajratilib, matni bilan birga joylanadi.

Ishga tushirish (loyiha papkasida):
    python sayt/yasash.py
    python sayt/yasash.py --korpus-tizimi ../korpus-tizimi/index.html
        (gaplar korpus-tizimi ichidagi korpusdan olinadi — gaplar soni ikkala tizimda bir xil bo'ladi)
"""

import base64
import glob
import json
import os
import re
import sys

ILDIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ILDIZ)
os.chdir(ILDIZ)

import panel as P  # noqa: E402

KORPUS = os.path.join(ILDIZ, "korpus")
CHIQISH = os.path.join(ILDIZ, "sayt", "malumot.js")
GAP_OXIRI = re.compile(r"[.!?…]|\n")

KIRILL = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p",
    "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch",
    "ш": "sh", "щ": "sh", "ъ": "'", "ь": "", "ы": "i", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
UNLILAR = set("аеёиоуўэюяaeiou")


def lotinga(matn):
    if len(re.findall(r"[а-яёўқғҳА-ЯЁЎҚҒҲ]", matn)) <= 0.3 * max(1, len(re.findall(r"\w", matn))):
        return matn
    natija = []
    for i, ch in enumerate(matn):
        k = ch.lower()
        if k == "е":
            old = matn[i - 1].lower() if i > 0 else " "
            lot = "ye" if (not old.isalpha() or old in UNLILAR) else "e"
        elif k in KIRILL:
            lot = KIRILL[k]
        else:
            natija.append(ch)
            continue
        if ch != k and lot:
            lot = lot[0].upper() + lot[1:]
        natija.append(lot)
    return "".join(natija)


def hujjat_nomi(nomi):
    n = os.path.splitext(os.path.basename(nomi))[0]
    n = re.sub(r"\.txt$", "", n)
    n = re.sub(r"^https?_+t\.me_+", "", n)
    n = re.sub(r"_\d{8}_\d{8}.*$", "", n)
    return n or nomi


def korpus_tizimidan(yol):
    """korpus-tizimi/index.html ichidagi korpus: hujjat nomlari va gaplar (bir xil gaplar soni uchun)."""
    s = open(yol, encoding="utf-8").read()
    bosh = s.index('<script type="application/json" id="data">') + len('<script type="application/json" id="data">')
    d = json.loads(s[bosh:s.index("</script>", bosh)])
    hujjatlar = [{"n": hujjat_nomi(n), "f": n, "g": []} for n in d["hujjatlar"]]
    for h, matn in d["gaplar"]:
        hujjatlar[h]["g"].append(lotinga(matn))
    return hujjatlar


def main():
    lug = P.lugat_yuklash(None)
    P.LUG = lug
    sozlar = lug.sozlar
    shakllar = set()

    # 1. Korpus: gaplarga ajratish
    if "--korpus-tizimi" in sys.argv:
        hujjatlar = korpus_tizimidan(sys.argv[sys.argv.index("--korpus-tizimi") + 1])
        fayllar = []
    else:
        fayllar = sorted(glob.glob(os.path.join(KORPUS, "**", "*.txt"), recursive=True))
        hujjatlar = []
    for yol in fayllar:
        with open(yol, "rb") as f:
            matn = P.fayldan_matn(os.path.basename(yol), base64.b64encode(f.read()).decode())
        matn = lotinga(matn)
        gaplar, joriy, bor = [], [], False
        i = 0
        for m in P.SOZ_RE.finditer(matn):
            oraliq = matn[i:m.start()]
            joriy.append(oraliq)
            if GAP_OXIRI.search(oraliq):
                g = "".join(joriy).strip()
                if bor and g:
                    gaplar.append(g)
                joriy, bor = [], False
            soz = m.group()
            joriy.append(soz)
            if any(ch.isalpha() for ch in soz):
                bor = True
                shakllar.add(P.L.normal(soz))
            i = m.end()
        joriy.append(matn[i:])
        g = "".join(joriy).strip()
        if bor and g:
            gaplar.append(g)
        hujjatlar.append({"n": hujjat_nomi(yol), "f": os.path.relpath(yol, KORPUS), "g": gaplar})

    # 2. Lug'at: brauzerdagi lemmatizator (sayt/lemmatizator.js) uchun
    lugat = {
        "sozlar": dict(sozlar),
        "ot_qoshimcha": sorted(lug.ot - set(sozlar)),
        "fel": sorted(lug.fel),
        "oila": {k: v for k, v in lug.oila.items() if v > 1},
        "oila_bir": sorted(k for k, v in lug.oila.items() if v == 1),
    }

    def oqi(nom):
        p = os.path.join(ILDIZ, nom)
        return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

    malumot = {
        "versiya": 1,
        "lugat": lugat,
        "lugat_soni": len(sozlar),
        "hujjatlar": hujjatlar,
        "sinonimlar": oqi("sinonimlar.txt"),
        "tuzatish": oqi("lemma_tuzatish.txt"),
    }
    with open(CHIQISH, "w", encoding="utf-8") as f:
        f.write("window.MALUMOT=")
        json.dump(malumot, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    gap_soni = sum(len(h["g"]) for h in hujjatlar)
    print(f"Tayyor: {CHIQISH}")
    print(f"  hujjatlar: {len(hujjatlar)}, gaplar: {gap_soni}, "
          f"hajm: {os.path.getsize(CHIQISH) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
