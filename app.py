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
.block-container {padding: 3.5rem 0.8rem 4rem 0.8rem; max-width: 560px;}
h1 {font-size: 1.5rem !important; margin-bottom: 0.2rem; line-height: 1.4 !important; padding-top: 0.3rem !important; overflow: visible !important;}
.stButton > button, .stDownloadButton > button {width: 100%; min-height: 3rem;}
.stTabs [data-baseweb="tab"] {padding: 0.6rem 0.9rem; font-size: 1rem;}
.card-title {font-size: 1.05rem; font-weight: 600; line-height: 1.3;}
.card-sub {opacity: 0.7; font-size: 0.85rem;}
.big {font-size: 1.5rem; font-weight: 700; line-height: 1.1;}
.lbl {opacity: 0.65; font-size: 0.72rem; text-transform: uppercase; letter-spacing: .04em;}
.pos {color: #1a9e55;} .neg {color: #c9453b;}
.stTabs [aria-selected="true"] {color: #C084FC;}
div[data-testid="stAlert"] {background: #1A0B2E; border: 1px solid #7E22CE; border-radius: 12px;}
div[data-testid="stAlert"] * {color: #D8B4FE;}
details {border: 1px solid #3B1D5E !important; background: #0D0614; border-radius: 12px;}
.stButton > button, .stDownloadButton > button {background: #14091F; border: 1px solid #7E22CE; color: #F3E8FF; border-radius: 12px;}
.stButton > button:hover, .stDownloadButton > button:hover {background: #7E22CE; border-color: #A855F7; color: #fff;}
.stButton > button[kind="primary"] {background: linear-gradient(135deg, #7E22CE, #A855F7); border: none; color: #fff;}
.grad {background: linear-gradient(90deg, #C084FC, #7E22CE); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; text-shadow: 0 0 18px rgba(168,85,247,.45);}
.stTabs [data-baseweb="tab-list"] {gap: 0.4rem; overflow-x: auto; padding-bottom: 0.3rem;}
.stTabs [data-baseweb="tab"] {background: #14091F; border: 1px solid #3B1D5E; border-radius: 999px; padding: 0.35rem 0.9rem; height: auto; white-space: nowrap;}
.stTabs [aria-selected="true"] {background: linear-gradient(135deg, #7E22CE, #A855F7); border-color: transparent;}
.stTabs [aria-selected="true"] p {color: #fff !important; font-weight: 600;}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {display: none;}
div[data-testid="stElementContainer"]:has(iframe[height="0"]) {position: absolute; height: 0; overflow: hidden; margin: 0;}
.limit {border-radius: 12px; padding: 0.8rem 1rem; margin: 0.4rem 0; font-size: 0.95rem;}
.limit.hit {background: #2A0A0F; border: 1px solid #DC2626; color: #FCA5A5;}
.limit.warn {background: #2A1D05; border: 1px solid #D97706; color: #FCD34D;}
.empty {text-align: center; padding: 1.6rem 1rem; border: 1px dashed #3B1D5E; border-radius: 16px; background: #0D0614; margin: 0.5rem 0 1rem 0;}
.empty .ic {font-size: 2rem; line-height: 1.2;}
.empty .t {font-weight: 600; color: #E9D5FF; margin-top: 0.3rem;}
.empty .s {opacity: 0.65; font-size: 0.85rem; margin-top: 0.2rem;}
</style>
""",
    unsafe_allow_html=True,
)


def empty_state(icon, title, sub=""):
    st.markdown(
        f"<div class='empty'><div class='ic'>{icon}</div><div class='t'>{title}</div>"
        f"<div class='s'>{sub}</div></div>",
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


@st.cache_data(ttl=540, show_spinner=False)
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


def add_to_slip(leg, odds, p=None, key="", spec=None, rerun=False):
    st.session_state.setdefault("slip", []).append(dict(leg=leg, odds=float(odds), p=p, key=key, spec=spec))
    msg = f"Added to multi ({len(st.session_state['slip'])} legs)"
    if rerun:  # inside an auto-refreshing panel: rerun the whole app so the Log tab updates
        st.session_state["_toast"] = msg
        st.rerun()
    st.toast(msg)


def syd(ts, fmt="%-I:%M%p"):
    """Format a timestamp (ISO string or Timestamp) in Sydney time."""
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t
    return t.tz_convert("Australia/Sydney").strftime(fmt).lower().replace("am", "am").replace("pm", "pm")


def frag(run_every=None):
    """st.fragment (auto-refreshing panel) when the Streamlit version has it, else a plain function."""
    def deco(fn):
        if not hasattr(st, "fragment"):
            return fn
        return st.fragment(run_every=run_every)(fn) if run_every else st.fragment(fn)
    return deco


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


st.markdown("<h1>🏀 <span class='grad'>NBA Value</span></h1>", unsafe_allow_html=True)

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

import json
import hashlib

try:
    from streamlit_js_eval import streamlit_js_eval
except Exception:  # package missing: the app still works, just without auto-save
    streamlit_js_eval = None

LS_KEY = "nba_value_state"


def _ls_load():
    """Restore the bet log and saved slips from this browser's storage, once per session."""
    if streamlit_js_eval is None or st.session_state.get("_ls_loaded"):
        return
    raw = streamlit_js_eval(
        js_expressions=f"JSON.stringify({{v: localStorage.getItem('{LS_KEY}')}})", key="ls_load"
    )
    if raw is None:
        return  # the browser hasn't answered yet
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
        v = obj.get("v") if isinstance(obj, dict) else None
        if v:
            data = json.loads(v)
            if not st.session_state.get("log") and data.get("log"):
                from betlog import normalize

                st.session_state["log"] = normalize(pd.DataFrame(data["log"])).to_dict("records")
            if not st.session_state.get("saved_slips") and data.get("slips"):
                st.session_state["saved_slips"] = data["slips"]
            for k, sk in (("daily", "lim_daily"), ("weekly", "lim_weekly"), ("open", "lim_open")):
                val = (data.get("limits") or {}).get(k)
                if val and not st.session_state.get(sk):
                    st.session_state[sk] = float(val)
    except Exception:
        pass
    st.session_state["_ls_loaded"] = True
    st.rerun()


_ls_load()


def limit_status(df, now, daily, weekly, open_):
    """Staking-rule check. df is a normalized bet log, now a naive Sydney time.
    Returns [(level, message)] with level 'hit' or 'warn' (warn = 80% of a limit)."""
    from betlog import profit

    if df.empty or not (daily or weekly or open_):
        return []
    placed = pd.to_datetime(df["placed"], errors="coerce")
    pl = profit(df)
    out = []

    def check(label, loss, lim, advice):
        if lim and loss >= lim:
            out.append(("hit", f"🛑 {label} loss limit reached: down ${loss:.0f} (limit ${lim:.0f}). {advice}"))
        elif lim and loss >= 0.8 * lim:
            out.append(("warn", f"⚠️ Close to your {label.lower()} loss limit: down ${loss:.0f} of ${lim:.0f}."))

    check("Daily", -pl[placed.dt.normalize() == now.normalize()].sum(), daily, "Stop betting for today.")
    check("Weekly", -pl[placed >= now - pd.Timedelta(days=7)].sum(), weekly, "Stop betting for now.")
    exposure = df.loc[df["result"] == "pending", "stake"].sum()
    if open_ and exposure >= open_:
        out.append(("hit", f"🛑 Open stakes are ${exposure:.0f} (limit ${open_:.0f}). Wait for bets to settle before adding more."))
    elif open_ and exposure >= 0.8 * open_:
        out.append(("warn", f"⚠️ Open stakes are ${exposure:.0f} of your ${open_:.0f} limit."))
    return out


def show_limit_banners():
    log = st.session_state.get("log") or []
    daily = float(st.session_state.get("lim_daily") or 0)
    weekly = float(st.session_state.get("lim_weekly") or 0)
    open_ = float(st.session_state.get("lim_open") or 0)
    if not log or not (daily or weekly or open_):
        return
    from betlog import normalize

    try:
        now = pd.Timestamp.now(tz="Australia/Sydney").tz_localize(None)
        for level, msg in limit_status(normalize(pd.DataFrame(log)), now, daily, weekly, open_):
            st.markdown(f"<div class='limit {level}'>{msg}</div>", unsafe_allow_html=True)
    except Exception:
        pass


show_limit_banners()

tab_bets, tab_live, tab_props, tab_games, tab_inj, tab_players, tab_log, tab_model = st.tabs(
    ["🎯 Bets", "📡 Live", "🎲 Props", "🏀 Games", "🩹 Injuries", "👤 Players", "📒 Log", "🧠 Model"]
)

if "_toast" in st.session_state:
    st.toast(st.session_state.pop("_toast"))

api_key = get_secret("ODDS_API_KEY")

with st.expander("⚙️ Settings"):
    bankroll = st.number_input("Bankroll ($)", min_value=10.0, value=float(get_secret("BANKROLL", 1000)), step=50.0)
    min_edge = st.slider("Minimum edge", 0.0, 0.15, 0.04, 0.005, format="%.3f")
    max_edge = st.slider("Ignore edges above (likely model error)", 0.05, 0.30, 0.10, 0.01, format="%.2f")
    use_inj = st.toggle("Adjust for injuries (experimental)", value=True)
    auto_odds_label = st.selectbox(
        "Auto-refresh odds", ["Off", "Every 10 min", "Every 20 min", "Every 30 min"], index=1,
        help="Each refresh uses 1 Odds API credit (free plan ~500/month). Only runs while the app is open.",
    )
    auto_live = st.toggle("Auto-refresh live scores (every 30s)", value=True)
    alerts_on = st.toggle("Alerts for new value bets and line moves", value=True)
    move_pct = st.slider("Line move alert size", 0.02, 0.15, 0.04, 0.01, format="%.2f")
    st.markdown("**Staking rules** (0 = off)")
    st.number_input("Daily loss limit ($)", min_value=0.0, step=10.0, key="lim_daily",
                    help="Warns when settled bets placed today are down by this much.")
    st.number_input("Weekly loss limit ($)", min_value=0.0, step=10.0, key="lim_weekly",
                    help="Same, for bets placed in the last 7 days.")
    st.number_input("Max open stakes ($)", min_value=0.0, step=10.0, key="lim_open",
                    help="Warns when your pending bets add up to this much.")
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

# ---------------- Bets (auto-refreshing) ----------------
AUTO_SECS = {"Off": None, "Every 10 min": 600, "Every 20 min": 1200, "Every 30 min": 1800}[auto_odds_label]


def move_caption(hist, r):
    h = hist.get(f"{r['game']}|{r['team']}", [])
    if len(h) < 2:
        return ""
    first, now = h[0]["odds"], float(r["odds"])
    if abs(now / first - 1) < 0.005:
        return f"Odds steady at {now:.2f} since {syd(h[0]['ts'])}"
    arrow = "▲ lengthened" if now > first else "▼ shortened"
    return f"Odds {first:.2f} → {now:.2f} {arrow} since {syd(h[0]['ts'])}"


def bets_panel():
    import movement
    import settle
    from engine import is_value

    d, e = df, err
    if api_key:
        try:
            d = _rows(api_key, bankroll, tuple(sorted(pen.items())))
            e = None
        except Exception as ex:  # network, quota, bad key
            e = str(ex)
    if e:
        st.warning(e)
        return
    if d.empty:
        empty_state("🌙", "No games with odds right now", "Check back closer to tip-off.")
        return

    hist = st.session_state.setdefault("odds_hist", {})
    moves = movement.record(hist, d, move_pct) if alerts_on else []
    v = d[is_value(d, min_edge, max_edge)].sort_values("edge", ascending=False)

    # alerts: new value bets and big line moves since the previous refresh
    alerts = st.session_state.setdefault("alerts", [])
    now_keys = {f"{r.game}|{r.team}" for r in v.itertuples()}
    prev = st.session_state.get("flagged")
    st.session_state["flagged"] = now_keys
    stamp = syd(d["fetched_at"].iloc[0])
    if alerts_on and prev is not None and (now_keys - prev):
        txt = "New value bet: " + ", ".join(sorted(k.split("|")[1] for k in now_keys - prev))
        alerts.insert(0, f"{stamp} 🔔 {txt}")
        st.toast("🔔 " + txt)
    if alerts_on and moves:
        top = sorted(moves, key=lambda m: -abs(m["change"]))[:3]
        txt = "Line move: " + "; ".join(f"{m['team']} {m['old']:.2f}→{m['new']:.2f}" for m in top)
        alerts.insert(0, f"{stamp} 📈 {txt}")
        st.toast("📈 " + txt)
    del alerts[30:]

    rem = d.attrs.get("remaining")
    n_started = int(d.drop_duplicates("game")["started"].sum()) if "started" in d else 0
    st.caption(
        f"Odds fetched {stamp} Sydney"
        + (f" · {rem} Odds API credits left" if rem else "")
        + (f" · auto-refresh {auto_odds_label.lower()}" if AUTO_SECS else " · auto-refresh off")
    )
    if rem and str(rem).isdigit() and int(rem) < 50:
        st.warning("Odds API credits are running low. Turn auto-refresh off to save them.")
    if n_started:
        st.caption(f"{n_started} game(s) already started are hidden from value bets (in-play prices aren't comparable).")

    if alerts:
        with st.expander(f"🔔 Recent alerts ({len(alerts)})", expanded=bool(alerts_on and (moves or (prev is not None and (now_keys - prev))))):
            for a_ in alerts[:10]:
                st.markdown(a_)
            st.caption("Alerts only appear while this app is open. It can't buzz your phone when closed.")
    mv = movement.movers(hist, d[~d["started"]]) if "started" in d else movement.movers(hist, d)
    if not mv.empty and (mv["change"].abs() > 0.005).any():
        with st.expander("📈 Line movement since first seen"):
            for r_ in mv.head(8).itertuples():
                arrow = "▲" if r_.change > 0 else "▼"
                st.markdown(f"**{r_.team}** · {r_.first:.2f} → {r_.now:.2f} {arrow} {abs(r_.change) * 100:.1f}%  \n<span style='opacity:.6'>{r_.game}</span>", unsafe_allow_html=True)

    st.caption(
        f"{len(v)} value bet(s): edge {min_edge * 100:.1f}–{max_edge * 100:.0f}%, best price beats "
        f"market consensus, 3+ bookmakers · quarter Kelly, 2% cap"
    )
    if v.empty:
        empty_state("🔍", "No value bets right now", "Nothing passes the filters. That's normal: most games have no value.")
    for _, r in v.iterrows():
        card(r)
        cap = move_caption(hist, r)
        if cap:
            st.caption("📈 " + cap)
        key = f"{r['game']}|{r['team']}"
        if st.button(f"➕ Log bet: {r['team']} @ {r['odds']:.2f}", key=key):
            st.session_state.setdefault("log", []).append(
                dict(placed=pd.Timestamp.now(tz="Australia/Sydney").strftime("%Y-%m-%d %H:%M"), game=r["game"],
                     bet=r["team"], book=r["book"], odds=r["odds"], stake=round(r["stake"], 2),
                     model_p=round(r["model_p"], 3), result="pending", note="", kind="ml",
                     spec=settle.dumps(settle.ml_spec(r["team"], r["home_n"], r["away_n"], r["commence"])))
            )
            st.session_state["_toast"] = "Logged"
            st.rerun()  # full rerun so the Log tab shows it
        if st.button(f"🧩 Add to multi: {r['team']}", key="slip|" + key):
            add_to_slip(f"{r['team']} to win", r["odds"], r["model_p"], key=r["game"],
                        spec=settle.ml_spec(r["team"], r["home_n"], r["away_n"], r["commence"]), rerun=True)


bets_panel = frag(AUTO_SECS)(bets_panel)
with tab_bets:
    bets_panel()


# ---------------- Live (auto-refreshing) ----------------
def live_panel():
    import live as lv

    try:
        lf = lv.fetch_live()
    except Exception as ex:
        st.warning(f"Couldn't load live scores: {ex}")
        return
    if lf.empty:
        empty_state("📡", "No games on the scoreboard", "Live scores show up when games are on.")
        return
    pre = {}
    if not df.empty and "is_home" in df:  # pre-game model probability of the home team
        for r in df[df["is_home"]].itertuples():
            pre[(r.home_n, r.away_n)] = r.model_p
    lf = lv.attach_probs(lf, pre)
    n_live = int((lf["state"] == "in").sum())
    st.caption(
        f"Updated {syd(pd.Timestamp.now(tz='UTC'))} Sydney · {n_live} live · "
        + ("refreshing every 30s" if auto_live else "auto-refresh off")
    )
    st.caption("In-game chance is a rough score-and-clock estimate for watching, not a betting signal.")
    for r in lf.itertuples():
        with st.container(border=True):
            if r.state == "in":
                tag = f"🔴 LIVE · {r.detail}"
            elif r.state == "post":
                tag = f"Final · {r.detail}" if r.detail and r.detail != "Final" else "Final"
            else:
                tag = f"Starts {syd(r.start, '%a %-I:%M%p')} Sydney"
            lead_h = r.home_pts > r.away_pts
            st.markdown(
                f"<div class='card-sub'>{tag}</div>"
                f"<div class='card-title'>{r.away} <span style='float:right'>{r.away_pts if r.state != 'pre' else ''}</span></div>"
                f"<div class='card-title'>{r.home} <span style='float:right'>{r.home_pts if r.state != 'pre' else ''}</span></div>",
                unsafe_allow_html=True,
            )
            if pd.notna(r.p_home):
                st.progress(float(r.p_home))
                if r.state == "in":
                    st.caption(f"Rough chance: {r.home} {r.p_home * 100:.0f}% · {r.away} {(1 - r.p_home) * 100:.0f}%")
                elif r.state == "pre":
                    st.caption(f"Pre-game model: {r.home} {r.p_home * 100:.0f}%")


live_panel = frag(30 if auto_live else None)(live_panel)
with tab_live:
    live_panel()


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
                        empty_state("🎲", "No prop value found", "Nothing passes the filters. That's normal for props.")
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
        empty_state("🏀", "No games loaded", "Load odds to see games.")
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
                empty_state("🩹", "No weighted injuries", "Nothing affecting these teams right now.")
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

    def _clean_p(p):
        return None if p is None or p != p else float(p)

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
                slip_txt = "\n".join(
                    [f"MULTI SLIP ({len(slip)} legs)"]
                    + [f"{i}. {l['leg']} @ {float(l['odds']):.2f}" for i, l in enumerate(slip, 1)]
                    + [f"Combined odds: {m_odds:.2f}", f"Stake: ${m_stake:.2f} -> returns ${m_stake * m_odds:.2f}"]
                )
                st.caption("Copy this, then tick the legs off on Sportsbet:")
                st.code(slip_txt, language=None)
                sc1, sc2 = st.columns([3, 2])
                slip_name = sc1.text_input(
                    "Slip name", value=pd.Timestamp.now(tz="Australia/Sydney").strftime("Slip %d %b %H:%M"),
                    key="slip_name", label_visibility="collapsed",
                )
                if sc2.button("💾 Save slip", key="save_slip", use_container_width=True):
                    st.session_state.setdefault("saved_slips", []).append(dict(
                        name=slip_name.strip() or "Slip",
                        stake=float(m_stake),
                        legs=[dict(leg=l["leg"], odds=float(l["odds"]), p=_clean_p(l.get("p")),
                                   key=l.get("key", ""), spec=l.get("spec")) for l in slip],
                    ))
                    st.toast("Slip saved")
                    st.rerun()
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

    # --- saved slips ---
    import json

    saved = st.session_state.setdefault("saved_slips", [])
    with st.expander(f"📁 Saved slips ({len(saved)})"):
        if not saved:
            st.caption("Save a slip from the multi builder above to keep it for later.")
        for i, sv in enumerate(saved):
            sv_odds, _, _ = combine(sv["legs"])
            st.markdown(f"**{sv['name']}** · {len(sv['legs'])} legs · {sv_odds:.2f}")
            st.caption(" + ".join(l["leg"] for l in sv["legs"]))
            b1, b2 = st.columns(2)
            if b1.button("Load", key=f"ld{i}", use_container_width=True):
                st.session_state["slip"] = [dict(l) for l in sv["legs"]]
                st.rerun()
            if b2.button("Delete", key=f"dl{i}", use_container_width=True):
                saved.pop(i)
                st.rerun()
        if saved:
            st.caption("Prices are from when you saved. Check them on Sportsbet before betting.")
            st.download_button(
                "⬇️ Download saved slips (do this to keep them)",
                json.dumps(saved, default=str), "saved_slips.json", "application/json",
                use_container_width=True,
            )
        up_s = st.file_uploader("Restore saved slips (JSON)", type="json", key="slips_up")
        if up_s is not None and st.session_state.get("_slips_restored") != up_s.name + str(up_s.size):
            try:
                data = json.load(up_s)
                if not (isinstance(data, list) and all(isinstance(d, dict) and "legs" in d for d in data)):
                    raise ValueError("not a saved-slips file")
                st.session_state["saved_slips"] = data
                st.session_state["_slips_restored"] = up_s.name + str(up_s.size)
                st.rerun()
            except Exception as ex:
                st.error(f"Couldn't read that file: {ex}")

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
        empty_state("📒", "No bets logged yet", "Add one above, or restore your saved CSV.")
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
        if streamlit_js_eval is not None:
            st.caption("Saved automatically in this browser. It's lost if you clear browser data or switch "
                       "phones, so download the CSV now and then as a backup.")
        else:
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

# ---------------- Auto-save to this browser ----------------
if streamlit_js_eval is not None and st.session_state.get("_ls_loaded"):
    _state = json.dumps(
        dict(
            log=st.session_state.get("log", []),
            slips=st.session_state.get("saved_slips", []),
            limits=dict(
                daily=st.session_state.get("lim_daily", 0),
                weekly=st.session_state.get("lim_weekly", 0),
                open=st.session_state.get("lim_open", 0),
            ),
        ),
        default=str,
    )
    if _state != st.session_state.get("_ls_last"):
        streamlit_js_eval(
            js_expressions=f"localStorage.setItem('{LS_KEY}', {json.dumps(_state)})",
            key="ls_set_" + hashlib.md5(_state.encode()).hexdigest()[:12],
        )
        st.session_state["_ls_last"] = _state
