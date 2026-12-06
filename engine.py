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


def build_rows(api_key, bankroll, model, state):
    """One row per side per game, using the best price across bookmakers."""
    rows = []
    for ev in fetch_odds(api_key):
        home, away = norm(ev["home_team"]), norm(ev["away_team"])
        if home not in state["elo"] or away not in state["elo"]:
            continue
        start = datetime.strptime(ev["commence_time"], "%Y-%m-%dT%H:%M:%SZ")
        et_date = (
            pd.Timestamp(start, tz="UTC").tz_convert("America/New_York").tz_localize(None).normalize()
        )
        p_home = float(model.predict_proba(features_for(state, home, away, et_date))[0, 1])

        best = {}
        for bk in ev["bookmakers"]:
            for mk in bk["markets"]:
                if mk["key"] != "h2h":
                    continue
                for o in mk["outcomes"]:
                    if o["price"] > best.get(o["name"], (0, ""))[0]:
                        best[o["name"]] = (o["price"], bk["title"])

        # Sydney time for display (UTC+11 in summer)
        local = start.replace(tzinfo=timezone.utc) + timedelta(hours=11)
        for team, opp, p in (
            (ev["home_team"], ev["away_team"], p_home),
            (ev["away_team"], ev["home_team"], 1 - p_home),
        ):
            if team not in best:
                continue
            odds, book = best[team]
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
            ))
    return pd.DataFrame(rows)
