"""Download NBA results from ESPN's public scoreboard (no key, works from cloud hosts)."""
import concurrent.futures as cf
import time
from datetime import date, timedelta

import pandas as pd
import requests

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ALIASES = {"LA Clippers": "Los Angeles Clippers"}  # ESPN name -> The Odds API name
PLAY_MONTHS = {10, 11, 12, 1, 2, 3, 4}  # regular season only


def norm(name):
    return ALIASES.get(name, name)


def season_of(d):
    return d.year if d.month >= 10 else d.year - 1


def _fetch_day(d):
    """Return list of game dicts, or None if the request failed."""
    r = None
    for attempt in range(3):
        try:
            r = requests.get(URL, params={"dates": d.strftime("%Y%m%d"), "limit": 100}, timeout=20)
            if r.status_code == 200:
                break
        except requests.RequestException:
            pass
        r = None
        time.sleep(1 + attempt)
    if r is None:
        return None

    rows = []
    for ev in r.json().get("events", []):
        if not ev.get("status", {}).get("type", {}).get("completed"):
            continue
        if ev.get("season", {}).get("type", 2) != 2:  # 2 = regular season
            continue
        comps = ev["competitions"][0]["competitors"]
        home = next((c for c in comps if c.get("homeAway") == "home"), None)
        away = next((c for c in comps if c.get("homeAway") == "away"), None)
        if not home or not away:
            continue
        try:
            rows.append(dict(
                game_id=str(ev["id"]),
                utc=ev["date"],
                home=norm(home["team"]["displayName"]),
                home_pts=int(float(home["score"])),
                away=norm(away["team"]["displayName"]),
                away_pts=int(float(away["score"])),
            ))
        except (KeyError, ValueError, TypeError):
            continue
    return rows


def fetch_range(start, end, progress=None, workers=8):
    """Fetch every regular-season day in [start, end]. Returns (DataFrame, failed_days)."""
    days = []
    d = start
    while d <= end:
        if d.month in PLAY_MONTHS:
            days.append(d)
        d += timedelta(days=1)

    rows, failed, done = [], 0, 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_fetch_day, d) for d in days]
        for f in cf.as_completed(futs):  # collected in the calling thread
            res = f.result()
            if res is None:
                failed += 1
            else:
                rows.extend(res)
            done += 1
            if progress:
                progress(done, len(days))

    df = pd.DataFrame(rows)
    if df.empty:
        return df, failed
    utc = pd.to_datetime(df["utc"], utc=True)
    df["date"] = utc.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    df["season"] = df["date"].apply(lambda t: season_of(t))
    df = df.drop(columns="utc").drop_duplicates("game_id")
    return df[["game_id", "date", "home", "home_pts", "away", "away_pts", "season"]], failed
