"""Holt abends die Zuschauerzahlen der heutigen und gestrigen Spiele beim DFB und schreibt zuschauer.json (GitHub-Ablauf zuschauer.yml).
Bundesliga und 2. Bundesliga: nur Spiele, die in spiele.json stehen. Dazu die Ligaspiele von Bocholt und Duesseldorf.
Den DFB-Pokal fuehrt das DFB-Datencenter nicht. Aufruf: python zuschauer.py"""
import json, re, time
import wow_fussball as w

LIGEN = {"Bundesliga": "bundesliga", "2. Bundesliga": "2-bundesliga"}
ZIEL = "zuschauer.json"

def zahl(link):
    try:
        m = re.search(r"Besucher:\s*([\d.]+)", w.holen(link))
        return int(m.group(1).replace(".", "")) if m else 0
    except Exception as ex:
        print("Fehler", link, ex); return 0
    finally:
        time.sleep(1)

def spielplan(slug, jetzt):
    """[(Anstoss, Heim, Gast, Link)] der Spiele der letzten zwei Tage. Eine leere Antwort ist ein Fehler, damit der Ablauf rot wird."""
    j = w.saison(jetzt)
    h = w.holen(f"https://datencenter.dfb.de/de/competitions/{slug}/seasons/{j}-{j + 1}")
    zeilen, out = h.split('class="c-MatchTable-row"')[1:], []
    if not zeilen: raise SystemExit(f"Kein Spielplan: {slug}")
    for z in zeilen:
        d = re.search(r"(\d{2})\.(\d{2})\.(\d{4})\s+(\d{1,2}:\d{2})", z.split("c-MatchTable-team", 1)[0])
        t = re.findall(r'c-MatchTable-team--(?:home|away)".*?<a [^>]*>([^<]+)</a>', z, re.S)
        l = re.search(r'c-MatchTable-score">\s*<a href="(https://datencenter\.dfb\.de/[^"]+)"', z)
        if not (d and len(t) == 2 and l): continue
        ts = w.berlin(f"{d.group(3)}-{d.group(2)}-{d.group(1)}", d.group(4))
        if faellig(ts, jetzt): out.append((ts, t[0].strip(), t[1].strip(), l.group(1)))
    return out

# Die Zahl steht fruehestens waehrend der zweiten Halbzeit fest.
def faellig(ts, jetzt): return jetzt - 36 * 3600 < ts < jetzt - 3600

def main():
    jetzt = time.time()
    d = json.load(open("spiele.json", encoding="utf-8"))
    try: alt = json.load(open(ZIEL, encoding="utf-8"))["spiele"]
    except Exception: alt = []
    neu = [x for x in alt if x["start"] > jetzt - 3 * 86400]
    bekannt = {x["link"] for x in neu}
    gesucht = [(s["start"], s["heim"], s["gast"], s["link"]) for k in w.VEREINE for s in d.get(k, [])
               if faellig(s["start"], jetzt) and not s.get("besucher") and s["link"].startswith("https://datencenter.dfb.de/")]
    for wb, slug in LIGEN.items():
        if any(s["wettbewerb"] == wb and not s["relive"] and faellig(s.get("anstoss") or s["start"], jetzt) for s in d["spiele"]):
            gesucht += spielplan(slug, jetzt)
    for ts, heim, gast, link in gesucht:
        if link in bekannt: continue
        n = zahl(link)
        print(heim, "-", gast, n or "noch keine Zahl")
        if n: neu.append({"start": ts, "heim": heim, "gast": gast, "link": link, "zahl": n}); bekannt.add(link)
    if neu != alt:
        with open(ZIEL, "w", encoding="utf-8") as f: json.dump({"spiele": neu}, f, ensure_ascii=False, indent=0)

if __name__ == "__main__":
    main()
