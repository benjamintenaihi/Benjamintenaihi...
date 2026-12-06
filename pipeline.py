"""One call that downloads (or updates) results and retrains the model."""
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from data import fetch_range, season_of
from model import save_all, train_all

GAMES = Path("games.csv")
SEASONS_BACK = 3  # current season + 3 previous


def build_model(progress=None):
    """progress(done, total) is called while downloading. Returns an info dict."""
    today = pd.Timestamp.now(tz="America/New_York").date()
    first = date(season_of(today) - SEASONS_BACK, 10, 1)

    old = None
    start = first
    if GAMES.exists():
        old = pd.read_csv(GAMES, parse_dates=["date"])
        if not old.empty:
            start = max(first, old["date"].max().date() - timedelta(days=3))

    new, failed = fetch_range(start, today, progress)
    frames = [f for f in (old, new) if f is not None and not f.empty]
    if not frames:
        raise RuntimeError("No games downloaded. ESPN may be unreachable from this host.")
    games = pd.concat(frames, ignore_index=True)
    games["game_id"] = games["game_id"].astype(str)
    games = games.drop_duplicates("game_id").sort_values(["date", "game_id"]).reset_index(drop=True)
    games = games[games["date"] >= pd.Timestamp(first)]
    if failed > 5:
        raise RuntimeError(f"{failed} days failed to download. Try again in a minute.")
    games.to_csv(GAMES, index=False)

    res, final, state = train_all(games)
    save_all(res, final, state)
    return dict(games=len(games), failed=failed, through=str(games["date"].max().date()))
