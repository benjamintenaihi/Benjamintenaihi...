"""Bet log helpers: schema, import, profit/ROI."""
import pandas as pd

COLUMNS = ["placed", "game", "bet", "book", "odds", "stake", "model_p", "result", "note", "kind", "spec"]
RESULTS = ["pending", "won", "lost", "void"]


def normalize(df):
    """Make any uploaded/edited table match the schema and clean types."""
    df = df.copy()
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = None
    df = df[COLUMNS]
    df["odds"] = pd.to_numeric(df["odds"], errors="coerce")
    df["stake"] = pd.to_numeric(df["stake"], errors="coerce")
    df["model_p"] = pd.to_numeric(df["model_p"], errors="coerce")
    df["result"] = df["result"].astype(str).str.lower().where(lambda s: s.isin(RESULTS), "pending")
    for c in ("placed", "game", "bet", "book", "note", "kind", "spec"):
        df[c] = df[c].fillna("").astype(str).replace("None", "")
    return df.dropna(subset=["odds", "stake"]).reset_index(drop=True)


def profit(df):
    """Profit per row: won = stake*(odds-1), lost = -stake, void/pending = 0."""
    p = pd.Series(0.0, index=df.index)
    won, lost = df["result"] == "won", df["result"] == "lost"
    p[won] = df.loc[won, "stake"] * (df.loc[won, "odds"] - 1)
    p[lost] = -df.loc[lost, "stake"]
    return p


def combine(legs):
    """Multi slip -> (combined decimal odds, model probability or None, description).
    legs: list of dicts with leg, odds and optional p (model probability).
    The model probability assumes the legs are independent."""
    odds = 1.0
    ps = []
    for leg in legs:
        odds *= float(leg["odds"])
        ps.append(leg.get("p"))
    p = None
    if ps and all(x is not None and x == x for x in ps):
        p = 1.0
        for x in ps:
            p *= float(x)
    desc = " + ".join(f"{leg['leg']} @{float(leg['odds']):.2f}" for leg in legs)
    return odds, p, desc


def summary(df):
    settled = df[df["result"].isin(["won", "lost"])]
    staked = settled["stake"].sum()
    pl = profit(df).sum()
    return dict(
        bets=len(df),
        pending=int((df["result"] == "pending").sum()),
        settled=len(settled),
        wins=int((settled["result"] == "won").sum()),
        staked=float(staked),
        profit=float(pl),
        roi=float(pl / staked) if staked else 0.0,
    )
