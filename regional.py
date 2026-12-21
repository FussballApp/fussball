"""Holt Spielplan, Ergebnisse und Tabelle der fuenf Regionalligen beim DFB und schreibt regional.json (GitHub-Ablauf zuschauer.yml).
teams: [Name, Wappen]; spiele: [Anstoss, Heim, Gast, Tore|null, Uhrzeit bekannt, Link-Ende]; tab: [Team, Sp, S, U, N, Tore, Gegentore, Punkte]"""
import html, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
import wow_fussball as w

STAFFELN = ["regionalliga-west", "regionalliga-nord", "regionalliga-nordost", "regionalliga-bayern", "regionalliga-suedwest"]
D = "https://datencenter.dfb.de"

def staffel(slug):
    j = w.saison(time.time()); teams, spiele, tab = [], [], []
    def nr(name, logo=""):
        name = html.unescape(re.sub(r"\s+", " ", name).strip())
        for i, t in enumerate(teams):
            if t[0] == name:
                if logo and not t[1]: t[1] = logo
                return i
        teams.append([name, logo]); return len(teams) - 1
    t = w.holen(f"{D}/datencenter/{slug}/{j}-{j + 1}/tabelle")
    for z in re.findall(r'<tr class="c-Table-body-row.*?</tr>', t, re.S):
        n, l = re.search(r'alt="Vereinslogo ([^"]*)"', z), re.search(r'src="([^"?]+)', z)
        f = [re.sub(r"<[^>]+>|\s", "", x) for x in re.findall(r"<td>(.*?)</td>", z, re.S)]
        a, b = f[6].split(":")
        tab.append([nr(n.group(1), l.group(1) if l else "")] + [int(x) for x in (f[2], f[3], f[4], f[5], a, b, f[8])])
    s = w.holen(f"{D}/de/competitions/{slug}/seasons/{j}-{j + 1}")
    for z in s.split('class="c-MatchTable-row"')[1:]:
        d = re.search(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{1,2}:\d{2}))?", z.split("c-MatchTable-team", 1)[0])
        p = re.findall(r'c-MatchTable-team--(?:home|away)".*?<a [^>]*>([^<]+)</a>', z, re.S)
        if not d or len(p) != 2: continue
        e = re.search(r'c-MatchTable-score">\s*<a href="' + D + r'/datencenter/([^"]+)">\s*(\d+)?\s*:?\s*(\d+)?', z)
        ts = w.berlin(f"{d.group(3)}-{d.group(2)}-{d.group(1)}", d.group(4) or "14:00")
        spiele.append([int(ts), nr(p[0]), nr(p[1]), f"{e.group(2)}:{e.group(3)}" if e and e.group(3) else None, 1 if d.group(4) else 0, e.group(1) if e else ""])
    if len(spiele) < 100 or len(tab) < 10: raise SystemExit(f"Unvollstaendig: {slug} {len(spiele)} Spiele, {len(tab)} Tabelle")
    return slug, {"teams": teams, "spiele": sorted(spiele, key=lambda x: x[0]), "tab": tab}

if __name__ == "__main__":
    with ThreadPoolExecutor(3) as ex: ligen = dict(ex.map(staffel, STAFFELN))
    ziel = sys.argv[1] if len(sys.argv) > 1 else "regional.json"
    try: alt = json.load(open(ziel, encoding="utf-8"))["ligen"]
    except Exception: alt = None
    if alt != ligen:  # nur bei Aenderungen schreiben, sonst entsteht jede Stunde ein Commit
        with open(ziel, "w", encoding="utf-8") as f: json.dump({"stand": int(time.time()), "ligen": ligen}, f, ensure_ascii=False, separators=(",", ":"))
    for k, v in ligen.items(): print(k, len(v["teams"]), len(v["spiele"]), sum(1 for s in v["spiele"] if s[3]), v["tab"][0])
