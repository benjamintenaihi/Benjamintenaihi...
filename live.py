"""Live scores (ESPN scoreboard) + a rough in-game win probability.

The in-game probability is a simple score/time model on top of the pre-game model.
It is for watching games, NOT for betting on: it ignores who is on the floor, fouls,
possession and so on, and live bookmaker prices move faster than this updates.
"""
import math
from statistics import NormalDist

import pandas as pd
import requests

from data import norm

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
_ND = NormalDist()
GAME_SD = 12.0  # typical sd of an NBA final margin, in points


def _int(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def fetch_live():
    """Today's games (any state) as a DataFrame. Raises on network errors."""
    r = requests.get(URL, params=dict(limit=100), timeout=15)
    r.raise_for_status()
    rows = []
    for ev in r.json().get("events", []):
        try:
            st = ev["status"]
            comps = ev["competitions"][0]["competitors"]
            home = next(c for c in comps if c.get("homeAway") == "home")
            away = next(c for c in comps if c.get("homeAway") == "away")
            rows.append(dict(
                game_id=str(ev["id"]),
                start=ev.get("date"),
                state=st["type"].get("state", "pre"),  # pre | in | post
                detail=st["type"].get("shortDetail", ""),
                period=_int(st.get("period")),
                clock=str(st.get("displayClock", "")),
                home=norm(home["team"]["displayName"]),
                away=norm(away["team"]["displayName"]),
                home_pts=_int(home.get("score")),
                away_pts=_int(away.get("score")),
            ))
        except (KeyError, StopIteration, TypeError):
            continue
    df = pd.DataFrame(rows)
    if not df.empty:
        order = {"in": 0, "pre": 1, "post": 2}
        df = df.sort_values(["state", "start"], key=lambda s: s.map(order) if s.name == "state" else s)
    return df.reset_index(drop=True)


def minutes_left(period, clock):
    """Minutes of game time left (overtime counts only the current 5 minutes)."""
    try:
        if ":" in clock:
            m, s = clock.split(":")
            c = int(m) + float(s) / 60
        else:  # "45.3" seconds format near the end of a period
            c = float(clock) / 60
    except ValueError:
        c = 0.0
    if period <= 4:
        return (4 - max(period, 1)) * 12 + c
    return c


def live_p_home(home_margin, mins_left, pre_p_home=None, period=1):
    """Rough P(home wins). The pre-game edge fades as the game runs out."""
    if mins_left <= 0:
        return 1.0 if home_margin > 0 else 0.0 if home_margin < 0 else 0.5
    p0 = min(max(pre_p_home if pre_p_home is not None else 0.58, 0.02), 0.98)
    pre_margin = GAME_SD * _ND.inv_cdf(p0)
    if period <= 4:
        frac = min(mins_left, 48) / 48
    else:
        frac = min(mins_left, 5) / 48
        pre_margin = 0.0  # overtime: teams are level on the pre-game margin
    sd = max(GAME_SD * math.sqrt(frac), 0.8)
    return _ND.cdf((home_margin + pre_margin * frac) / sd)


def attach_probs(live, pre_home_p=None):
    """Adds in-game win prob. pre_home_p: {(home, away): pre-game P(home)}."""
    if live.empty:
        return live
    pre_home_p = pre_home_p or {}
    out = live.copy()
    vals = []
    for r in out.itertuples():
        if r.state == "pre":
            vals.append(pre_home_p.get((r.home, r.away)))
        elif r.state == "post":
            vals.append(1.0 if r.home_pts > r.away_pts else 0.0)
        else:
            vals.append(live_p_home(
                r.home_pts - r.away_pts, minutes_left(r.period, r.clock),
                pre_home_p.get((r.home, r.away)), r.period,
            ))
    out["p_home"] = vals
    return out
