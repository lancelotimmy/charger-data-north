# Public EV charger use, northern Portugal

Records the status of every public charge point within 30 km of Espinho, about every 30 minutes, using GitHub Actions. Each run of "Record every 30 minutes" waits 29 minutes in the environment `half-hour-pause`, takes one reading and starts the next run. "Record charger use" restarts that loop if it ever stops.

- **[REPORT.md](REPORT.md)**: graphs and results; tables rebuilt every three hours, graphs with every reading
- **[data/summary/hourly.csv](data/summary/hourly.csv)**: the main table, one row per day, hour and group; the graphs are drawn from it
- **[stations.csv](stations.csv)**: use per station
- **points.csv**: all charge points
- **data/**: raw readings, one file per day (Lisbon time)

Each line in `data/` is a UTC time and one letter per charge point, in the order of `points.csv`: A available, C charging, B blocked, R reserved, O occupied, U unknown, X out of order, I inoperative, P planned, - not in the feed.

To analyse everything in Python: `import store; db = store.open_db()` gives an SQLite database with the tables `point` and `reading`.

Data source: NAP Portugal (IMT) / MOBI.E. Check their licence terms before reusing the data.
