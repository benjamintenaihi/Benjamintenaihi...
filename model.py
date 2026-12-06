"""Elo + rest features -> logistic regression, with walk-forward backtest.

CLI:  python model.py   (reads games.csv, writes preds.csv, model.joblib, state.json)
"""
import json
from collections import defaultdict

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss

BASE = 1500.0
HFA = 70.0        # home-court advantage in Elo points
K = 20.0
CARRYOVER = 0.75  # regress ratings toward mean between seasons
FEATURES = ["elo_diff", "rest_diff", "home_b2b", "away_b2b"]


def rest_days(last_date, team, date):
    if team not in last_date:
        return 7
    return min((date - last_date[team]).days, 7)


def build_features(games):
    """Walk games in date order; features use only information before each game."""
    elo = defaultdict(lambda: BASE)
    last_date, last_season = {}, {}
    rows = []
    for g in games.itertuples():
        for t in (g.home, g.away):
            if t in last_season and last_season[t] != g.season:
                elo[t] = CARRYOVER * elo[t] + (1 - CARRYOVER) * BASE
            last_season[t] = g.season

        rh = rest_days(last_date, g.home, g.date)
        ra = rest_days(last_date, g.away, g.date)
        diff = elo[g.home] + HFA - elo[g.away]
        rows.append(
            dict(
                elo_diff=diff,
                rest_diff=rh - ra,
                home_b2b=int(rh == 1),
                away_b2b=int(ra == 1),
                home_win=int(g.home_pts > g.away_pts),
            )
        )

        # Elo update with margin-of-victory multiplier
        p_home = 1 / (1 + 10 ** (-diff / 400))
        won = g.home_pts > g.away_pts
        mov = abs(g.home_pts - g.away_pts)
        winner_diff = diff if won else -diff
        mult = ((mov + 3) ** 0.8) / (7.5 + 0.006 * winner_diff)
        delta = K * mult * ((1 if won else 0) - p_home)
        elo[g.home] += delta
        elo[g.away] -= delta
        last_date[g.home] = last_date[g.away] = g.date

    feats = pd.DataFrame(rows, index=games.index)
    state = {
        "elo": dict(elo),
        "last_date": {t: d.strftime("%Y-%m-%d") for t, d in last_date.items()},
        "last_season": {t: int(s) for t, s in last_season.items()},
    }
    return feats, state


def train_all(games):
    """Returns (out-of-sample predictions, final model, state)."""
    games = games.sort_values(["date", "game_id"]).reset_index(drop=True)
    feats, state = build_features(games)
    df = pd.concat([games, feats], axis=1)

    seasons = sorted(df["season"].unique())
    if len(seasons) < 3:
        raise ValueError(f"Need at least 3 seasons of data for a backtest, got {len(seasons)}.")
    out = []
    # Walk-forward: train on all earlier seasons, test on the next one
    for s in seasons[2:]:
        train = df[df["season"] < s]
        test = df[df["season"] == s]
        m = LogisticRegression(max_iter=1000).fit(train[FEATURES], train["home_win"])
        t = test.copy()
        t["p_home"] = m.predict_proba(test[FEATURES])[:, 1]
        out.append(t)
    res = pd.concat(out)
    final = LogisticRegression(max_iter=1000).fit(df[FEATURES], df["home_win"])
    return res, final, state


def save_all(res, final, state):
    res.to_csv("preds.csv", index=False)
    joblib.dump(final, "model.joblib")
    with open("state.json", "w") as f:
        json.dump(state, f)


def main():
    games = pd.read_csv("games.csv", parse_dates=["date"])
    res, final, state = train_all(games)

    y, p = res["home_win"], res["p_home"]
    base = np.full(len(y), y.mean())
    print(f"Out-of-sample games: {len(res)}")
    print(f"Accuracy : {accuracy_score(y, p > 0.5):.3f}  (always-home: {max(y.mean(), 1 - y.mean()):.3f})")
    print(f"Log loss : {log_loss(y, p):.4f}  (constant baseline: {log_loss(y, base):.4f})")
    print(f"Brier    : {brier_score_loss(y, p):.4f}")
    print("\nCalibration (predicted vs actual home win rate):")
    bins = pd.cut(p, [0, .3, .4, .5, .6, .7, .8, 1])
    print(res.groupby(bins, observed=True).agg(n=("home_win", "size"), pred=("p_home", "mean"), actual=("home_win", "mean")).round(3))
    save_all(res, final, state)
    print("\nSaved preds.csv, model.joblib, state.json")


if __name__ == "__main__":
    main()
