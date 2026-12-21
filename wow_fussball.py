"""Liest das Fussballprogramm von wowtv.de und dazn.com, ergaenzt die Anstosszeiten und die Spiele bei Prime Video und schreibt spiele.json.
Anstoss: OpenLigaDB (Bundesliga, 2. Bundesliga, DFB-Pokal), fixturedownload.com (Premier League, Europa League, Conference League), Champions League: 18:45/21:00-Raster.
Wettbewerb: wowtv.de trennt Europa League und Conference League nicht; zugeordnet wird ueber die Spielplaene von fixturedownload.com.
Ein Spiel gilt nur als Premier League, wenn es im Premier-League-Spielplan steht, sonst "Englische Ligen".
DAZN: epg.discovery.indazn.com (oeffentlicher Programmkalender, je Abruf hoechstens 7 Tage).
Prime Video: Datei prime.json (Liste von {"datum": "JJJJ-MM-TT", "anstoss": "HH:MM", "titel": "Heim - Gast", "wettbewerb": "..."}).
Aufruf: python wow_fussball.py <ausgabe.json> [prime.json]"""
import json, re, sys, time, urllib.request, datetime, unicodedata

# Reihenfolge = Vorrang: die genaueste Seite bestimmt den Wettbewerb.
SEITEN = {
    "bundesliga": "Bundesliga",
    "2bundesliga": "2. Bundesliga",
    "premier-league": "Premier League",
    "dfb-pokal": "DFB-Pokal",
    "fussball": None,
    "english-football-league-efl": None,
}
RANG = {k: i for i, k in enumerate(SEITEN)}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

# DAZN: Wettbewerb im Kalender -> Name in der App. Andere Wettbewerbe werden nicht uebernommen.
DAZN_WB = {
    "UEFA Champions League": "Champions League",
    "Bundesliga": "Bundesliga",
    "LALIGA": "LaLiga",
    "Serie A": "Serie A",
    "Ligue 1": "Ligue 1",
    "FA Cup": "FA Cup",
    "Copa Del Rey": "Copa del Rey",
    "Coppa Italia Frecciarossa": "Coppa Italia",
    "Google Pixel Frauen-Bundesliga": "Frauen-Bundesliga",
}
DAZN_TAGE = 21

def holen(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")

def laden(slug):
    return holen(f"https://www.wowtv.de/live-sport/{slug}")

def sammeln(o, slug, out):
    if isinstance(o, str) and o.startswith("{") and "ASSET/LINEAR" in o:
        try: sammeln(json.loads(o), slug, out)
        except Exception: pass
    elif isinstance(o, dict):
        if o.get("type") == "ASSET/LINEAR" and o.get("displayStartTime"):
            subs = [s for g in o.get("genreList", []) for s in g.get("subgenre", [])]
            out.append({"titel": o["title"].strip(), "start": int(o["displayStartTime"]),
                        "dauer": int(o.get("durationSeconds") or 0),
                        "sender": (o.get("channelName") or "").strip(),
                        "genre": (o.get("genre") or "") + " " + " ".join(subs), "seite": slug})
        for v in o.values(): sammeln(v, slug, out)
    elif isinstance(o, list):
        for v in o: sammeln(v, slug, out)

FUSSBALL_GENRE = re.compile(r"DFB-Pokal|Bundesliga|Fu.ball|Premier League|Europa|Conference|EFL|Carabao|Championship", re.I)
KEIN_SPIEL = re.compile(r"^(F1|Formel|MotoGP|Moto[23]|IndyCar|Alle Spiele, alle Tore|Box2Box|Glanzparade|Transfer)", re.I)

def wettbewerb(e):
    g, t, s = e["genre"], e["titel"], e["seite"]
    if "DFB-Pokal" in g or re.search(r"(Achtel|Viertel|Halb)finale", t): return "DFB-Pokal"
    if s == "2bundesliga": return "2. Bundesliga"
    if s == "bundesliga": return "Bundesliga"
    if s == "premier-league" or e["sender"] == "Sky Sport Premier League": return "Premier League"
    if re.search(r"Europa League", g + t, re.I): return "Europa League"
    if re.search(r"Conference", g + t, re.I): return "Conference League"
    if re.search(r"EFL|Carabao|Championship|League One|League Two", g + t, re.I): return "Englische Ligen"
    return SEITEN.get(s)

STOP = {"fc", "sv", "vfl", "vfb", "sc", "tsg", "rb", "afc", "bayer", "1.", "04", "07", "achtelfinale", "re-live:", "-", "the", "week", "match", "of", "tipico", "topspiel", "der", "woche"}
def woerter(t): return {w.strip(",.").lower() for w in t.split()} - STOP

# ---------- Anstosszeiten ----------
def saison(ts):
    d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
    return d.year if d.month >= 7 else d.year - 1

def utc(s):
    return int(datetime.datetime.fromisoformat(s.replace(" ", "T").replace("Z", "+00:00")).timestamp())

def anstoesse(jahre, fehler):
    """{Wettbewerb: [(anstoss, heim, gast), ...]}"""
    erg = {}
    for w, liga in (("Bundesliga", "bl1"), ("2. Bundesliga", "bl2"), ("DFB-Pokal", "dfb")):
        for j in jahre:
            try:
                for m in json.loads(holen(f"https://api.openligadb.de/getmatchdata/{liga}/{j}")):
                    erg.setdefault(w, []).append((utc(m["matchDateTimeUTC"]), m["team1"]["teamName"], m["team2"]["teamName"]))
            except Exception as ex:
                fehler.append(f"Anstoss {w} {j}: {ex}")
    for w, feed in (("Premier League", "epl"), ("Europa League", "europa-league"), ("Conference League", "conference-league")):
        for j in jahre:
            try:
                for m in json.loads(holen(f"https://fixturedownload.com/feed/json/{feed}-{j}")):
                    erg.setdefault(w, []).append((utc(m["DateUtc"]), m["HomeTeam"], m["AwayTeam"]))
            except Exception as ex:
                fehler.append(f"Anstoss {w} {j}: {ex}")
    return erg

def treffer(s, liste):
    """Bester Spielplan-Eintrag zur Sendung: (Zahl gleicher Teams, Anstoss) oder None. Fenster: 1 h vor bis 3 h nach Sendebeginn."""
    tm = teams(s["titel"])
    if not tm: return None
    best = None
    for k, h, g in liste:
        if not (s["start"] - 3600 <= k <= s["start"] + 3 * 3600): continue
        p = gleich(tm[0], h) + gleich(tm[1], g)
        if p and (best is None or p > best[0]): best = (p, k)
    return best

def einordnen(spiele, quelle):
    """Europapokal aus den Spielplaenen erkennen; Premier League nur, wenn das Spiel im Premier-League-Spielplan steht."""
    for s in spiele:
        if s["anbieter"] != "WOW": continue
        if s["wettbewerb"] in ("Fußball", "Bundesliga", "2. Bundesliga", "Premier League", "Englische Ligen"):
            noetig = 1 if s["wettbewerb"] == "Fußball" else 2
            for w in ("Europa League", "Conference League"):
                t = treffer(s, quelle.get(w, []))
                if t and t[0] >= noetig: s["wettbewerb"] = w; break
        if s["wettbewerb"] == "Premier League" and quelle.get("Premier League") and teams(s["titel"]) and not treffer(s, quelle["Premier League"]):
            s["wettbewerb"] = "Englische Ligen"

ALIAS = {"man utd": "manchester united", "man city": "manchester city", "spurs": "tottenham hotspur",
         "nott'm forest": "nottingham forest", "wolves": "wolverhampton wanderers",
         "m'gladbach": "monchengladbach", "mgladbach": "monchengladbach"}
FUELL = {"fc", "sv", "vfl", "vfb", "sc", "tsg", "rb", "afc", "1.", "spvgg", "fsv", "dsc", "bsc", "borussia", "city", "united",
         "eintracht", "hamburger", "the", "04", "05", "07", "96", "98", "1899", "1846", "hove", "albion"}

def norm(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    for a, b in ALIAS.items(): t = t.replace(a, b)
    return {w for w in re.split(r"[^a-z0-9']+", t) if len(w) >= 3} - FUELL

def gleich(a, b):
    """Gleiches Team? Mindestens ein kennzeichnendes Wort gleich oder Praefix (Tippfehler wie 'Untied' bleiben unschaedlich)."""
    A, B = norm(a), norm(b)
    return any(x == y or (min(len(x), len(y)) >= 5 and (x.startswith(y) or y.startswith(x))) for x in A for y in B)

def teams(titel):
    t = re.sub(r"^Re-live:\s*", "", titel, flags=re.I).split(",")[0]
    p = re.split(r"\s+[-–]\s+", t)
    return (p[0], p[1]) if len(p) == 2 else None

def anstoss_finden(s, quelle):
    """Anstoss zwischen Sendebeginn und 2 Stunden danach; Konferenz = fruehester Anstoss im Fenster."""
    kand = [m for m in quelle.get(s["wettbewerb"], []) if s["start"] <= m[0] <= s["start"] + 7200]
    if not kand: return None
    if s["konferenz"]: return min(m[0] for m in kand)
    tm = teams(s["titel"])
    if not tm: return None
    best = None
    for k, h, g in kand:
        p = gleich(tm[0], h) + gleich(tm[1], g)
        if p and (best is None or (p, -k) > (best[0], -best[1])): best = (p, k)
    return best[1] if best else None

# ---------- Zeitrechnung Berlin ----------
def letzter_sonntag(jahr, monat):
    d = datetime.date(jahr, monat, 31)
    return d - datetime.timedelta(days=(d.weekday() + 1) % 7)

def offset(lokal):
    sommer = letzter_sonntag(lokal.year, 3) <= lokal.date() < letzter_sonntag(lokal.year, 10)
    return datetime.timedelta(hours=2 if sommer else 1)

def berlin(datum, uhrzeit):
    """Ortszeit Berlin -> Unix-Zeit (MESZ vom letzten Sonntag im Maerz bis zum letzten Sonntag im Oktober)."""
    lokal = datetime.datetime.strptime(f"{datum} {uhrzeit}", "%Y-%m-%d %H:%M")
    return int((lokal - offset(lokal)).replace(tzinfo=datetime.timezone.utc).timestamp())

def cl_anstoss(start):
    """Champions League: Anstoss 18:45 oder 21:00 Uhr deutscher Zeit, hoechstens 75 Minuten nach Sendebeginn."""
    u = datetime.datetime.fromtimestamp(start, datetime.timezone.utc).replace(tzinfo=None)
    lokal = u + offset(u)
    for hm in ("18:45", "21:00"):
        ts = berlin(lokal.strftime("%Y-%m-%d"), hm)
        if start <= ts <= start + 4500: return ts
    return None

# ---------- DAZN ----------
def dazn_laden(fehler):
    out, gesehen = [], set()
    heute = datetime.date.today()
    for w in range(0, DAZN_TAGE, 7):
        von, bis = heute + datetime.timedelta(days=w), heute + datetime.timedelta(days=w + 6)
        url = ("https://epg.discovery.indazn.com/eu/v5/epgWithDatesRange?country=de&languageCode=de&openBrowse=true"
               f"&timeZoneOffset=60&startDate={von}&endDate={bis}&brand=dazn")
        try:
            tiles = json.loads(holen(url))["Tiles"]
        except Exception as ex:
            fehler.append(f"DAZN {von}: {ex}"); continue
        for x in tiles:
            if x.get("IsLinear") or (x.get("Sport") or {}).get("Title") not in ("Fussball", "Fußball"): continue
            wb = DAZN_WB.get((x.get("Competition") or {}).get("Title", ""))
            if not wb or x.get("Type") not in ("UpComing", "Live"): continue
            # Nur deutscher Kommentar: die Sendungen "(italienischer Kommentar)" usw. sind Doppel desselben Spiels.
            k = re.search(r"\((\w+) Kommentar\)", x["Title"])
            if k and k.group(1).lower() != "deutscher": continue
            titel = re.sub(r"\s*\(\w+ Kommentar\)", "", x["Title"]).strip()
            konferenz = "Konferenz" in titel
            if "Highlight" in titel or (not konferenz and not teams(titel)): continue
            start = utc(x["Start"])
            if (start, titel) in gesehen: continue
            gesehen.add((start, titel))
            dauer = utc(x["End"]) - start if x.get("End") and not x["End"].startswith("3000") else 0
            e = {"start": start, "dauer": dauer if 0 < dauer < 6 * 3600 else 0, "wettbewerb": wb, "titel": titel,
                 "sender": "DAZN", "anbieter": "DAZN", "relive": False, "konferenz": konferenz}
            # DAZN nennt den Anpfiff oft in der Beschreibung: "Vorberichte ab 18:30 Uhr / Anpfiff um 20:45 Uhr."
            a = re.search(r"Anpfiff um (\d{1,2}[:.]\d{2})", x.get("Description") or "")
            if a:
                u = datetime.datetime.fromtimestamp(start, datetime.timezone.utc).replace(tzinfo=None)
                ts = berlin((u + offset(u)).strftime("%Y-%m-%d"), a.group(1).replace(".", ":"))
                if start <= ts <= start + 4 * 3600: e["anpfiff"] = ts
            out.append(e)
        time.sleep(2)
    return out

# ---------- Prime Video ----------
def prime_laden(pfad, fehler):
    try:
        with open(pfad, encoding="utf-8") as f: liste = json.load(f)
    except Exception as ex:
        fehler.append(f"prime.json: {ex}"); return []
    out = []
    for p in liste:
        try:
            ts = berlin(p["datum"], p["anstoss"])
            out.append({"start": ts, "dauer": 9000, "wettbewerb": p.get("wettbewerb") or "Champions League",
                        "titel": p["titel"].strip(), "sender": "Prime Video", "anbieter": "Prime Video",
                        "relive": False, "konferenz": False, "anstoss": ts})
        except Exception as ex:
            fehler.append(f"prime.json {p}: {ex}")
    return out

# ---------- Vereinsreiter: 1. FC Bocholt, Fortuna Duesseldorf (DFB-Datencenter) ----------
# Schluessel in spiele.json -> (Vereinsseite beim DFB, Ligen in der Reihenfolge der Suche). Steigt ein Verein auf oder ab,
# wird die naechste Liga der Liste genommen.
VEREINE = {
    "bocholt": ("1-fc-bocholt", [("regionalliga-west", "Regionalliga West"), ("3-liga", "3. Liga")]),
    "duesseldorf": ("fortuna-duesseldorf", [("3-liga", "3. Liga"), ("2-bundesliga", "2. Bundesliga"), ("bundesliga", "Bundesliga")]),
}

def verein_laden(schluessel, fehler):
    """Alle Ligaspiele der laufenden Saison von der Mannschaftsseite des DFB-Datencenters:
    {"start", "heim", "gast", "tore" ("2:1" oder None), "hinweis" ("verlegt"/"abgesagt"/""), "link", "liga"}."""
    team, ligen = VEREINE[schluessel]
    j = saison(time.time())
    for slug, liga in ligen:
        url = f"https://datencenter.dfb.de/de/competitions/{slug}/seasons/{j}-{j + 1}/teams/{team}"
        try:
            h = holen(url)
        except Exception as ex:
            fehler.append(f"{schluessel}: {ex}"); return []
        out = []
        for z in h.split('class="c-MatchTable-row"')[1:]:
            z = re.sub(r"<svg.*?</svg>", "", z, flags=re.S)
            # "Samstag, 21.11.2026 14:00 Uhr"; bei verlegten Spielen fehlt die Uhrzeit
            d = re.search(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{1,2}:\d{2}))?", z)
            teams_ = re.findall(r'c-MatchTable-team--(?:home|away)".*?<a [^>]*>([^<]+)</a>', z, re.S)
            sc = re.search(r'c-MatchTable-score">\s*<a href="([^"]+)">(.*?)</a>', z, re.S)
            if not (d and len(teams_) == 2 and sc): continue
            roh = re.sub(r"<[^>]+>|\s+", "", sc.group(2))
            m = re.match(r"(\d+):(\d+)", roh)
            hinweis = "verlegt" if re.search(r"verl\.|verlegt|moved", z, re.I) else "abgesagt" if re.search(r"abges|abgesagt|cancel", z, re.I) else ""
            out.append({"start": berlin(f"{d.group(3)}-{d.group(2)}-{d.group(1)}", d.group(4) or "12:00"), "uhrzeit": bool(d.group(4)),
                        "heim": re.sub(r"\s+", " ", teams_[0]).strip(), "gast": re.sub(r"\s+", " ", teams_[1]).strip(),
                        "tore": f"{m.group(1)}:{m.group(2)}" if m and not hinweis else None, "hinweis": hinweis, "link": sc.group(1),
                        "liga": liga})
        if out: return sorted(out, key=lambda s: s["start"])
        time.sleep(1)
    fehler.append(f"{schluessel}: keine Spiele gefunden")
    return []

def besucher_ergaenzen(vereine, alt):
    """Zuschauerzahl der gespielten Vereinsspiele ("Besucher: 49044" auf der Spielseite des DFB). Bekannte Zahlen kommen aus der
    bisherigen spiele.json; fehlt eine, wird die Spielseite abgerufen, hoechstens 40 je Lauf. Fehler sind unschaedlich."""
    bekannt = {s["link"]: s["besucher"] for k in vereine for s in alt.get(k, []) if s.get("besucher")}
    n = 0
    for liste in vereine.values():
        for s in reversed(liste):
            if not s["tore"]: continue
            if s["link"] in bekannt: s["besucher"] = bekannt[s["link"]]; continue
            if n >= 40 or not s["link"].startswith("https://datencenter.dfb.de/"): continue
            n += 1
            try:
                m = re.search(r"Besucher:\s*([\d.]+)", holen(s["link"]))
                if m: s["besucher"] = int(m.group(1).replace(".", ""))
            except Exception:
                pass
            time.sleep(1)

def main(ziel, prime=None):
    roh, fehler = [], []
    for slug in SEITEN:
        try:
            h = laden(slug)
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
            sammeln(json.loads(m.group(1)), slug, roh)
        except Exception as ex:
            fehler.append(f"{slug}: {ex}")
        time.sleep(2)
    spiele = []
    for e in sorted(roh, key=lambda x: (x["start"], RANG[x["seite"]], -len(x["sender"]))):
        if not e["titel"].strip() or KEIN_SPIEL.search(e["titel"]): continue
        w = wettbewerb(e)
        if not w and not FUSSBALL_GENRE.search(e["genre"]): continue
        w = w or "Fußball"
        doppelt = None
        for s in spiele:
            if abs(s["start"] - e["start"]) <= 1800:
                a, b = woerter(s["titel"]), woerter(e["titel"])
                if a and b and len(a & b) / min(len(a), len(b)) >= 0.6: doppelt = s; break
        if doppelt:
            if e["sender"] and e["sender"] not in doppelt["sender"]:
                doppelt["sender"] = ", ".join(x for x in [doppelt["sender"], e["sender"]] if x)
            continue
        titel = re.sub(r"^Re-live:\s*", "", e["titel"], flags=re.I)
        sender = e["sender"]
        if sender == "Bundesliga": sender = "Sky Sport Bundesliga"
        spiele.append({"start": e["start"], "dauer": e["dauer"], "wettbewerb": w, "titel": titel,
                       "sender": sender, "anbieter": "WOW", "relive": bool(re.match(r"Re-live", e["titel"], re.I)),
                       "konferenz": "Konferenz" in titel})
    wow = len(spiele)
    if wow < 10:
        raise SystemExit(f"Nur {wow} WOW-Sendungen gefunden: " + "; ".join(fehler))
    dazn = dazn_laden(fehler)
    # Bundesliga-Sonntagsspiele laufen bei DAZN live; die WOW-Re-Live-Sendung desselben Spiels entfaellt.
    def live_bei_dazn(s):
        tm = teams(s["titel"])
        return tm and any(d["wettbewerb"] == "Bundesliga" and (dt := teams(d["titel"])) and abs(d["start"] - s["start"]) < 12 * 3600
                          and gleich(tm[0], dt[0]) and gleich(tm[1], dt[1]) for d in dazn)
    spiele = [s for s in spiele if not (s["relive"] and live_bei_dazn(s))]
    spiele += dazn
    quelle = anstoesse(sorted({saison(s["start"]) for s in spiele}), fehler)
    einordnen(spiele, quelle)
    ohne = 0
    for s in spiele:
        if s["relive"]: s["anstoss"] = None
        elif s.get("anpfiff"): s["anstoss"] = s.pop("anpfiff")
        elif s["wettbewerb"] == "Champions League": s["anstoss"] = cl_anstoss(s["start"])
        else: s["anstoss"] = anstoss_finden(s, quelle)
        if s["anstoss"] is None and not s["relive"] and s["wettbewerb"] in quelle: ohne += 1
    if prime: spiele += prime_laden(prime, fehler)
    spiele.sort(key=lambda s: (s["anstoss"] or s["start"], s["start"]))
    # Letzter Stand neben dem Skript: Rueckfall, wenn das DFB-Datencenter nicht erreichbar ist, und Speicher der Zuschauerzahlen
    try:
        import os
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "spiele.json"), encoding="utf-8") as f: alt = json.load(f)
    except Exception:
        alt = {}
    vereine = {}
    for k in VEREINE:
        vereine[k] = verein_laden(k, fehler)
        if not vereine[k]:
            vereine[k] = alt.get(k, [])
    besucher_ergaenzen(vereine, alt)
    daten = {"stand": int(time.time()),
             "quelle": "wowtv.de/live-sport; dazn.com (Programmkalender); Anstoss: openligadb.de, fixturedownload.com; Prime Video: Websuche; 1. FC Bocholt, Fortuna Duesseldorf: datencenter.dfb.de",
             "fehler": fehler, "spiele": spiele, **vereine}
    with open(ziel, "w", encoding="utf-8") as f: json.dump(daten, f, ensure_ascii=False, indent=0)
    mit = sum(1 for s in spiele if s["anstoss"])
    np = sum(1 for s in spiele if s["anbieter"] == "Prime Video")
    print(f"{len(spiele) - len(dazn) - np} Sendungen WOW, {len(dazn)} DAZN, {np} Prime Video, {mit} mit Anstoss, {ohne} ohne Zuordnung, {len(vereine['bocholt'])} Bocholt-, {len(vereine['duesseldorf'])} Duesseldorf-Spiele, "
          f"{len(fehler)} Fehler, bis {datetime.datetime.fromtimestamp(spiele[-1]['start']):%d.%m.%Y}")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "spiele.json", sys.argv[2] if len(sys.argv) > 2 else None)
