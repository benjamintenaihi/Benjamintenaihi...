"""Player-prop finder (The Odds API per-event odds) + a simple recent-form model.

Model: for each player/stat, take the last <=15 games from box scores (window is
about 21 days, so ~6-12 games). P(over) = average of
  - a normal approximation (sample mean / sd, with an sd floor), and
  - the smoothed hit rate vs the line.
It ignores matchup, minutes changes and teammates being out, so treat it as a
rough guide. A bet is only flagged when the best price also beats the market's
own de-vigged consensus.
"""
import math
import re
import unicodedata

import pandas as pd
import requests

from data import norm
from value import kelly

BASE = "https://api.the-odds-api.com/v4/sports/basketball_nba"

# market key -> (label, box-score columns that are summed)
MARKETS = {
    "player_points": ("Points", ["PTS"]),
    "player_rebounds": ("Rebounds", ["REB"]),
    "player_assists": ("Assists", ["AST"]),
    "player_points_rebounds_assists": ("Pts+Reb+Ast", ["PTS", "REB", "AST"]),
    "player_points_rebounds": ("Pts+Reb", ["PTS", "REB"]),
    "player_points_assists": ("Pts+Ast", ["PTS", "AST"]),
    "player_rebounds_assists": ("Reb+Ast", ["REB", "AST"]),
    "player_threes": ("3-pointers", ["TPM"]),
}
DEFAULT_MARKETS = [
    "player_points", "player_rebounds", "player_assists", "player_points_rebounds_assists",
]
# Bookmaker keys on The Odds API's Australian region (may be incomplete).
AU_BOOKS = {
    "sportsbet", "tab", "tabtouch", "neds", "ladbrokes_au", "pointsbetau", "bluebet", "betr_au",
    "playup", "topsport", "dabble_au", "boombet_au", "betright", "betfair_ex_au", "unibet",
}


def is_au(book_key):
    return book_key in AU_BOOKS or book_key.endswith("_au") or book_key.endswith("au")


def norm_name(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[.'’,-]", "", s)
    toks = [t for t in s.split() if t not in {"jr", "sr", "ii", "iii", "iv"}]
    return " ".join(toks)


def fetch_events(api_key):
    """Upcoming games (does not use request credits)."""
    r = requests.get(f"{BASE}/events", params=dict(apiKey=api_key), timeout=30)
    r.raise_for_status()
    return r.json()


def fetch_event_props(api_key, event_id, markets, regions):
    """Returns (event JSON, requests remaining or None). Costs len(markets) x len(regions) credits."""
    r = requests.get(
        f"{BASE}/events/{event_id}/odds",
        params=dict(apiKey=api_key, regions=",".join(regions), markets=",".join(markets), oddsFormat="decimal"),
        timeout=30,
    )
    r.raise_for_status()
    return r.json(), r.headers.get("x-requests-remaining")


def prepare_logs(logs, games):
    """Attach dates + a normalised name key to box-score lines."""
    if logs is None or logs.empty:
        return pd.DataFrame()
    g = games[["game_id", "date"]].copy()
    g["game_id"] = g["game_id"].astype(str)
    out = logs.merge(g, on="game_id", how="left")
    out["key"] = out["player"].map(norm_name)
    return out.sort_values("date", ascending=False)


def series(logs, key, cols, n=15):
    """Recent per-game values (newest first) for a player and stat combination."""
    g = logs[logs["key"] == key]
    if g.empty:
        return []
    return g[cols].sum(axis=1).head(n).tolist()


def model_p_over(vals, line):
    """Probability the stat finishes above `line` (a half-point line like 25.5)."""
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / max(n - 1, 1)
    sd = max(math.sqrt(var), 1.5, 0.15 * mean)
    thr = math.floor(line) + 0.5
    z = (thr - mean) / sd
    normal_over = 1 - 0.5 * (1 + math.erf(z / math.sqrt(2)))
    hit = (sum(v > line for v in vals) + 1) / (n + 2)
    return min(max(0.5 * (normal_over + hit), 0.02), 0.98)


def build_prop_rows(event, logs, bankroll, au_only=True, kelly_fraction=0.25, stake_cap=0.01):
    """One row per player/market/line/side with model vs market numbers."""
    ct = event.get("commence_time")
    if ct and pd.Timestamp(ct) <= pd.Timestamp.now(tz="UTC"):
        return pd.DataFrame()  # game already started: these are in-play prices, so skip
    books = {}  # book key -> (title, is_au)
    groups = {}  # (player, market, line) -> {"Over": {bk: price}, "Under": {bk: price}}
    for bk in event.get("bookmakers", []):
        books[bk["key"]] = (bk.get("title", bk["key"]), is_au(bk["key"]))
        for mk in bk.get("markets", []):
            if mk["key"] not in MARKETS:
                continue
            for o in mk.get("outcomes", []):
                side, player, line, price = o.get("name"), o.get("description"), o.get("point"), o.get("price")
                if side not in ("Over", "Under") or not player or line is None or not price:
                    continue
                groups.setdefault((player, mk["key"], float(line)), {"Over": {}, "Under": {}})[side][bk["key"]] = price

    game = f"{event.get('away_team', '?')} @ {event.get('home_team', '?')}"
    rows = []
    for (player, mkey, line), sides in groups.items():
        if line == math.floor(line):
            continue  # integer lines can push; skip for a clean probability
        label, cols = MARKETS[mkey]
        vals = series(logs, norm_name(player), cols) if not logs.empty else []

        both = [b for b in sides["Over"] if b in sides["Under"]]
        cons_over = None
        if both:
            ps = []
            for b in both:
                po, pu = 1 / sides["Over"][b], 1 / sides["Under"][b]
                ps.append(po / (po + pu))
            cons_over = sum(ps) / len(ps)

        p_over = model_p_over(vals, line) if len(vals) >= 3 else None
        for side in ("Over", "Under"):
            cands = {b: p for b, p in sides[side].items() if (not au_only or books[b][1])}
            if not cands:
                continue
            b = max(cands, key=cands.get)
            odds = cands[b]
            model_p = None if p_over is None else (p_over if side == "Over" else 1 - p_over)
            cons = None if cons_over is None else (cons_over if side == "Over" else 1 - cons_over)
            edge = None if model_p is None else model_p * odds - 1
            stake = 0.0 if model_p is None else min(kelly_fraction * kelly(model_p, odds), stake_cap) * bankroll
            rows.append(dict(
                game=game, player=player, market=label, market_key=mkey, line=line, side=side,
                home_n=norm(event.get("home_team", "")), away_n=norm(event.get("away_team", "")),
                commence=event.get("commence_time"),
                odds=odds, book=books[b][0], au=books[b][1],
                model_p=model_p, consensus_p=cons, n_books=len(both),
                edge=edge, price_edge=None if cons is None else odds * cons - 1,
                stake=stake, n_games=len(vals),
                last5=", ".join(f"{v:g}" for v in vals[:5]),
                avg=(sum(vals) / len(vals)) if vals else None,
            ))
    return pd.DataFrame(rows)


def is_prop_value(df, min_edge, max_edge, min_books=2, min_games=6):
    """Edge in a believable range, best price beats consensus, and the model agrees with the side."""
    if df.empty:
        return pd.Series([], dtype=bool)
    return (
        (df["edge"].fillna(-1) >= min_edge)
        & (df["edge"].fillna(-1) <= max_edge)
        & (df["price_edge"].fillna(-1) > 0)
        & (df["model_p"].fillna(0) > df["consensus_p"].fillna(1))
        & (df["n_books"] >= min_books)
        & (df["n_games"] >= min_games)
    )
