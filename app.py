"""Mobile-first NBA value-bet dashboard.  Run: streamlit run app.py"""
import os
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="NBA Value",
    page_icon="🏀",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# Tight, thumb-friendly layout
st.markdown(
    """
<style>
.block-container {padding: 1rem 0.8rem 4rem 0.8rem; max-width: 560px;}
h1 {font-size: 1.5rem !important; margin-bottom: 0.2rem;}
.stButton > button, .stDownloadButton > button {width: 100%; min-height: 3rem;}
.stTabs [data-baseweb="tab"] {padding: 0.6rem 0.9rem; font-size: 1rem;}
.card-title {font-size: 1.05rem; font-weight: 600; line-height: 1.3;}
.card-sub {opacity: 0.7; font-size: 0.85rem;}
.big {font-size: 1.5rem; font-weight: 700; line-height: 1.1;}
.lbl {opacity: 0.65; font-size: 0.72rem; text-transform: uppercase; letter-spacing: .04em;}
.pos {color: #1a9e55;} .neg {color: #c9453b;}
</style>
""",
    unsafe_allow_html=True,
)

REQUIRED = ["model.joblib", "state.json"]


def get_secret(name, default=""):
    try:
        return st.secrets[name]
    except Exception:
        return os.environ.get(name, default)


@st.cache_resource
def _load():
    from engine import load_model
    return load_model()


@st.cache_data(ttl=600, show_spinner=False)
def _rows(api_key, bankroll, pen=()):
    from engine import build_rows
    model, state = _load()
    return build_rows(api_key, bankroll, model, state, dict(pen))


@st.cache_data(ttl=1800, show_spinner=False)
def _injury_feed():
    from injuries import fetch_injuries
    return fetch_injuries()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _recent_logs(ids):
    from playerstats import fetch_logs
    return fetch_logs(list(ids))


def injury_adjustments():
    """Returns (penalties dict, detail DataFrame, warning text or None)."""
    from injuries import team_adjustments
    from playerstats import averages

    gpath = Path("games.csv")
    if not gpath.exists():
        return {}, pd.DataFrame(), "No game list yet, so injuries can't be weighted."
    gm = pd.read_csv(gpath, parse_dates=["date"])
    recent = gm[gm["date"] >= gm["date"].max() - pd.Timedelta(days=21)]
    ids = tuple(recent["game_id"].astype(str).tolist()[-220:])
    try:
        inj = _injury_feed()
        logs, failed = _recent_logs(ids)
        if logs.empty:
            return {}, pd.DataFrame(), "Player data didn't load, so injuries aren't applied."
        pen, detail = team_adjustments(inj, averages(logs, 1))
        warn = f"{failed} box score(s) failed to load." if failed else None
        return pen, detail, warn
    except Exception as ex:
        return {}, pd.DataFrame(), f"Injury data unavailable ({ex}). Predictions ignore injuries."


@st.cache_data(ttl=600, show_spinner=False)
def _events(api_key):
    from props import fetch_events
    return fetch_events(api_key)


@st.cache_data(ttl=1800, show_spinner=False)
def _event_props(api_key, event_id, markets, regions):
    from props import fetch_event_props
    return fetch_event_props(api_key, event_id, list(markets), list(regions))


def _recent_ids():
    """Same 21-day game window as the injury check, so box scores are shared via the cache."""
    gpath = Path("games.csv")
    if not gpath.exists():
        return ()
    gm = pd.read_csv(gpath, parse_dates=["date"])
    recent = gm[gm["date"] >= gm["date"].max() - pd.Timedelta(days=21)]
    return tuple(recent["game_id"].astype(str).tolist()[-220:])


@st.cache_data(ttl=600, show_spinner=False)
def _box(game_id):
    from playerstats import _fetch_game
    return _fetch_game(game_id)


def add_to_slip(leg, odds, p=None, key="", spec=None):
    st.session_state.setdefault("slip", []).append(dict(leg=leg, odds=float(odds), p=p, key=key, spec=spec))
    st.toast(f"Added to multi ({len(st.session_state['slip'])} legs)")


def pct(x):
    return f"{x * 100:.1f}%"


def card(r):
    e = r["edge"]
    cls = "pos" if e > 0 else "neg"
    side = "Home" if r["is_home"] else "Away"
    with st.container(border=True):
        st.markdown(
            f"<div class='card-title'>{r['team']}</div>"
            f"<div class='card-sub'>{side} vs {r['opponent']} · "
            f"{r['start']:%a %d %b, %-I:%M%p} · {r['book']}</div>",
            unsafe_allow_html=True,
        )
        c1, c2, c3 = st.columns(3)
        c1.markdown(f"<div class='lbl'>Odds</div><div class='big'>{r['odds']:.2f}</div>", unsafe_allow_html=True)
        c2.markdown(f"<div class='lbl'>Edge</div><div class='big {cls}'>{e * 100:+.1f}%</div>", unsafe_allow_html=True)
        c3.markdown(f"<div class='lbl'>Stake</div><div class='big'>${r['stake']:.0f}</div>", unsafe_allow_html=True)
        cons = r.get("consensus_p")
        cons_txt = f" · consensus {pct(cons)} ({int(r['n_books'])} books)" if pd.notna(cons) else ""
        st.caption(f"Model {pct(r['model_p'])} vs best price {pct(r['implied_p'])}{cons_txt}")
        if r.get("inj_self", 0) or r.get("inj_opp", 0):
            st.caption(f"🩹 Injury adj (Elo): {r['team']} −{r['inj_self']:.0f}, {r['opponent']} −{r['inj_opp']:.0f}")


st.title("🏀 NBA Value")

def run_build():
    """Download results + retrain, with a progress bar. Raises on failure."""
    from pipeline import build_model

    bar = st.progress(0.0, text="Downloading NBA results…")

    def cb(done, total):
        bar.progress(min(done / max(total, 1), 1.0) * 0.9, text=f"Downloading NBA results… {done}/{total} days")

    info = build_model(cb)
    bar.progress(1.0, text="Done")
    st.cache_data.clear()
    st.cache_resource.clear()
    st.session_state["built"] = info


missing = [f for f in REQUIRED if not Path(f).exists()]
if missing:
    st.info("First run: the model gets built from recent NBA results. It takes 1–3 minutes.")
    if st.button("🛠️ Build model"):
        try:
            run_build()
            st.rerun()
        except Exception as ex:
            st.error(f"Build failed: {ex}")
    st.stop()

if "built" in st.session_state:
    b = st.session_state.pop("built")
    st.success(f"Model built from {b['games']:,} games through {b['through']}.")

tab_bets, tab_props, tab_games, tab_inj, tab_players, tab_log, tab_model = st.tabs(
    ["Bets", "Props", "Games", "Injuries", "Players", "Log", "Model"]
)

api_key = get_secret("ODDS_API_KEY")

with st.expander("⚙️ Settings"):
    bankroll = st.number_input("Bankroll ($)", min_value=10.0, value=float(get_secret("BANKROLL", 1000)), step=50.0)
    min_edge = st.slider("Minimum edge", 0.0, 0.15, 0.04, 0.005, format="%.3f")
    max_edge = st.slider("Ignore edges above (likely model error)", 0.05, 0.30, 0.10, 0.01, format="%.2f")
    use_inj = st.toggle("Adjust for injuries (experimental)", value=True)
    if not api_key:
        api_key = st.text_input("Odds API key", type="password")
    if st.button("🔄 Refresh odds"):
        st.cache_data.clear()
        st.rerun()
    if st.button("🔁 Update results & retrain"):
        try:
            run_build()
            st.rerun()
        except Exception as ex:
            st.error(f"Update failed: {ex}")

pen, inj_detail, inj_warn = {}, pd.DataFrame(), None
if use_inj and Path("games.csv").exists():
    with st.spinner("Checking injuries (first load takes up to a minute)…"):
        pen, inj_detail, inj_warn = injury_adjustments()

df = pd.DataFrame()
err = None
if api_key:
    try:
        with st.spinner("Loading odds…"):
            df = _rows(api_key, bankroll, tuple(sorted(pen.items())))
    except Exception as ex:  # network, quota, bad key
        err = str(ex)
else:
    err = "Add your Odds API key in Settings."

# ---------------- Bets ----------------
with tab_bets:
    if err:
        st.warning(err)
    elif df.empty:
        st.info("No NBA games with odds right now.")
    else:
        import settle
        from engine import is_value

        v = df[is_value(df, min_edge, max_edge)].sort_values("edge", ascending=False)
        st.caption(
            f"{len(v)} value bet(s): edge {min_edge * 100:.1f}–{max_edge * 100:.0f}%, best price beats "
            f"market consensus, 3+ bookmakers · quarter Kelly, 2% cap"
        )
        if v.empty:
            st.info("Nothing passes the filters. That's normal: most games have no value.")
        for _, r in v.iterrows():
            card(r)
            key = f"{r['game']}|{r['team']}"
            if st.button(f"➕ Log bet: {r['team']} @ {r['odds']:.2f}", key=key):
                st.session_state.setdefault("log", []).append(
                    dict(placed=pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), game=r["game"],
                         bet=r["team"], book=r["book"], odds=r["odds"], stake=round(r["stake"], 2),
                         model_p=round(r["model_p"], 3), result="pending", note="", kind="ml",
                         spec=settle.dumps(settle.ml_spec(r["team"], r["home_n"], r["away_n"], r["commence"])))
                )
                st.toast("Logged")
            if st.button(f"🧩 Add to multi: {r['team']}", key="slip|" + key):
                add_to_slip(f"{r['team']} to win", r["odds"], r["model_p"], key=r["game"],
                            spec=settle.ml_spec(r["team"], r["home_n"], r["away_n"], r["commence"]))

# ---------------- Props ----------------
with tab_props:
    if not api_key:
        st.info("Add your Odds API key in Settings.")
    elif not Path("games.csv").exists():
        st.info("Build the model first so there's player data to compare against.")
    else:
        import settle
        from props import DEFAULT_MARKETS, MARKETS, build_prop_rows, is_prop_value, prepare_logs

        st.caption(
            "Compares each player line with his recent box scores and the market consensus. "
            "Props are mostly priced by US bookmakers, so Australian books may carry few or none."
        )
        try:
            events = _events(api_key)
        except Exception as ex:
            events = []
            st.warning(f"Couldn't load games: {ex}")

        if events:
            def ev_label(e):
                t = pd.Timestamp(e["commence_time"]).tz_convert("Australia/Sydney")
                return f"{e['away_team']} @ {e['home_team']} · {t:%a %-I:%M%p}"

            by_label = {ev_label(e): e["id"] for e in events}
            picked = st.multiselect("Games", list(by_label), max_selections=6)
            mk_pick = st.multiselect(
                "Markets", list(MARKETS), default=DEFAULT_MARKETS, format_func=lambda k: MARKETS[k][0]
            )
            regions = st.multiselect(
                "Bookmaker regions", ["au", "us"], default=["au", "us"],
                help="US prices give the market consensus. 'au' are the books you can bet with.",
            )
            au_only = st.toggle("Only prices at Australian books", value=True)
            cost = len(picked) * len(mk_pick) * max(len(regions), 1)
            st.caption(f"Loading costs about {cost} Odds API credits (free plan is ~500/month).")

            if st.button("🔎 Load props", disabled=not (picked and mk_pick and regions)):
                with st.spinner("Loading player box scores and prop odds…"):
                    logs_raw, _ = _recent_logs(_recent_ids())
                    gm = pd.read_csv("games.csv", parse_dates=["date"])
                    plogs = prepare_logs(logs_raw, gm)
                    frames, remaining, errs = [], None, []
                    for lab in picked:
                        try:
                            ev, remaining = _event_props(api_key, by_label[lab], tuple(mk_pick), tuple(regions))
                            frames.append(build_prop_rows(ev, plogs, bankroll, au_only=au_only))
                        except Exception as ex:
                            errs.append(f"{lab}: {ex}")
                    st.session_state["props"] = dict(
                        df=pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(),
                        remaining=remaining, errs=errs,
                    )

            pr = st.session_state.get("props")
            if pr:
                for e in pr["errs"]:
                    st.warning(e)
                if pr["remaining"] is not None:
                    st.caption(f"Odds API credits remaining: {pr['remaining']}")
                pdf = pr["df"]
                if pdf.empty:
                    st.info(
                        "No prop prices came back for those games. If you're using Australian books only, "
                        "they may not offer props. Try turning off 'Only prices at Australian books'."
                    )
                else:
                    show_all = st.toggle("Show every line, not just value", value=False)
                    view = pdf if show_all else pdf[is_prop_value(pdf, min_edge, max_edge)]
                    view = view.sort_values("edge", ascending=False)
                    st.caption(
                        f"{len(view)} of {len(pdf)} lines shown · edge {min_edge * 100:.1f}–{max_edge * 100:.0f}%, "
                        f"best price beats consensus, model agrees, 6+ recent games"
                    )
                    if view.empty:
                        st.info("Nothing passes the filters. That's normal for props.")
                    for i, r in view.head(25).iterrows():
                        with st.container(border=True):
                            st.markdown(
                                f"<div class='card-title'>{r['player']} · {r['side']} {r['line']:g} {r['market']}</div>"
                                f"<div class='card-sub'>{r['game']} · {r['book']}{' 🇦🇺' if r['au'] else ''}</div>",
                                unsafe_allow_html=True,
                            )
                            c1, c2, c3 = st.columns(3)
                            e = r["edge"]
                            c1.markdown(f"<div class='lbl'>Odds</div><div class='big'>{r['odds']:.2f}</div>", unsafe_allow_html=True)
                            if pd.notna(e):
                                c2.markdown(f"<div class='lbl'>Edge</div><div class='big {'pos' if e > 0 else 'neg'}'>{e * 100:+.1f}%</div>", unsafe_allow_html=True)
                            else:
                                c2.markdown("<div class='lbl'>Edge</div><div class='big'>n/a</div>", unsafe_allow_html=True)
                            c3.markdown(f"<div class='lbl'>Stake</div><div class='big'>${r['stake']:.0f}</div>", unsafe_allow_html=True)
                            mp = f"model {pct(r['model_p'])}" if pd.notna(r["model_p"]) else "model n/a (too few games)"
                            cp = f" · consensus {pct(r['consensus_p'])} ({int(r['n_books'])} books)" if pd.notna(r["consensus_p"]) else ""
                            st.caption(f"{mp}{cp}")
                            if r["n_games"]:
                                st.caption(f"Last {int(r['n_games'])} games avg {r['avg']:.1f} · recent: {r['last5']}")
                            desc = f"{r['player']} {r['side']} {r['line']:g} {r['market']}"
                            pspec = settle.prop_spec(r["player"], r["market_key"], r["line"], r["side"],
                                                     r["home_n"], r["away_n"], r["commence"])
                            b1, b2 = st.columns(2)
                            if b1.button("➕ Log bet", key=f"pl{i}"):
                                st.session_state.setdefault("log", []).append(dict(
                                    placed=pd.Timestamp.now(tz="Australia/Sydney").strftime("%Y-%m-%d %H:%M"),
                                    game=r["game"], bet=desc, book=r["book"], odds=r["odds"],
                                    stake=round(r["stake"], 2),
                                    model_p=None if pd.isna(r["model_p"]) else round(r["model_p"], 3),
                                    result="pending", note="prop", kind="prop", spec=settle.dumps(pspec)))
                                st.toast("Logged")
                            if b2.button("🧩 Add to multi", key=f"ps{i}"):
                                add_to_slip(desc, r["odds"], None if pd.isna(r["model_p"]) else r["model_p"],
                                            key=r["player"], spec=pspec)
                    st.warning(
                        "Prop model = recent averages only. It ignores matchup, minutes changes and who else is "
                        "out. Beating the market consensus is the real test, so paper trade first."
                    )

# ---------------- Games ----------------
with tab_games:
    if df.empty:
        st.info("Load odds to see games.")
    else:
        for game, g in df.groupby("game", sort=False):
            with st.container(border=True):
                st.markdown(f"<div class='card-title'>{game}</div>", unsafe_allow_html=True)
                for _, r in g.iterrows():
                    st.markdown(
                        f"**{r['team']}** · model {pct(r['model_p'])} · best {r['odds']:.2f} ({r['book']}) · "
                        f"edge {r['edge'] * 100:+.1f}%"
                    )
                    st.progress(float(r["model_p"]))

# ---------------- Injuries ----------------
with tab_inj:
    if not use_inj:
        st.info("Injury adjustment is off. Turn it on in Settings.")
    else:
        if inj_warn:
            st.warning(inj_warn)
        if inj_detail.empty:
            st.info("No injury data loaded.")
        else:
            st.caption(
                "Only players who played in the last 21 days are weighted (longer absences are already in the "
                "team rating). Elo points: roughly 28 Elo ≈ 1 point on the spread. Heuristic, not backtested."
            )
            only_today = st.toggle("Only teams playing in the odds feed", value=True)
            teams_today = set()
            if not df.empty:
                for g in df["game"]:
                    a, h = g.split(" @ ")
                    teams_today.update([a, h])
            shown = inj_detail[inj_detail["elo"] > 0]
            if only_today and teams_today:
                shown = shown[shown["team"].isin(teams_today)]
            if shown.empty:
                st.info("No weighted injuries for these teams right now.")
            for team, g in shown.groupby("team"):
                total = min(g["elo"].sum(), 200)
                with st.expander(f"{team} · −{total:.0f} Elo"):
                    for _, r in g.iterrows():
                        inj = f" ({r['injury']})" if r["injury"] else ""
                        st.markdown(f"**{r['player']}** · {r['status']}{inj} · −{r['elo']:.0f} Elo")
                        if r["comment"]:
                            st.caption(r["comment"])
            st.caption(f"{int((inj_detail['elo'] == 0).sum())} other listed injuries have no weight (not seen playing recently).")

# ---------------- Players ----------------
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _player_logs(ids):
    from playerstats import fetch_logs
    return fetch_logs(list(ids))


with tab_players:
    gpath = Path("games.csv")
    if not gpath.exists():
        st.info("Build the model first so there's a game list to pull player stats from.")
    else:
        gm = pd.read_csv(gpath, parse_dates=["date"])
        days = st.radio("Window", [7, 14, 30], index=1, horizontal=True, format_func=lambda d: f"Last {d} days")
        recent = gm[gm["date"] >= gm["date"].max() - pd.Timedelta(days=days)]
        ids = tuple(recent["game_id"].astype(str).tolist()[-200:])
        st.caption(f"{len(ids)} games in window. Loading takes about 10–30 seconds the first time, then it's cached.")
        if st.button("📊 Load player stats"):
            with st.spinner(f"Downloading {len(ids)} box scores…"):
                st.session_state["plogs"] = _player_logs(ids)

        if "plogs" in st.session_state:
            logs, failed = st.session_state["plogs"]
            if logs.empty:
                st.warning("No player data came back. ESPN may have changed its format or be unreachable.")
            else:
                from playerstats import averages

                if failed:
                    st.caption(f"{failed} game(s) failed to load and are missing.")
                c1, c2 = st.columns(2)
                team = c1.selectbox("Team", ["All"] + sorted(logs["team"].unique()))
                min_gp = c2.number_input("Min games", 1, 30, min(3, days // 3), 1)
                q = st.text_input("Search player")
                avg = averages(logs, int(min_gp))
                if team != "All":
                    avg = avg[avg["team"] == team]
                if q:
                    avg = avg[avg["player"].str.contains(q, case=False)]
                sort_by = st.selectbox("Sort by", ["PPG", "RPG", "APG", "MPG", "SPG", "BPG", "TPM"])
                avg = avg.sort_values(sort_by, ascending=False)
                st.dataframe(
                    avg[["player", "team", "GP", "MPG", "PPG", "RPG", "APG"]],
                    use_container_width=True, hide_index=True, height=420,
                )
                if not avg.empty:
                    who = st.selectbox("Player game log", avg["player"].tolist())
                    gl = logs[logs["player"] == who].merge(gm[["game_id", "date"]].astype({"game_id": str}), on="game_id")
                    gl = gl.sort_values("date")
                    st.line_chart(gl.set_index("date")[["PTS", "REB", "AST"]], height=220)
                    st.dataframe(
                        gl.sort_values("date", ascending=False)[["date", "team", "MIN", "PTS", "REB", "AST", "TPM"]]
                        .assign(date=lambda d: d["date"].dt.strftime("%d %b")),
                        use_container_width=True, hide_index=True,
                    )

# ---------------- Log ----------------
with tab_log:
    from betlog import COLUMNS, RESULTS, normalize, summary, profit

    log = st.session_state.setdefault("log", [])
    slip = st.session_state.setdefault("slip", [])

    # --- multi (parlay) slip ---
    with st.expander(f"🧩 Multi slip ({len(slip)} leg{'s' if len(slip) != 1 else ''})", expanded=bool(slip)):
        from betlog import combine

        with st.form("add_leg", clear_on_submit=True):
            lc1, lc2 = st.columns([3, 1])
            leg_txt = lc1.text_input("Add a leg (e.g. Booker over 25.5 points)")
            leg_odds = lc2.number_input("Odds", min_value=1.01, value=1.90, step=0.05, format="%.2f")
            if st.form_submit_button("Add leg", use_container_width=True) and leg_txt.strip():
                slip.append(dict(leg=leg_txt.strip(), odds=float(leg_odds), p=None, key=""))
                st.rerun()

        if not slip:
            st.caption("Add legs here, or tap 🧩 Add to multi on a bet or prop card.")
        else:
            for n, leg in enumerate(slip):
                lc1, lc2 = st.columns([5, 1])
                lc1.markdown(f"**{leg['leg']}** · {leg['odds']:.2f}")
                if lc2.button("✕", key=f"rm{n}"):
                    slip.pop(n)
                    st.rerun()
            keys = [l["key"] for l in slip if l["key"]]
            if len(keys) != len(set(keys)):
                st.warning("Two legs share a player or game. They're linked, so the real chance isn't the "
                           "product of each leg, and bookmakers may price or reject these.")
            if len(slip) < 2:
                st.caption("A multi needs at least 2 legs.")
            else:
                m_odds, m_p, m_desc = combine(slip)
                mc1, mc2 = st.columns(2)
                mc1.metric("Combined odds", f"{m_odds:.2f}")
                m_stake = mc2.number_input("Stake ($)", min_value=0.0, value=10.0, step=5.0, key="multi_stake")
                st.caption(f"Pays ${m_stake * m_odds:.2f} if every leg wins (profit ${m_stake * (m_odds - 1):.2f}).")
                if m_p is not None:
                    st.caption(f"Model chance all legs win: {pct(m_p)} (assumes legs are independent). "
                               f"Break-even is {pct(1 / m_odds)}. Every extra leg adds more bookmaker margin.")
                mbook = st.text_input("Bookmaker (optional)", key="multi_book")
                if st.button("✅ Save multi to log", use_container_width=True):
                    import settle

                    mspec = dict(type="multi", legs=[dict(leg=l["leg"], odds=l["odds"], spec=l.get("spec")) for l in slip])
                    log.append(dict(
                        placed=pd.Timestamp.now(tz="Australia/Sydney").strftime("%Y-%m-%d %H:%M"),
                        game=f"{len(slip)}-leg multi", bet=m_desc, book=mbook.strip(),
                        odds=round(m_odds, 2), stake=m_stake,
                        model_p=None if m_p is None else round(m_p, 3), result="pending", note="multi",
                        kind="multi", spec=settle.dumps(mspec),
                    ))
                    st.session_state["slip"] = []
                    st.toast("Multi saved to Log")
                    st.rerun()
            if st.button("Clear slip", key="clear_slip"):
                st.session_state["slip"] = []
                st.rerun()

    # --- add your own bet ---
    with st.expander("➕ Add a bet", expanded=not log):
        with st.form("add_bet", clear_on_submit=True):
            sel = st.text_input("Bet (e.g. Phoenix Suns to win)")
            game = st.text_input("Game / event (optional)")
            c1, c2 = st.columns(2)
            odds_in = c1.number_input("Odds (decimal)", min_value=1.01, value=2.00, step=0.05, format="%.2f")
            stake_in = c2.number_input("Stake ($)", min_value=0.0, value=10.0, step=5.0)
            book_in = st.text_input("Bookmaker (optional)")
            c3, c4 = st.columns(2)
            result_in = c3.selectbox("Result", RESULTS)
            note_in = c4.text_input("Note (optional)")
            if st.form_submit_button("Save bet", use_container_width=True):
                if not sel.strip():
                    st.error("Enter what you bet on.")
                else:
                    log.append(dict(
                        placed=pd.Timestamp.now(tz="Australia/Sydney").strftime("%Y-%m-%d %H:%M"),
                        game=game.strip(), bet=sel.strip(), book=book_in.strip(),
                        odds=odds_in, stake=stake_in, model_p=None, result=result_in, note=note_in.strip(),
                        kind="manual", spec="",
                    ))
                    st.rerun()

    # --- restore from a saved CSV ---
    up = st.file_uploader("Restore a saved log (CSV)", type="csv")
    if up is not None and st.session_state.get("_restored") != up.name + str(up.size):
        try:
            st.session_state["log"] = normalize(pd.read_csv(up)).to_dict("records")
            st.session_state["_restored"] = up.name + str(up.size)
            st.rerun()
        except Exception as ex:
            st.error(f"Couldn't read that file: {ex}")

    if not log:
        st.info("No bets yet. Add one above, or restore your saved CSV.")
    else:
        ldf = normalize(pd.DataFrame(log))
        s = summary(ldf)
        m1, m2, m3 = st.columns(3)
        m1.metric("Profit", f"${s['profit']:+.2f}")
        m2.metric("ROI", f"{s['roi'] * 100:+.1f}%")
        m3.metric("Record", f"{s['wins']}-{s['settled'] - s['wins']}")
        st.caption(f"{s['bets']} bets · {s['pending']} pending · ${s['staked']:.0f} staked on settled bets")

        # --- auto-settle bets that came from cards ---
        import settle

        n_auto = int(((ldf["result"] == "pending") & (ldf["spec"] != "")).sum())
        if n_auto:
            if st.button(f"🔄 Settle finished bets ({n_auto} eligible)", use_container_width=True):
                try:
                    from data import fetch_range

                    rng = settle.pending_range(ldf)
                    with st.spinner("Checking final scores and box scores…"):
                        games, failed = fetch_range(*rng) if rng else (pd.DataFrame(), 0)
                        props_ = settle.settle_pending(ldf, games, _box) if not games.empty else []
                    st.session_state["settle"] = props_
                    st.session_state["settle_msg"] = (
                        "" if props_ else "Nothing to settle yet. Games may still be in progress, or ESPN hasn't "
                        "posted the results."
                    ) + (f" ({failed} day(s) failed to download.)" if failed else "")
                except Exception as ex:
                    st.session_state["settle"] = []
                    st.session_state["settle_msg"] = f"Couldn't check results: {ex}"
            if st.session_state.get("settle_msg"):
                st.info(st.session_state["settle_msg"])
            props_ = st.session_state.get("settle") or []
            if props_:
                st.markdown("**Proposed results. Check them, then apply.**")
                for p in props_:
                    icon = {"won": "✅", "lost": "❌", "void": "➖"}[p["result"]]
                    extra = f" · new odds {p['odds']:.2f}" if p["odds"] else ""
                    st.markdown(f"{icon} **{p['result'].upper()}** · {p['bet']}{extra}")
                    st.caption(p["why"])
                if st.button("Apply these results", type="primary", use_container_width=True):
                    for p in props_:
                        i = p["idx"]
                        if i in ldf.index and ldf.loc[i, "bet"] == p["bet"] and ldf.loc[i, "result"] == "pending":
                            ldf.loc[i, "result"] = p["result"]
                            if p["odds"]:
                                ldf.loc[i, "odds"] = p["odds"]
                    st.session_state["log"] = ldf.to_dict("records")
                    st.session_state["settle"], st.session_state["settle_msg"] = [], ""
                    st.rerun()
        else:
            st.caption("Auto-settle works for bets logged from the Bets and Props cards. "
                       "Hand-typed bets are settled with the Result cell below.")

        st.caption("Tap a Result cell to settle a bet. Select a row and press the bin icon to delete it.")
        edited = st.data_editor(
            ldf,
            hide_index=True,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "kind": None,
                "spec": None,
                "result": st.column_config.SelectboxColumn("result", options=RESULTS, required=True),
                "odds": st.column_config.NumberColumn("odds", format="%.2f", min_value=1.01),
                "stake": st.column_config.NumberColumn("stake", format="%.2f", min_value=0.0),
                "model_p": st.column_config.NumberColumn("model_p", format="%.3f", disabled=True),
            },
            key="log_editor",
        )
        new_df = normalize(edited)
        if new_df.to_csv(index=False) != ldf.to_csv(index=False):  # csv compare: NaN-safe
            st.session_state["log"] = new_df.to_dict("records")
            st.rerun()

        st.download_button(
            "⬇️ Download log CSV (do this to keep it)",
            normalize(pd.DataFrame(st.session_state["log"])).to_csv(index=False),
            "bet_log.csv", "text/csv", use_container_width=True,
        )
        st.warning("The log lives in this session only. If the app restarts it's cleared, so download the CSV "
                   "after changes and restore it here next time.")

# ---------------- Model ----------------
with tab_model:
    p = Path("preds.csv")
    if not p.exists():
        st.info("Run model.py to generate backtest results.")
    else:
        import numpy as np
        from sklearn.metrics import accuracy_score, log_loss

        res = pd.read_csv(p)
        y, pr = res["home_win"], res["p_home"]
        c1, c2 = st.columns(2)
        c1.metric("Games tested", f"{len(res):,}")
        c2.metric("Accuracy", pct(accuracy_score(y, pr > 0.5)))
        c1.metric("Log loss", f"{log_loss(y, pr):.4f}")
        c2.metric("Baseline", f"{log_loss(y, np.full(len(y), y.mean())):.4f}")
        st.caption("Calibration: predicted vs actual home win rate. Points should hug the diagonal.")
        res["bucket"] = pd.cut(pr, [0, .3, .4, .5, .6, .7, .8, 1])
        cal = res.groupby("bucket", observed=True).agg(pred=("p_home", "mean"), actual=("home_win", "mean")).reset_index(drop=True)
        st.line_chart(cal, height=240)
        st.warning(
            "Beating the baseline is not the same as beating the bookmaker. "
            "Compare against de-vigged closing odds before staking real money."
        )
