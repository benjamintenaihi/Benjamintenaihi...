"""Player stats from ESPN box scores (one request per game), aggregated into averages."""
import concurrent.futures as cf
import time

import pandas as pd
import requests

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary"
STATS = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "TO"]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _made(x):
    """'3-7' -> 3.0"""
    try:
        return float(str(x).split("-")[0])
    except (TypeError, ValueError):
        return 0.0


def _fetch_game(game_id):
    """Return list of per-player rows, or None if the request failed."""
    r = None
    for attempt in range(3):
        try:
            r = requests.get(URL, params={"event": game_id}, timeout=20)
            if r.status_code == 200:
                break
        except requests.RequestException:
            pass
        r = None
        time.sleep(1 + attempt)
    if r is None:
        return None

    rows = []
    for team in r.json().get("boxscore", {}).get("players", []):
        tname = team.get("team", {}).get("abbreviation", "")
        for grp in team.get("statistics", [])[:1]:
            labels = grp.get("labels", [])
            for a in grp.get("athletes", []):
                stats = a.get("stats") or []
                if a.get("didNotPlay") or len(stats) != len(labels) or not stats:
                    continue
                d = dict(zip(labels, stats))
                row = dict(
                    game_id=str(game_id),
                    player=a.get("athlete", {}).get("displayName", "?"),
                    team=tname,
                    **{k: _num(d.get(k)) for k in STATS},
                    TPM=_made(d.get("3PT")),
                )
                if row["MIN"] > 0:
                    rows.append(row)
    return rows


def fetch_logs(game_ids, progress=None, workers=8):
    """Returns (DataFrame of per-game player lines, number of failed games)."""
    rows, failed, done = [], 0, 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_fetch_game, g) for g in game_ids]
        for f in cf.as_completed(futs):
            res = f.result()
            if res is None:
                failed += 1
            else:
                rows.extend(res)
            done += 1
            if progress:
                progress(done, len(game_ids))
    return pd.DataFrame(rows), failed


def averages(logs, min_games=1):
    if logs.empty:
        return logs
    g = logs.groupby(["player", "team"], as_index=False).agg(
        GP=("game_id", "nunique"),
        MPG=("MIN", "mean"), PPG=("PTS", "mean"), RPG=("REB", "mean"), APG=("AST", "mean"),
        SPG=("STL", "mean"), BPG=("BLK", "mean"), TOPG=("TO", "mean"), TPM=("TPM", "mean"),
    )
    g = g[g["GP"] >= min_games]
    return g.sort_values("PPG", ascending=False).round(1).reset_index(drop=True)
