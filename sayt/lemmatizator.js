/* =====================================================================
   O'zbek tili lemmatizatori — panel.py ichidagi Python lemmatizatorining
   JavaScript'ga aynan ko'chirilgan nusxasi (qoidalar va tartib bir xil).
     OT:   o'zak + [ko'plik] + [egalik] + [kelishik] + [yuklama]        kitob+lar+imiz+dan -> kitob
     FE'L: o'zak + [nisbat] + [bo'lishsizlik] + [zamon] + [shaxs-son] + [yuklama]   ayt+ma+ydi+mi -> ayt
   Foydalanish:  const L = Lemmatizator(lugat);  L.lemma("kitoblarimizdan") -> ["kitob", [...], "ot"]
   ===================================================================== */
"use strict";
function Lemmatizator(D) {
  const YUKLAMA = ["dir", "gina", "kina", "qina", "mi", "ku", "ki", "yoq", "oq", "u", "yu"];
  const CHIZIQCHA_YUKLAMA = new Set([...YUKLAMA, "chi", "da", "ya"]);
  const IKKI_HARFLI_OT = new Set(["uy", "oy", "ot", "it", "ip", "er", "ko"]);
  const UNLIDAN_KEYIN = new Set(["m", "ng", "si", "miz", "ngiz", "lari"]);
  const UNDOSHDAN_KEYIN = new Set(["im", "ing", "i", "imiz", "ingiz", "lari"]);
  const KELISHIK = ["gacha", "kacha", "qacha", "dagi", "ning", "dan", "dek", "day", "niki", "ni", "ga", "ka", "qa", "da", "cha"];
  const EGALIK = ["ingiz", "ngiz", "imiz", "miz", "lari", "ing", "ng", "im", "si", "m", "i"];
  const EGALIK_S = new Set(EGALIK);
  const KOPLIK = ["lar"];
  const SHAXS = ["sizlar", "sanlar", "ingiz", "ngiz", "man", "san", "miz", "siz", "lar", "ing", "ng", "m", "k", "sin", "in", "gin", "kin", "qin"];
  const ZAMON = ["ayotgan", "yotgan", "ayotib", "yotib", "ayotir", "yotir", "ayap", "yap", "moqchi", "moqda", "moq", "adigan", "ydigan",
    "digan", "guncha", "kuncha", "gancha", "ganda", "gani", "gach", "kach", "qach", "gan", "kan", "qan", "ajak", "ydi", "adi", "ardi",
    "rdi", "ibdi", "bdi", "di", "ti", "mish", "gay", "kay", "qay", "ib", "b", "sa", "ar", "r", "ay", "a", "y", "mas", "ish", "sh",
    "uv", "v", "ganlik"];
  const INKOR = ["ma"], DAVOMIYLIK = ["aver", "yaver"], NISBAT = ["ish", "sh"];
  const ISTISNO = {
    "meni": "men", "menga": "men", "mening": "men", "mendan": "men", "menda": "men", "mendek": "men", "menday": "men",
    "seni": "sen", "senga": "sen", "sening": "sen", "sendan": "sen", "senda": "sen",
    "uni": "u", "unga": "u", "uning": "u", "undan": "u", "unda": "u", "ular": "u",
    "ularni": "u", "ularga": "u", "ularning": "u", "ulardan": "u", "ularda": "u",
    "buni": "bu", "bunga": "bu", "buning": "bu", "bundan": "bu", "bunda": "bu", "bular": "bu", "bularni": "bu", "bularning": "bu",
    "shuni": "shu", "shunga": "shu", "shuning": "shu", "shundan": "shu", "shunda": "shu", "shular": "shu", "shularni": "shu",
    "og'zi": "og'iz", "og'zim": "og'iz", "og'zini": "og'iz", "og'ziga": "og'iz",
    "burni": "burun", "burnim": "burun", "o'g'li": "o'g'il", "o'g'lim": "o'g'il",
    "o'g'lini": "o'g'il", "o'g'liga": "o'g'il", "o'g'illari": "o'g'il",
    "ko'ngli": "ko'ngil", "ko'nglim": "ko'ngil", "ko'nglini": "ko'ngil",
    "shahri": "shahar", "shahrimiz": "shahar", "shahrida": "shahar",
    "singlisi": "singil", "singlim": "singil", "qorni": "qorin", "bo'yni": "bo'yin",
    "ismi": "ism", "ismim": "ism", "qismi": "qism", "fikri": "fikr", "fikrim": "fikr",
    "dedi": "de", "deb": "de", "degan": "de", "deydi": "de", "dedim": "de", "deya": "de", "dey": "de", "deyman": "de", "desa": "de",
  };
  const UNLI = new Set("aeiou");
  for (const oz of ["old", "ost", "ust", "yon", "tag", "ora", "o'rta", "orqa"])
    for (const eg of (UNLI.has(oz.at(-1)) ? ["si", "m", "ng", "miz", "ngiz", "lari"] : ["i", "im", "ing", "imiz", "ingiz", "lari"]))
      for (const ke of ["", "da", "ga", "dan", "ni", "dagi", "ning"])
        if (!(oz + eg + ke in ISTISNO)) ISTISNO[oz + eg + ke] = oz;
  for (const o of ["m", "ng", "k", "ngiz", "lar", "ngizlar"]) if (!("edi" + o in ISTISNO)) ISTISNO["edi" + o] = "edi";
  for (const o of ["man", "san", "miz", "siz", "lar"]) if (!("ekan" + o in ISTISNO)) ISTISNO["ekan" + o] = "ekan";
  const OZGARMAS = new Set(`bilan uchun kabi keyin oldin hali endi ammo lekin va ham yoki chunki agar hatto faqat
    balki yana juda eng hech har mana ana hozir doim birga emas edi ekan emish ekanligi
    yo'q bor kerak mumkin qadar sari tomon orqali bo'yicha haqida singari xuddi go'yo
    nega nima qanday qancha qachon qayerda kim hamma barcha butun bir ikki uch to'rt
    besh olti yetti sakkiz to'qqiz o'n yuz ming yana tag'in allaqachon baribir albatta
    dollar aksincha biroq beri hamda shuningdek shunday bunday shuncha buncha shunaqa bunaqa qanaqa o'sha bu shu`.split(/\s+/));
  const OLMOSH_OZAK = { "shun": "shu", "bun": "bu", "un": "u" };
  const UNLI_TUSHISHI = { "singl": "singil", "o'g'l": "o'g'il", "og'z": "og'iz", "burn": "burun",
    "ko'ngl": "ko'ngil", "shahr": "shahar", "qorn": "qorin", "bo'yn": "bo'yin" };
  const OT_YASOVCHI = ["ayotganlik", "yotganlik", "ganlik", "kanlik", "qanlik", "ayotganlig", "yotganlig", "ganlig", "kanlig", "qanlig",
    "ayotgan", "yotgan", "adigan", "ydigan", "digan", "gan", "kan", "qan", "ish", "sh", "moq", "uv", "v", "gani", "mas"];
  const ICHKI_ZAMON = { "di": ["ar", "r", "mas", "gan", "kan", "qan", "yotgan", "ayotgan", "ib", "b", "moqchi", "yotar"],
    "ti": ["yap", "ayap"], "mish": ["ar", "r", "gan", "ib", "b"], "kan": ["ar", "r", "gan", "yap", "ayap", "mas", "moqda"] };

  // ---------- Lug'at ----------
  const sozlar = new Map(Object.entries(D.sozlar));                  // so'z -> korpusdagi soni
  const ot = new Set([...sozlar.keys(), ...D.ot_qoshimcha]);
  const fel = new Set(D.fel);
  const oila = new Map(Object.entries(D.oila));
  for (const w of D.oila_bir) oila.set(w, 1);
  const soni = w => sozlar.get(w) || 0;
  const otOzakmi = s => s.length >= 2 && !s.endsWith("'") && ot.has(s);
  const felOzakmi = s => s.length >= 2 && !s.endsWith("'") && fel.has(s);

  // ---------- Qo'shimcha ajratish ----------
  function ajrat(soz, qoshimchalar, min = 2) {
    const r = [];
    for (const q of qoshimchalar) if (soz.endsWith(q) && soz.length - q.length >= min) r.push([soz.slice(0, -q.length), q]);
    return r;
  }
  function bosqich(v, qoshimchalar, majburiy = false, min = 2) {
    const yangi = majburiy ? [] : v.slice();
    for (const [ozak, qism] of v) for (const [o, q] of ajrat(ozak, qoshimchalar, min)) yangi.push([o, [q, ...qism]]);
    return yangi;
  }
  function almashinuv(ozak) {
    if (ozak.endsWith("lig")) return ozak.slice(0, -3) + "lik";
    if (ozak.endsWith("g'") && otOzakmi(ozak.slice(0, -2) + "q")) return ozak.slice(0, -2) + "q";
    if (ozak.endsWith("g") && otOzakmi(ozak.slice(0, -1) + "k")) return ozak.slice(0, -1) + "k";
    return ozak;
  }
  function otTahlili(soz) {
    let v = [[soz, []]];
    v = bosqich(v, YUKLAMA);
    v = bosqich(v, KELISHIK);
    v = bosqich(v, EGALIK).filter(([o, q]) => !q.length || !EGALIK_S.has(q[0]) || o === "" ||
      (UNLI.has(o.at(-1)) ? UNLIDAN_KEYIN : UNDOSHDAN_KEYIN).has(q[0]) ||
      ((o.endsWith("g") || o.endsWith("g'")) && UNDOSHDAN_KEYIN.has(q[0])));
    v = bosqich(v, KOPLIK);
    const natija = [];
    for (const [ozak, qism] of v) {
      if (!qism.length) continue;
      const o = almashinuv(ozak);
      if (o.endsWith("lik") && ozak.endsWith("lig") && o.length >= 6) natija.push([o, qism, "ot"]);
      else if (otOzakmi(o) && (o.length >= 3 || IKKI_HARFLI_OT.has(o))) natija.push([o, qism, "ot"]);
      for (const [fo, fq] of felTahlili(ozak, true)) natija.push([fo, [...fq, ...qism], "fe'l"]);
    }
    return natija;
  }
  function felTahlili(soz, faqatOtYasovchi = false) {
    let v = [[soz, []]];
    if (!faqatOtYasovchi) {
      v = bosqich(v, YUKLAMA);
      v = bosqich(v, SHAXS);
      v = bosqich(v, ZAMON, true, 1);
      const ikkinchi = [];
      for (const [ozak, qism] of v) for (const [o, q] of ajrat(ozak, ICHKI_ZAMON[qism[0]] || [], 1)) ikkinchi.push([o, [q, ...qism]]);
      v = v.concat(ikkinchi);
    } else v = bosqich(v, OT_YASOVCHI, true, 1);
    v = bosqich(v, INKOR, false, 1);
    v = bosqich(v, DAVOMIYLIK, false, 2);
    const natija = [];
    for (const [ozak, qism] of v) {
      if (!qism.length) continue;
      if (felOzakmi(ozak)) natija.push([ozak, qism, "fe'l"]);
      for (const [no, n] of ajrat(ozak, NISBAT, 2)) if (felOzakmi(no)) natija.push([no, [n, ...qism], "fe'l"]);
    }
    return natija;
  }
  const YANGI = { "Ş": "Sh", "ş": "sh", "Ç": "Ch", "ç": "ch", "Ö": "O'", "ö": "o'", "Ğ": "G'", "ğ": "g'",
    "Ŏ": "O'", "ŏ": "o'", "Ḡ": "G'", "ḡ": "g'", "Ñ": "Ng", "ñ": "ng" };      // yangi alifbo -> joriy
  const normal = s => s.normalize("NFC").replace(/[ŞşÇçÖöĞğŎŏḠḡÑñ]/g, c => YANGI[c]).replace(/[‘’ʻʼ`´]/g, "'").toLowerCase();

  function lemma(soz) {                      // -> [lemma, [qo'shimchalar], turkum]
    const s = normal(soz);
    if (s.includes("-")) {
      const i = s.lastIndexOf("-"), bosh = s.slice(0, i), oxir = s.slice(i + 1);
      if (CHIZIQCHA_YUKLAMA.has(oxir)) { const [l, q, t] = lemma(bosh); return [l, [...q, "-" + oxir], t]; }
      const [l, q, t] = lemma(oxir);
      if (q.length && t !== "o'zgarmagan") return [bosh + "-" + l, q, t];
      return [s, [], "o'zgarmagan"];
    }
    if (s in ISTISNO) return [ISTISNO[s], [], "istisno"];
    if (OZGARMAS.has(s) || /[\p{Nd}\u00B2\u00B3\u00B9\u2070-\u2079\u2080-\u2089]/u.test(s) || [...s].length <= 2) return [s, [], "o'zgarmagan"];
    for (const [ozak, q] of ajrat(s, YUKLAMA, 2))
      if (OZGARMAS.has(ozak) || ozak in ISTISNO) return [ISTISNO[ozak] ?? ozak, [q], "istisno"];
    let t = otTahlili(s).concat(felTahlili(s));
    t = t.filter(x => !(x[1].length && x[1][0].length === 1 && !UNLI.has(x[1][0]) && soni(x[0] + x[1][0]) > soni(x[0])));
    if (!t.length) return taxminiy(s);
    let eng = t[0], ek = [oila.get(t[0][0]) || 0, t[0][0].length];
    for (const x of t.slice(1)) {
      const k = [oila.get(x[0]) || 0, x[0].length];
      if (k[0] > ek[0] || (k[0] === ek[0] && k[1] > ek[1])) { eng = x; ek = k; }
    }
    const [l, q, tr] = eng;
    if (l in OLMOSH_OZAK) return [OLMOSH_OZAK[l], q, "istisno"];
    if (l in UNLI_TUSHISHI) return [UNLI_TUSHISHI[l], q, "istisno"];
    for (const kop of ["larimiz", "laringiz", "larim", "lari", "lar"])
      if (tr === "ot" && l.endsWith(kop) && l.length - kop.length >= 3) return [l.slice(0, -kop.length), [kop, ...q], tr];
    return [l, q, tr];
  }

  const T_OT = [["mi", "dir", "gina"], ["gacha", "dagi", "ning", "dan", "ni", "ga", "ka", "qa", "da", "cha"],
    ["ingiz", "imiz", "lari", "ngiz", "miz", "ing", "im", "si", "i"], ["lar"]];
  const T_FEL = [["mi", "dir"], ["sizlar", "ingiz", "man", "san", "miz", "siz", "lar", "ng", "m", "k"],
    ["ayotgan", "yotgan", "ayotib", "yotib", "yapti", "ayapti", "moqchi", "moqda", "adigan", "ydigan", "digan", "ganlik", "ganlig",
     "guncha", "gach", "ganda", "gani", "masdan", "maydi", "madi", "magan", "ibdi", "bdi", "ardi", "rdi", "adi", "ydi",
     "gan", "kan", "qan", "moq", "di", "ib", "ish", "sa"], ["ma"]];
  function taxminiy(s) {
    if (s.endsWith("lab") && s.length >= 7) return [s.slice(0, -1), ["b"], "taxminiy"];
    function yech(soz, qatlamlar, majburiy) {
      let qism = [];
      for (let i = 0; i < qatlamlar.length; i++) {
        let topildi = false;
        for (const q of [...qatlamlar[i]].sort((a, b) => b.length - a.length)) {
          const kerak = q.length > 1 ? 3 : 5;
          if (["di", "ib", "gan"].includes(q) && soz.length < 6) continue;
          if (q.startsWith("a") && soz.slice(0, -q.length).endsWith("m")) continue;
          if (soz.endsWith(q) && soz.length - q.length >= kerak) { soz = soz.slice(0, -q.length); qism = [q, ...qism]; topildi = true; break; }
        }
        if (!topildi && i === majburiy) return null;
      }
      return [soz, qism];
    }
    const f = yech(s, T_FEL, 2);
    if (f && f[1].length) return [f[0], f[1], "taxminiy"];
    const o = yech(s, T_OT, null);
    if (o && o[1].length && (o[1].length > 1 || o[1][0].length > 1 || o[0].endsWith("g'") || o[0].endsWith("lig"))) {
      let ozak = o[0];
      if (ozak.endsWith("lig")) ozak = ozak.slice(0, -3) + "lik";
      else if (ozak.endsWith("g'") && ["i", "im", "imiz", "ing", "ingiz"].includes(o[1][0])) ozak = ozak.slice(0, -2) + "q";
      return [ozak, o[1], "taxminiy"];
    }
    return [s, [], "o'zgarmagan"];
  }
  return { lemma, normal, soni, lugatda: w => sozlar.has(w), lugatSoni: sozlar.size };
}
if (typeof module !== "undefined") module.exports = { Lemmatizator };
