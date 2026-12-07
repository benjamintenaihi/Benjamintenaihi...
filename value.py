"""Odds helpers + CLI: print value bets.

Setup:  export ODDS_API_KEY=your_key   (free tier at the-odds-api.com)
Run:    python value.py
"""
import os
from datetime import datetime

import pandas as pd
import requests

MIN_EDGE = 0.04
HFA = 70.0
FEATURES = ["elo_diff", "rest_diff", "home_b2b", "away_b2b"]


def edge(p, odds):
    """Expected profit per 1 unit staked at decimal odds."""
    return p * odds - 1


def kelly(p, odds):
    b = odds - 1
    f = (p * b - (1 - p)) / b
    return max(0.0, f)


def fetch_odds(key):
    r = requests.get(
        "https://api.the-odds-api.com/v4/sports/basketball_nba/odds",
        params=dict(apiKey=key, regions="au", markets="h2h", oddsFormat="decimal"),
        timeout=30,
    )
    r.raise_for_status()
    fetch_odds.last_remaining = r.headers.get("x-requests-remaining")  # Odds API credits left
    return r.json()


def features_for(state, home, away, date):
    """home/away are full team names; date is a naive US-Eastern Timestamp."""
    elo = state["elo"]
    last = state["last_date"]

    def rest(t):
        if t not in last:
            return 7
        return min((date - datetime.strptime(last[t], "%Y-%m-%d")).days, 7)

    rh, ra = rest(home), rest(away)
    return pd.DataFrame(
        [dict(
            elo_diff=elo.get(home, 1500) + HFA - elo.get(away, 1500),
            rest_diff=rh - ra,
            home_b2b=int(rh == 1),
            away_b2b=int(ra == 1),
        )]
    )[FEATURES]


def main():
    from engine import build_rows, load_model

    key = os.environ["ODDS_API_KEY"]
    model, state = load_model()
    df = build_rows(key, float(os.environ.get("BANKROLL", 1000)), model, state)
    if df.empty:
        print("No games found.")
        return
    cols = ["game", "team", "book", "odds", "model_p", "implied_p", "edge", "stake"]
    print(df.sort_values("edge", ascending=False)[cols].round(3).to_string(index=False))
    print(f"\nValue bets (edge >= {MIN_EDGE:.0%}):")
    from engine import is_value

    v = df[is_value(df, MIN_EDGE, 0.10)].sort_values("edge", ascending=False)[cols].round(3)
    print(v.to_string(index=False) if not v.empty else "None right now.")


if __name__ == "__main__":
    main()
