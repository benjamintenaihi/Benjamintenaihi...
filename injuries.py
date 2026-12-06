"""Injury feed (ESPN) -> per-team Elo penalties.

Heuristic, NOT backtested (no historical injury data). Only players who played in
the recent box-score window count, so long-term absences (already reflected in
the team's Elo) are ignored automatically.
"""
import pandas as pd
import requests

from data import norm

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
STATUS_WEIGHT = {
    "out": 1.0,
    "doubtful": 0.85,
    "questionable": 0.5,
    "day-to-day": 0.35,
    "probable": 0.1,
}
ELO_PER_VALUE = 2.5   # a ~40-value star (30 pts/8 reb/6 ast) out is ~100 Elo, about 3.5 points
TEAM_CAP = 200.0      # never move a team more than this


def fetch_injuries():
    r = requests.get(URL, timeout=20)
    r.raise_for_status()
    rows = []
    for t in r.json().get("injuries", []):
        team = norm(t.get("displayName", ""))
        for i in t.get("injuries", []):
            rows.append(dict(
                team=team,
                player=i.get("athlete", {}).get("displayName", "?"),
                status=i.get("status", ""),
                injury=(i.get("details") or {}).get("type", ""),
                comment=i.get("shortComment", ""),
                date=i.get("date", ""),
            ))
    return pd.DataFrame(rows)


def team_adjustments(inj, avg):
    """inj: fetch_injuries(); avg: playerstats.averages(recent logs).
    Returns (dict team -> Elo penalty, detail DataFrame)."""
    if inj is None or inj.empty or avg is None or avg.empty:
        return {}, pd.DataFrame()
    val = {}
    for r in avg.itertuples():
        val[r.player] = (r.PPG + 0.7 * r.RPG + 0.7 * r.APG) * min(r.MPG, 36.0) / 36.0
    d = inj.copy()
    d["weight"] = d["status"].str.lower().map(STATUS_WEIGHT).fillna(0.35)
    d["value"] = d["player"].map(val).fillna(0.0).round(1)
    d["elo"] = (d["weight"] * d["value"] * ELO_PER_VALUE).round(1)
    pen = d.groupby("team")["elo"].sum().clip(upper=TEAM_CAP).round(1).to_dict()
    return pen, d.sort_values(["team", "elo"], ascending=[True, False]).reset_index(drop=True)
