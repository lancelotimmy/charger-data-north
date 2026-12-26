#!/usr/bin/env python3
"""One reading: refresh the station list when it is a week old, save the status of every point, update the hourly table and graphs, rebuild the report every three hours."""
import datetime as dt, os, sys, time
import charger, store, summary

def main():
    stamp = store.HOME/"points_updated.txt"; rows = store.points()
    old = not rows or not stamp.exists() or time.time()-float(stamp.read_text()) > charger.INVENTORY_HOURS*3600
    db = store.open_db(days=1)
    if old:
        try:
            charger.inventory(db); rows = store.merge(rows, {r[0]: r for r in db.execute("SELECT * FROM point")})
            store.save_points(rows); stamp.write_text(str(int(time.time())))
        except Exception as x:
            charger.log(f"station list failed: {x}")
            if not rows: return 1
    try: got = charger.status(db)
    except Exception as x: charger.log(f"reading failed: {x}"); return 1
    if got: store.add_reading(rows, *got)
    summary.update(store.open_db(days=2)); summary.charts()
    if os.environ.get("REPORT") == "1" or not (store.HOME/"REPORT.md").exists() or summary.due(3):
        charger.report(store.open_db(days=30)); summary.STAMP.write_text(str(int(time.time()))); charger.log("report rebuilt")
    return 0
if __name__ == "__main__": sys.exit(main())
