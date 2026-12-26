#!/usr/bin/env python3
"""Reads the official MOBI.E feeds and builds the report. Used by track.py.
Data source: NAP Portugal / MOBI.E (open feeds, no login). Uses only Python and curl."""
import csv, datetime as dt, html, math, os, re, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Lisbon")

# ---- Settings you can change ----
CENTRE = (41.0076, -8.6410)      # Espinho town centre
RADIUS_KM = 30
RINGS = [(0, 5, "0-5 km"), (5, 15, "5-15 km"), (15, 30, "15-30 km")]
INVENTORY_HOURS = 168            # how often the station list is refreshed
FAST_MINUTES = 34                # average fast charge in Europe, used to estimate charges per day
def focus(p):
    """Sites shown separately in the report. p = (id, site, operator, street, town, lat, lon, km, kw, ac)."""
    tesla, fast = p[1].startswith("TSL-"), not p[9]
    mar = near(p, 41.2095, -8.6880)
    if mar <= .3: return "MAR Shopping: Tesla" if tesla else "MAR Shopping: other fast (Galp)" if fast else "MAR Shopping: 22 kW and slower (Galp)"
    if tesla and near(p, 41.175446, -8.565721) <= .3: return "Parque Nascente, Rio Tinto: Tesla"
    if mar <= 1.2 and fast: return "Around MAR Shopping (1.2 km): fast"
    norte = near(p, 41.1803, -8.6547)
    if p[1].startswith("CNT-0001P") and norte <= .6 and fast: return "Continente Matosinhos, next to NorteShopping: fast"
    if norte <= .35: return "NorteShopping: fast" if fast else "NorteShopping: 22 kW and slower"
    if norte <= 1.2 and fast: return "Around NorteShopping (1.2 km): other fast"
    if p[4] == "Espinho": return "Espinho: fast" if fast else "Espinho: 22 kW and slower"
FOCUS = ["MAR Shopping: Tesla", "MAR Shopping: other fast (Galp)", "MAR Shopping: 22 kW and slower (Galp)", "Around MAR Shopping (1.2 km): fast", "Parque Nascente, Rio Tinto: Tesla", "NorteShopping: fast", "NorteShopping: 22 kW and slower", "Continente Matosinhos, next to NorteShopping: fast", "Around NorteShopping (1.2 km): other fast", "Espinho: fast", "Espinho: 22 kW and slower", "Beach, Rua 2 (1 km): fast", "Beach, Rua 2 (1 km): 22 kW and slower"]
def focus_groups(p):
    """All sites of FOCUS a point belongs to. The beach group overlaps with the Espinho groups."""
    beach = near(p, 41.0044, -8.6456) <= 1 and ("Beach, Rua 2 (1 km): 22 kW and slower" if p[9] else "Beach, Rua 2 (1 km): fast")
    return [g for g in (focus(p), beach) if g]
# ---------------------------------
STATUS_URL = os.environ.get("STATUS_URL", "https://pgm.mobie.pt/integration/nap/evActualStatus")
INFRA_URL = os.environ.get("INFRA_URL", "https://pgm.mobie.pt/integration/nap/evChargingInfra")
HOME = Path(__file__).resolve().parent
BUSY, FREE = ("charging", "blocked", "reserved", "occupied"), ("available",)

def log(m): print(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {m}", flush=True)
def download(url, tries=3, wait=int(os.environ.get("RETRY_WAIT", "75"))):
    """The feed can be served half-finished just after an update, so check that it ends properly."""
    for i in range(tries):
        path = fetch(url)
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path)-200)); whole = re.search(rb"</(?:\w+:)?payload>\s*$", f.read())
        if whole: return path
        os.unlink(path); log("incomplete download, trying again")
        if i < tries-1: time.sleep(wait)
    raise RuntimeError("feed stayed incomplete")
def fetch(url):
    f = tempfile.NamedTemporaryFile(delete=False, suffix=".xml"); f.close()
    try:
        subprocess.run(["curl", "-sS", "--fail", "--compressed", "--retry", "2", "--connect-timeout", "20", "--max-time", "900", "-o", f.name, url], check=True)
    except Exception:
        os.unlink(f.name); raise
    return f.name
def blocks(path, tag):
    """Yields each <tag>...</tag> element as text without loading the whole file."""
    end = re.compile(r"</(?:\w+:)?%s>" % tag); buf = ""
    with open(path, encoding="utf-8", errors="replace") as f:
        while True:
            part = f.read(1 << 20)
            if not part: return
            buf += part; pos = 0
            for m in end.finditer(buf):
                yield buf[pos:m.start()]; pos = m.end()
            buf = buf[pos:]
def first(s, rx, d=""):
    m = re.search(rx, s); return html.unescape(m.group(1).strip()) if m else d
def near(p, la, lo): return 111.2*math.hypot(p[5]-la, (p[6]-lo)*math.cos(math.radians(la)))
def km(la, lo):
    r = math.radians; a = math.sin(r(la-CENTRE[0])/2)**2 + math.cos(r(la))*math.cos(r(CENTRE[0]))*math.sin(r(lo-CENTRE[1])/2)**2
    return 12742 * math.asin(math.sqrt(a))
VAL = r".*?<(?:\w+:)?value(?:\s[^>]*)?>([^<]*)"

def inventory(db):
    path = download(INFRA_URL); rows = []; seen = 0
    try:
        for s in blocks(path, "energyInfrastructureSite"):
            seen += 1
            la, lo = first(s, r"<(?:\w+:)?latitude>([^<]*)"), first(s, r"<(?:\w+:)?longitude>([^<]*)")
            try: d = km(float(la), float(lo))
            except ValueError: continue
            if d > RADIUS_KM: continue
            site = first(s, r'<(?:\w+:)?energyInfrastructureSite [^>]*id="([^"]*)"')
            town = first(s, r"(?s)<(?:\w+:)?city>" + VAL); street = first(s, r"(?s)<(?:\w+:)?addressLine" + VAL)
            oper = first(s, r"(?s)<(?:\w+:)?operator " + VAL)
            for p in re.split(r"<(?:\w+:)?refillPoint ", s)[1:]:
                pid = first(p, r'id="([^"]*)"'); w = [float(x) for x in re.findall(r"maxPowerAtSocket>([\d.]+)", p)]
                ac = "mode4DC" not in p
                rows.append((site+"|"+pid, site, oper, street, town, float(la), float(lo), round(d, 2), max(w or [0])/1000, int(ac)))
    finally: os.unlink(path)
    if not rows: raise RuntimeError(f"station list had {seen} sites but none in range; keeping the old list")
    with db:
        db.execute("DELETE FROM point"); db.executemany("INSERT OR REPLACE INTO point VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        db.execute("INSERT OR REPLACE INTO meta VALUES('inventory',?)", (str(time.time()),))
    log(f"station list: {len(rows)} charge points within {RADIUS_KM} km")

def status(db):
    known = {r[0] for r in db.execute("SELECT id FROM point")}
    path = download(STATUS_URL); got = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f: pub = first(f.read(20000), r"publicationTime>([^<]*)")
        for s in blocks(path, "energyInfrastructureSiteStatus"):
            site = first(s, r'<(?:\w+:)?reference [^>]*id="([^"]*)"')
            for p in re.split(r"<(?:\w+:)?refillPointStatus", s)[1:]:
                k = site+"|"+first(p, r'<(?:\w+:)?reference [^>]*id="([^"]*)"')
                if k in known: got[k] = first(p, r"<(?:\w+:)?status>([^<]*)")
    finally: os.unlink(path)
    if not pub or len(got) < .9*len(known): raise RuntimeError(f"feed incomplete ({len(got)} of {len(known)} points); reading skipped")
    if db.execute("SELECT 1 FROM reading WHERE t=? LIMIT 1", (pub,)).fetchone(): log("feed not updated since the last reading"); return None
    local = dt.datetime.fromisoformat(re.sub(r"\.\d+", "", pub).replace("Z", "+00:00")).astimezone(TZ)
    with db: db.executemany("INSERT OR IGNORE INTO reading VALUES(?,?,?,?,?)", [(pub, local.strftime("%Y-%m-%d"), local.hour, k, v) for k, v in got.items()])
    log(f"saved {len(got)} points, {sum(v in BUSY for v in got.values())} in use")
    return pub, got

def balanced(hours):
    """Average of the hourly averages, so hours with more readings do not count more."""
    v = [b/n for b, n in hours.values() if n]; return sum(v)/len(v) if v else None
def report(db):
    pts = {r[0]: r for r in db.execute("SELECT * FROM point")}
    times = db.execute("SELECT COUNT(DISTINCT t),COUNT(DISTINCT day),MIN(day),MAX(day),COUNT(DISTINCT hour) FROM reading").fetchone()
    if not times[0]: return
    S, Rg, Tw, Hr, full, Fo, snap = {}, {}, {}, {}, {}, {}, {}
    grp = {i: focus_groups(p) for i, p in pts.items()}
    def add(d, k, h, b, n=1):
        x = d.setdefault(k, {}).setdefault(h, [0, 0]); x[0] += b; x[1] += n
    ring = lambda d: next((n for a, b, n in RINGS if a <= d < b or d == b == RADIUS_KM), None)
    for t, h, pid, st in db.execute("SELECT t,hour,id,status FROM reading"):
        p = pts.get(pid)
        if not p or st not in BUSY+FREE: continue
        b = int(st in BUSY); kind = "AC" if p[9] else "Fast"
        add(S, (p[1], kind), h, b)
        q = full.setdefault((p[1], kind), {}).setdefault(t, [0, 0]); q[0] += b; q[1] += 1
        for g in grp[pid]:
            add(Fo, g, h, b); z = snap.setdefault(g, {}).setdefault(t, [0, 0]); z[0] += b; z[1] += 1
        if ring(p[7]): add(Rg, (ring(p[7]), kind), h, b)
        add(Tw, (p[4], kind), h, b)
        if p[7] <= 5: add(Hr, kind, h, b)
    info, cnt = {}, {}
    for p in pts.values(): k = (p[1], "AC" if p[9] else "Fast"); info[k] = p; cnt[k] = cnt.get(k, 0)+1
    rows = []
    for k, hrs in S.items():
        p = info[k]; f = full[k]; rows.append([p[7], p[2], p[3], p[4], k[1], round(p[8], 1), cnt[k], balanced(hrs), sum(b == n for b, n in f.values())/len(f), len(f), p[1]])
    rows.sort(key=lambda r: r[0])
    with open(HOME/"stations.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["Distance km","Operator","Address","Town","Type","Power kW","Charge points","Share in use","Share of readings when full","Readings","Station"])
        w.writerows([[round(x, 3) if isinstance(x, float) else x for x in r] for r in rows])
    pc = lambda v: "-" if v is None else f"{v*100:.1f}%"
    def table(head, body): return "\n".join(["| "+" | ".join(head)+" |", "|"+" --- |"*len(head)]+["| "+" | ".join(str(c).replace("|", "/") for c in r)+" |" for r in body])
    tp = {}
    for k, n in cnt.items(): tk = (info[k][4], k[1]); tp[tk] = tp.get(tk, 0)+n
    towns = sorted(([t, k, tp.get((t, k), 0), balanced(v)] for (t, k), v in Tw.items() if k == "AC" and tp.get((t, k), 0) >= 4), key=lambda r: -(r[3] or 0))
    ringrows = [[n]+[pc(balanced(Rg.get((n, k), {}))) for k in ("AC", "Fast")]+[sum(c for kk, c in cnt.items() if kk[1] == "AC" and ring(info[kk][7]) == n)] for _, _, n in RINGS]
    hours = [[f"{h:02d}:00"]+[pc(Hr[k][h][0]/Hr[k][h][1]) if h in Hr.get(k, {}) else "-" for k in ("AC", "Fast")] for h in range(24)]
    def frow(g):
        z = snap.get(g, {}); u = balanced(Fo.get(g, {})); n = sum(g in v for v in grp.values())
        if not z: return [g, n, "-", "-", "-", "-"]
        best = max(z.values(), key=lambda v: v[0]/v[1]); last = z[max(z)]
        est = "-" if "slower" in g else f"{u*1440/FAST_MINUTES:.1f}"
        return [g, n, pc(u), est, f"{best[0]} of {best[1]}", f"{last[0]} of {last[1]}"]
    fcols = [g for g in FOCUS if "slower" not in g]
    fhours = [[f"{h:02d}:00"]+[pc(Fo[g][h][0]/Fo[g][h][1]) if h in Fo.get(g, {}) else "-" for g in fcols] for h in range(24)]
    warn = "" if times[1] >= 14 and times[4] == 24 else "> Too early to draw conclusions: wait for at least 14 days with all 24 hours covered.\n"
    (HOME/"REPORT.md").write_text(f"""# Public EV charger use around Espinho, Portugal

{times[0]} readings on {times[1]} days, {times[2]} to {times[3]}, covering {times[4]} of 24 hours. Updated {dt.datetime.now(TZ):%d %b %Y, %H:%M} (Lisbon).

{warn}
In use means charging or occupied. Broken and unknown points are left out. Each hour of the day counts equally.

![Fast chargers: average share in use](data/summary/use_by_site.svg)

![Fast chargers: when they are used](data/summary/use_by_hour.svg)

![Fast chargers: day by day](data/summary/use_by_day.svg)

The graphs use every reading so far, from the [hourly table](data/summary/hourly.csv). The tables below use the last 30 days.

## By distance

{table(["Area","AC in use","Fast in use","AC charge points"], ringrows)}

## Focus sites

{table(["Site","Charge points","Average in use","Estimated charges per point per day","Busiest reading","Latest reading"], [frow(g) for g in FOCUS])}

Estimated charges = share of time in use, divided by {FAST_MINUTES} minutes per charge. Powerful chargers are quicker, so their real number is likely higher.

## Focus sites by hour, fast chargers

{table(["Hour"]+fcols, fhours)}

## AC chargers by town, busiest first

{table(["Town","AC charge points","In use"], [[t, n, pc(u)] for t, _, n, u in towns[:25]])}

## By hour, within 5 km

{table(["Hour","AC in use","Fast in use"], hours)}

## Stations within 8 km

{table(["km","Operator","Address","Type","kW","Points","In use","Full"], [[f"{r[0]:.1f}", r[1], r[2]+", "+r[3], r[4], f"{r[5]:g}", r[6], pc(r[7]), pc(r[8])] for r in rows if r[0] <= 8])}

All stations are in [stations.csv](stations.csv). Source: NAP Portugal / MOBI.E.
""", encoding="utf-8")
