"""Auto-settlement of logged bets from final scores and box scores (ESPN).

Only bets logged from the Bets/Props cards carry a machine-readable `spec`.
Hand-typed bets are never touched. Multis settle only when every leg is settleable
(or one leg has already lost).
"""
import json
from datetime import date, timedelta

import pandas as pd

from data import norm
from props import MARKETS, norm_name


def et_date(commence_iso):
    return pd.Timestamp(commence_iso).tz_convert("America/New_York").date().isoformat()


def ml_spec(team, home, away, commence):
    return dict(type="ml", team=norm(team), home=norm(home), away=norm(away), date=et_date(commence))


def prop_spec(player, market_key, line, side, home, away, commence):
    return dict(type="prop", player=player, market_key=market_key, line=float(line), side=side,
                home=norm(home), away=norm(away), date=et_date(commence))


def dumps(spec):
    return json.dumps(spec, separators=(",", ":"))


def _find_game(games, spec):
    target = pd.Timestamp(spec["date"])
    m = (
        (games["home"] == spec["home"]) & (games["away"] == spec["away"])
        & ((games["date"] - target).abs() <= pd.Timedelta(days=1))
    )
    hit = games[m]
    return None if hit.empty else hit.iloc[0]


def leg_result(spec, games, box_fn):
    """Returns (result, reason): result is 'won' | 'lost' | 'void' | None (can't settle yet)."""
    if not spec:
        return None, ""
    g = _find_game(games, spec)
    if g is None:
        return None, ""
    if spec["type"] == "ml":
        winner = g["home"] if g["home_pts"] > g["away_pts"] else g["away"]
        res = "won" if spec["team"] == winner else "lost"
        return res, f"{g['away']} {int(g['away_pts'])} - {int(g['home_pts'])} {g['home']}"
    if spec["type"] == "prop":
        rows = box_fn(str(g["game_id"]))
        if not rows:  # download failed or no box score yet: leave pending
            return None, ""
        cols = MARKETS[spec["market_key"]][1]
        key = norm_name(spec["player"])
        mine = [r for r in rows if norm_name(r["player"]) == key]
        if not mine:
            return "void", f"{spec['player']} did not play"
        total = sum(sum(r.get(c, 0) for c in cols) for r in mine)
        line = spec["line"]
        if total == line:
            return "void", f"{spec['player']} {total:g} (push)"
        over = total > line
        won = over if spec["side"] == "Over" else not over
        return ("won" if won else "lost"), f"{spec['player']} {total:g} vs {spec['side']} {line:g}"
    return None, ""


def pending_range(df):
    """(first, last) dates to download for pending settleable bets, or None."""
    dates = []
    for _, row in df.iterrows():
        if row["result"] != "pending" or not row.get("spec"):
            continue
        try:
            spec = json.loads(row["spec"])
        except ValueError:
            continue
        specs = [leg.get("spec") for leg in spec["legs"]] if spec.get("type") == "multi" else [spec]
        dates += [s["date"] for s in specs if s]
    if not dates:
        return None
    today = pd.Timestamp.now(tz="America/New_York").date()
    first = date.fromisoformat(min(dates)) - timedelta(days=1)
    last = min(date.fromisoformat(max(dates)) + timedelta(days=1), today)
    return (first, last) if last >= first else None


def settle_pending(df, games, box_fn):
    """Returns a list of proposals: dict(idx, bet, result, odds (or None), why)."""
    out = []
    for idx, row in df.iterrows():
        if row["result"] != "pending" or not row.get("spec"):
            continue
        try:
            spec = json.loads(row["spec"])
        except ValueError:
            continue
        t = spec.get("type")
        if t in ("ml", "prop"):
            res, why = leg_result(spec, games, box_fn)
            if res:
                out.append(dict(idx=idx, bet=row["bet"], result=res, odds=None, why=why))
        elif t == "multi":
            legs = spec["legs"]
            rs = [leg_result(leg.get("spec"), games, box_fn) for leg in legs]
            results = [r for r, _ in rs]
            whys = "; ".join(w for _, w in rs if w)
            if "lost" in results:
                out.append(dict(idx=idx, bet=row["bet"], result="lost", odds=None, why=whys))
            elif any(r is None for r in results):
                continue
            else:
                live = [leg for leg, r in zip(legs, results) if r != "void"]
                if not live:
                    out.append(dict(idx=idx, bet=row["bet"], result="void", odds=None, why=whys))
                else:
                    new_odds = None
                    if len(live) < len(legs):  # void legs drop out of the price
                        new_odds = 1.0
                        for leg in live:
                            new_odds *= float(leg["odds"])
                        new_odds = round(new_odds, 2)
                        whys += " (void leg dropped, odds recalculated)"
                    out.append(dict(idx=idx, bet=row["bet"], result="won", odds=new_odds, why=whys))
    return out
