"""Hentar «Mest sett» frå Filmoteket og lagrar dei øvste filmane som JSON.

Filmoteket har ikkje noko ope API. Søkjesida hentar filmane med htmx
(POST til /search/results), og tenaren krev ein eingongsnøkkel
(__RequestVerificationToken) som høyrer saman med ein cookie. Skriptet gjer
difor det same som ein nettlesar: hentar søkjesida, les nøkkelen, sender POST
med nøkkel + cookie og plukkar filmane ut av HTML-biten som kjem tilbake.

Berre standardbiblioteket i Python, så GitHub Action treng ingen pakkar.

Bruk: python3 filmoteket.py [utfil.json] [tal filmar]
"""

import html
import http.cookiejar
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://filmoteket.no"
SOKJESIDE = BASE + "/search?search-type=film&sort=mostviewed"
RESULTAT = BASE + "/search/results"
UA = "Tysnes folkebibliotek infoskjerm (biblioteket@tysnes.kommune.no)"

utfil = sys.argv[1] if len(sys.argv) > 1 else "filmoteket.json"
antal = int(sys.argv[2]) if len(sys.argv) > 2 else 10

# Ein «opener» med cookie-krukke: cookiane frå GET blir sende med på POST.
krukke = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(krukke))


def hent(url, data=None, ekstra=None):
    hovud = {"User-Agent": UA, "Accept-Language": "nb-NO,nb;q=0.9,nn;q=0.8"}
    hovud.update(ekstra or {})
    req = urllib.request.Request(url, data=data, headers=hovud)
    with opener.open(req, timeout=30) as svar:
        print(f"{'POST' if data else 'GET '} {url} -> {svar.status}")
        return svar.read().decode("utf-8", errors="replace")


# 1) Søkjesida: gir cookien og det gøymde feltet med nøkkelen.
side = hent(SOKJESIDE)
felt = re.search(r'<input[^>]*name="__RequestVerificationToken"[^>]*>', side)
nokkel = re.search(r'value="([^"]+)"', felt.group(0)).group(1) if felt else ""
print("Eingongsnøkkel funnen:", bool(nokkel))
print("Cookiar:", [c.name for c in krukke])

# 2) POST som htmx gjer det.
skjema = {
    "__RequestVerificationToken": nokkel,
    "search-term": "",
    "page": "1",
    "only-favorites": "",
    "sort": "mostviewed",
    "kat": "",
    "genre": "",
    "search-type": "film",
    "prodyear-from": "",
    "prodyear-to": "",
    "censorship-from": "",
    "censorship-to": "",
}
svar = hent(
    RESULTAT,
    data=urllib.parse.urlencode(skjema).encode(),
    ekstra={
        "Content-Type": "application/x-www-form-urlencoded",
        "HX-Request": "true",
        "HX-Current-URL": SOKJESIDE,
        "Origin": BASE,
        "Referer": SOKJESIDE,
    },
)

# 3) Plukk ut filmkorta: <div class="item film"> … </div>
filmar = []
for bit in svar.split('class="item film"')[1:]:
    lenkje = re.search(r'href="(/film/(\d+))"', bit)
    bilete = re.search(r'<img[^>]*src="([^"]+)"', bit)
    alt = re.search(r'<img[^>]*alt="([^"]*)"', bit)
    if not lenkje:
        continue
    tittel = html.unescape(alt.group(1)) if alt else ""
    tittel = re.sub(r"\s*filmplakat\s*$", "", tittel).strip()
    # Botnfeltet kan ha fleire <div>-ar inni seg, så ta all tekst etter det.
    start = bit.find('class="film-footer"')
    tekst = html.unescape(re.sub(r"<[^>]+>", " ", bit[start:])) if start >= 0 else ""
    aar = re.search(r"\b(19|20)\d{2}\b", tekst)
    minutt = re.search(r"(\d+)\s*min", tekst)
    filmar.append({
        "id": lenkje.group(2),
        "tittel": tittel,
        "url": BASE + lenkje.group(1),
        "bilete": html.unescape(bilete.group(1)) if bilete else "",
        "aar": int(aar.group(0)) if aar else None,
        "minutt": int(minutt.group(1)) if minutt else None,
    })

print(f"Fann {len(filmar)} filmar i svaret ({len(svar)} teikn).")
for i, f in enumerate(filmar[:antal], 1):
    print(f"{i:2}. {f['tittel']} ({f['aar']}, {f['minutt']} min) {f['url']}")

# TEST: korleis ser eitt kort ut, og kva biletstorleikar finst?
forste = svar.split('class="item film"')[1] if filmar else ""
print("--- Første filmkort (rå HTML) ---")
print(forste[:1500])
if filmar and filmar[0]["bilete"].endswith("/sm.webp"):
    print("--- Biletstorleikar ---")
    for storleik in ["xs", "sm", "md", "lg", "xl", "xxl", "original"]:
        url = filmar[0]["bilete"].replace("/sm.webp", f"/{storleik}.webp")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as b:
                print(f"{storleik:9} {b.status} {len(b.read()):>8} byte")
        except Exception as feil:
            print(f"{storleik:9} {feil}")

if not filmar:
    print("--- Byrjinga av svaret, til feilsøking ---")
    print(svar[:3000])
    sys.exit(1)

with open(utfil, "w", encoding="utf-8") as fil:
    json.dump({
        "henta": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kjelde": SOKJESIDE,
        "filmar": filmar[:antal],
    }, fil, ensure_ascii=False, indent=1)
print("Lagra", utfil)
