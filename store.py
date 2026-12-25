"""Compact storage. points.csv lists every charge point ever seen; its row number never changes.
data/YYYY-MM-DD.csv has one line per reading: UTC time, then one letter per charge point in that order."""
import csv, datetime as dt, re, sqlite3, time
from pathlib import Path
import charger

HOME = Path(__file__).resolve().parent
CODE = {"available": "A", "charging": "C", "blocked": "B", "reserved": "R", "occupied": "O", "unknown": "U", "outOfOrder": "X", "inoperative": "I", "planned": "P"}
NAME = {v: k for k, v in CODE.items()}
COLS = ["id", "site", "operator", "street", "town", "lat", "lon", "km", "kw", "ac"]

def local(t): return dt.datetime.fromisoformat(re.sub(r"\.\d+", "", t).replace("Z", "+00:00")).astimezone(charger.TZ)
def points():
    f = HOME/"points.csv"
    if not f.exists(): return []
    with open(f, newline="", encoding="utf-8") as h: rows = list(csv.DictReader(h))
    for r in rows:
        for k in ("lat", "lon", "km", "kw"): r[k] = float(r[k])
        r["ac"], r["active"] = int(r["ac"]), int(r["active"])
    return rows
def save_points(rows):
    with open(HOME/"points.csv", "w", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, COLS+["active"], lineterminator="\n"); w.writeheader(); w.writerows(rows)
def merge(old, new):
    """new = {id: tuple in COLS order}. Keeps row numbers, updates details, adds new points at the end."""
    seen = {r["id"] for r in old}
    for r in old:
        r["active"] = int(r["id"] in new)
        if r["active"]: r.update(zip(COLS, new[r["id"]]))
    return old+[dict(zip(COLS, v), active=1) for k, v in new.items() if k not in seen]
def add_reading(rows, t, got):
    f = HOME/"data"/f"{local(t):%Y-%m-%d}.csv"; f.parent.mkdir(exist_ok=True)
    line = t+","+"".join(CODE.get(got[r["id"]], "?") if r["id"] in got else "-" for r in rows)+"\n"
    old = f.read_text().splitlines(True) if f.exists() else []
    if any(x.split(",")[0] == t for x in old): return
    f.write_text("".join(sorted(old+[line])))
def open_db(days=None):
    """Loads points and readings into SQLite tables 'point' and 'reading'. days = only the most recent days."""
    db = sqlite3.connect(":memory:"); rows = points()
    db.executescript("""CREATE TABLE point(id TEXT PRIMARY KEY,site,operator,street,town,lat,lon,km,kw,ac);
CREATE TABLE reading(t TEXT,day TEXT,hour INT,id TEXT,status TEXT,PRIMARY KEY(t,id)) WITHOUT ROWID;
CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT);""")
    db.executemany("INSERT INTO point VALUES(?,?,?,?,?,?,?,?,?,?)", [[r[c] for c in COLS] for r in rows if r["active"]])
    files = sorted((HOME/"data").glob("????-??-??.csv")); ids = [r["id"] for r in rows]
    for f in files[-days:] if days else files:
        for line in f.read_text().splitlines():
            t, codes = line.split(","); l = local(t)
            db.executemany("INSERT INTO reading VALUES(?,?,?,?,?)", ((t, f"{l:%Y-%m-%d}", l.hour, i, NAME.get(c, "unknown")) for i, c in zip(ids, codes) if c != "-"))
    db.commit(); return db
