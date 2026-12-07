"""Session line-movement history: how best odds changed since the app first saw them."""
import pandas as pd


def key(game, team):
    return f"{game}|{team}"


def record(hist, df, move_pct=0.04):
    """Add a snapshot of df (engine.build_rows output) to hist, once per odds fetch.
    Returns the list of moves (>= move_pct change in best odds) since the previous snapshot."""
    if df is None or df.empty:
        return []
    stamp = df["fetched_at"].iloc[0] if "fetched_at" in df else None
    if stamp is not None and hist.get("_stamp") == stamp:
        return []  # same fetch (cached), nothing new
    hist["_stamp"] = stamp
    moves = []
    for r in df.itertuples():
        h = hist.setdefault(key(r.game, r.team), [])
        if h:
            prev = h[-1]["odds"]
            ch = r.odds / prev - 1
            if abs(ch) >= move_pct:
                moves.append(dict(game=r.game, team=r.team, old=prev, new=r.odds, change=ch))
        h.append(dict(ts=stamp, odds=float(r.odds)))
    return moves


def movers(hist, df):
    """Teams whose best odds changed since first seen, biggest move first."""
    rows = []
    if df is None or df.empty:
        return pd.DataFrame()
    for r in df.itertuples():
        h = hist.get(key(r.game, r.team), [])
        if len(h) >= 2:
            first = h[0]["odds"]
            rows.append(dict(game=r.game, team=r.team, first=first, now=float(r.odds),
                             change=r.odds / first - 1, snapshots=len(h)))
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    return out.sort_values("change", key=lambda s: s.abs(), ascending=False).reset_index(drop=True)
