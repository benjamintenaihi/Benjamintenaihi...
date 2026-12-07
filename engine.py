"""Shared logic for the app: turn live odds into model-vs-market rows."""
import json
from datetime import datetime, timedelta, timezone

import joblib
import pandas as pd

from data import norm
from value import edge, features_for, fetch_odds, kelly

KELLY_FRACTION = 0.25
MAX_STAKE = 0.02


def load_model():
    return joblib.load("model.joblib"), json.load(open("state.json"))


def build_rows(api_key, bankroll, model, state, penalties=None):
    """One row per side per game, using the best price across bookmakers.
    penalties: optional {team: Elo points lost to injuries}."""
    penalties = penalties or {}
    rows = []
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    fetched_at = pd.Timestamp.now(tz="UTC").isoformat()
    events = fetch_odds(api_key)
    for ev in events:
        home, away = norm(ev["home_team"]), norm(ev["away_team"])
        if home not in state["elo"] or away not in state["elo"]:
            continue
        start = datetime.strptime(ev["commence_time"], "%Y-%m-%dT%H:%M:%SZ")
        et_date = (
            pd.Timestamp(start, tz="UTC").tz_convert("America/New_York").tz_localize(None).normalize()
        )
        X = features_for(state, home, away, et_date)
        pen_h, pen_a = penalties.get(home, 0.0), penalties.get(away, 0.0)
        X.loc[0, "elo_diff"] += pen_a - pen_h  # a depleted home team lowers the diff
        p_home = float(model.predict_proba(X)[0, 1])

        best = {}
        fair = {}  # team -> list of de-vigged win probabilities, one per bookmaker
        for bk in ev["bookmakers"]:
            for mk in bk["markets"]:
                if mk["key"] != "h2h":
                    continue
                outs = [o for o in mk["outcomes"] if o["name"] in (ev["home_team"], ev["away_team"])]
                for o in outs:
                    if o["price"] > best.get(o["name"], (0, ""))[0]:
                        best[o["name"]] = (o["price"], bk["title"])
                if len(outs) == 2:  # remove the bookmaker's margin
                    total = sum(1 / o["price"] for o in outs)
                    for o in outs:
                        fair.setdefault(o["name"], []).append((1 / o["price"]) / total)

        # Sydney time for display (UTC+11 in summer)
        local = start.replace(tzinfo=timezone.utc) + timedelta(hours=11)
        for team, opp, p in (
            (ev["home_team"], ev["away_team"], p_home),
            (ev["away_team"], ev["home_team"], 1 - p_home),
        ):
            if team not in best:
                continue
            odds, book = best[team]
            cons = fair.get(team, [])
            consensus_p = sum(cons) / len(cons) if cons else None
            stake = min(KELLY_FRACTION * kelly(p, odds), MAX_STAKE) * bankroll
            rows.append(dict(
                game=f"{away} @ {home}",
                start=local,
                team=team,
                opponent=opp,
                is_home=(team == ev["home_team"]),
                book=book,
                odds=odds,
                model_p=p,
                implied_p=1 / odds,
                edge=edge(p, odds),
                stake=stake,
                home_n=home,
                away_n=away,
                commence=ev["commence_time"],
                # prices on a game that has started are in-play prices; a pre-game model can't be compared to them
                started=start <= now_utc,
                fetched_at=fetched_at,
                consensus_p=consensus_p,
                n_books=len(cons),
                inj_self=penalties.get(norm(team), 0.0),
                inj_opp=penalties.get(norm(opp), 0.0),
                # does the best price beat the market's own fair price?
                price_edge=(odds * consensus_p - 1) if consensus_p else None,
            ))
    out = pd.DataFrame(rows)
    out.attrs["remaining"] = getattr(fetch_odds, "last_remaining", None)
    return out


def is_value(df, min_edge, max_edge, min_books=3):
    """Model edge in a believable range AND the best price beats the market consensus."""
    started = df["started"].fillna(False).astype(bool) if "started" in df else False
    return (
        (df["edge"] >= min_edge)
        & (df["edge"] <= max_edge)
        & (df["price_edge"].fillna(-1) > 0)
        & (df["n_books"] >= min_books)
        & ~started
    )
