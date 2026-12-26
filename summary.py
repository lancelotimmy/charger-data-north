"""The hourly table and the graphs. data/summary/hourly.csv has one row per day, hour and group; the graphs are drawn from it."""
import csv, datetime as dt, html, time
import charger

FOLDER = charger.HOME/"data"/"summary"
FILE, STAMP = FOLDER/"hourly.csv", FOLDER/"updated.txt"
HEAD = ["date", "hour", "group", "readings", "points_in_use", "points_free", "share_in_use", "most_in_use_at_once"]
AREAS = [f"All {k}, {n}" for _, _, n in charger.RINGS for k in ("fast", "22 kW and slower")]
GROUPS = charger.FOCUS+AREAS

def groups(p):
    kind = "22 kW and slower" if p[9] else "fast"
    ring = next((n for a, b, n in charger.RINGS if a <= p[7] < b or p[7] == b == charger.RADIUS_KM), None)
    return charger.focus_groups(p)+([f"All {kind}, {ring}"] if ring else [])
def read():
    if not FILE.exists(): return []
    with open(FILE, newline="", encoding="utf-8") as h: rows = list(csv.DictReader(h))
    for r in rows:
        for k in ("hour", "readings", "points_in_use", "points_free", "most_in_use_at_once"): r[k] = int(r[k])
    return rows
def update(db):
    """Recalculates the days that are in db and keeps all other days. points_in_use and points_free are added up over the readings of the hour."""
    of = {p[0]: groups(p) for p in db.execute("SELECT * FROM point")}; one = {}
    for t, day, hour, pid, st in db.execute("SELECT t,day,hour,id,status FROM reading"):
        i = 0 if st in charger.BUSY else 1 if st in charger.FREE else None
        if i is None: continue
        for g in of.get(pid, ()): one.setdefault((day, hour, g), {}).setdefault(t, [0, 0])[i] += 1
    days = {k[0] for k in one}; rows = [r for r in read() if r["date"] not in days]
    for (day, hour, g), z in one.items():
        b, f = sum(v[0] for v in z.values()), sum(v[1] for v in z.values())
        rows.append(dict(zip(HEAD, [day, hour, g, len(z), b, f, f"{b/(b+f):.4f}", max(v[0] for v in z.values())])))
    rows.sort(key=lambda r: (r["date"], r["hour"], GROUPS.index(r["group"]) if r["group"] in GROUPS else 99))
    FOLDER.mkdir(parents=True, exist_ok=True)
    with open(FILE, "w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, HEAD, lineterminator="\n"); w.writeheader(); w.writerows(rows)
def due(hours): return not STAMP.exists() or time.time()-float(STAMP.read_text()) > hours*3600-600

# ---- numbers from the hourly table ----
def by_hour(rows, g):
    x = {}
    for r in rows:
        if r["group"] == g: q = x.setdefault(r["hour"], [0, 0]); q[0] += r["points_in_use"]; q[1] += r["points_in_use"]+r["points_free"]
    return {h: b/n for h, (b, n) in x.items() if n}
def average(rows, g): v = list(by_hour(rows, g).values()); return sum(v)/len(v) if v else None

# ---- graphs ----
INK, SOFT, GRID, BLUE = "#191919", "#5c5c5c", "#e4e4e4", "#257de0"
LINES = [("All fast, 0-5 km", "#257de0"), ("Continente Matosinhos, next to NorteShopping: fast", "#f47230"), ("MAR Shopping: Tesla", "#00b894")]
SHORT = {"Beach, Rua 2 (1 km): fast": "Beach, Rua 2 (1 km): fast", "Continente Matosinhos, next to NorteShopping: fast": "Continente Matosinhos: fast", "Around MAR Shopping (1.2 km): fast": "Around MAR Shopping: fast", "Around NorteShopping (1.2 km): other fast": "Around NorteShopping: fast", "MAR Shopping: other fast (Galp)": "MAR Shopping: Galp fast", "Parque Nascente, Rio Tinto: Tesla": "Parque Nascente: Tesla", "All fast, 0-5 km": "All fast within 5 km of Espinho"}
name = lambda g: SHORT.get(g, g)
def text(x, y, s, size=14, fill=INK, anchor="start", weight=400): return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{html.escape(s)}</text>'
def save(file, w, h, title, sub, body):
    (FOLDER/file).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif" role="img" aria-label="{html.escape(title)}"><rect width="{w}" height="{h}" fill="#ffffff"/>{text(24, 34, title, 19, weight=600)}{text(24, 56, sub, 13, SOFT)}{"".join(body)}</svg>\n', encoding="utf-8")
def mix(v):  # light to dark blue
    return ("#cce3fd", "#9dc8f7", "#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96", "#0e3d7e")[min(7, int(v*8))]
def charts():
    rows = read(); fast = [g for g in charger.FOCUS if "slower" not in g]+["All fast, 0-5 km"]; days = sorted({r["date"] for r in rows})
    if not rows: return
    span = f"{days[0]} to {days[-1]}"; covered = len({r["hour"] for r in rows})
    # 1. average use per site
    v = sorted(((average(rows, g) or 0, g) for g in fast), reverse=True); top = max(.1, v[0][0]); body = []
    for i, (u, g) in enumerate(v):
        y = 84+i*34; w = 380*u/top
        body += [text(270, y+15, name(g), 14, INK, "end"), f'<path d="M282 {y}h{max(w-4, 0):.1f}q4 0 4 4v12q0 4 -4 4h-{max(w-4, 0):.1f}z" fill="{BLUE}"/>' if w > 4 else f'<rect x="282" y="{y}" width="{max(w, 1.5):.1f}" height="20" fill="{BLUE}"/>', text(290+w, y+15, f"{u*100:.1f}%"+(f"  (about {u*1440/charger.FAST_MINUTES:.1f} charges a day)" if covered == 24 else ""), 13, SOFT)]
    body.append(f'<path d="M282 78V{84+len(v)*34-8}" stroke="{SOFT}" stroke-width="1"/>')
    save("use_by_site.svg", 920, 84+len(v)*34+16, "Fast chargers: average share in use", f"{span}. "+("Charges per plug per day are an estimate." if covered == 24 else f"Too early: only {covered} of 24 hours of the day recorded."), body)
    # 2. use by hour of day
    body = []; cell = 24; x0 = 270; peak = max([.2]+[u for g in fast for u in by_hour(rows, g).values()])
    for i, (_, g) in enumerate(v):
        y = 92+i*30; hrs = by_hour(rows, g); body.append(text(x0-12, y+18, name(g), 14, INK, "end"))
        for h in range(24):
            x = x0+h*cell
            body.append(f'<rect x="{x+1}" y="{y+1}" width="{cell-2}" height="26" rx="3" fill="{mix(hrs[h]/peak)}"><title>{html.escape(name(g))}, {h:02d}:00: {hrs[h]*100:.0f}%</title></rect>' if h in hrs else f'<rect x="{x+1.5}" y="{y+1.5}" width="{cell-3}" height="25" rx="3" fill="none" stroke="{GRID}"/>')
    b = 92+len(v)*30
    for h in range(0, 24, 3): body.append(text(x0+h*cell+cell/2, b+18, f"{h:02d}", 13, SOFT, "middle"))
    body += [f'<rect x="{x0+k*20}" y="{b+34}" width="20" height="10" fill="{mix(k/7)}"/>' for k in range(8)]+[text(x0-8, b+43, "0%", 13, SOFT, "end"), text(x0+168, b+43, f"{peak*100:.0f}% in use", 13, SOFT), text(x0+300, b+43, "Empty box: no reading yet", 13, SOFT)]
    save("use_by_hour.svg", 920, b+62, "Fast chargers: when they are used", f"Share in use by hour of the day, {span}.", body)
    # 3. day by day
    show = [d for d in days if len({r["hour"] for r in rows if r["date"] == d}) >= 18][-60:]; body = []; x0, x1, y0, y1 = 64, 880, 118, 330
    ser = {g: [(d, average([r for r in rows if r["date"] == d], g)) for d in show] for g, _ in LINES}
    hi = max([.1]+[u for s in ser.values() for _, u in s if u is not None]); step = next(s for s in (.02, .05, .1, .2, .25) if hi/s <= 5); hi = step*(int(hi/step-1e-9)+1)
    X = lambda i: x0+(x1-x0)*(i+.5)/max(1, len(show)); Y = lambda u: y1-(y1-y0)*u/hi
    for k in range(round(hi/step)+1): body += [f'<path d="M{x0} {Y(k*step):.1f}H{x1}" stroke="{GRID}"/>', text(x0-8, Y(k*step)+5, f"{k*step*100:.0f}%", 13, SOFT, "end")]
    every = max(1, len(show)//8+(len(show)%8 > 0))
    for i, d in enumerate(show):
        if i % every == 0: body.append(text(X(i), y1+22, f"{dt.date.fromisoformat(d):%-d %b}", 13, SOFT, "middle"))
    if not show: body.append(text((x0+x1)/2, (y0+y1)/2, "The first full day will appear here", 15, SOFT, "middle"))
    lx = 24
    for g, c in LINES:
        p = [(X(i), Y(u)) for i, (_, u) in enumerate(ser[g]) if u is not None]
        if len(p) > 1: body.append(f'<path d="M{"L".join(f"{a:.1f} {b:.1f}" for a, b in p)}" fill="none" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>')
        body += [f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4" fill="{c}" stroke="#ffffff" stroke-width="2"/>' for a, b in p]
        body += [f'<circle cx="{lx+6}" cy="86" r="5" fill="{c}"/>', text(lx+18, 91, name(g), 14)]; lx += 44+len(name(g))*7.4
    save("use_by_day.svg", 920, 372, "Fast chargers: day by day", "Average share in use. Only days with at least 18 hours recorded.", body)
