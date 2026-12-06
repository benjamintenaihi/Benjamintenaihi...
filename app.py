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
def _rows(api_key, bankroll):
    from engine import build_rows
    model, state = _load()
    return build_rows(api_key, bankroll, model, state)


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
        st.caption(f"Model {pct(r['model_p'])} vs market {pct(r['implied_p'])}")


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

tab_bets, tab_games, tab_log, tab_model = st.tabs(["Bets", "Games", "Log", "Model"])

api_key = get_secret("ODDS_API_KEY")

with st.expander("⚙️ Settings"):
    bankroll = st.number_input("Bankroll ($)", min_value=10.0, value=float(get_secret("BANKROLL", 1000)), step=50.0)
    min_edge = st.slider("Minimum edge", 0.0, 0.15, 0.04, 0.005, format="%.3f")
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

df = pd.DataFrame()
err = None
if api_key:
    try:
        with st.spinner("Loading odds…"):
            df = _rows(api_key, bankroll)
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
        v = df[df["edge"] >= min_edge].sort_values("edge", ascending=False)
        st.caption(f"{len(v)} value bet(s) at ≥ {min_edge * 100:.1f}% edge · quarter Kelly, 2% cap")
        if v.empty:
            st.info("Nothing clears your edge threshold. That's normal: most games have no value.")
        for _, r in v.iterrows():
            card(r)
            key = f"{r['game']}|{r['team']}"
            if st.button(f"➕ Log bet: {r['team']} @ {r['odds']:.2f}", key=key):
                st.session_state.setdefault("log", []).append(
                    dict(placed=pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), game=r["game"],
                         bet=r["team"], book=r["book"], odds=r["odds"], stake=round(r["stake"], 2),
                         model_p=round(r["model_p"], 3), result="pending")
                )
                st.toast("Logged")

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

# ---------------- Log ----------------
with tab_log:
    log = st.session_state.get("log", [])
    if not log:
        st.info("Bets you log appear here. Download the CSV to keep them (the log resets when the app restarts).")
    else:
        ldf = pd.DataFrame(log)
        st.dataframe(ldf, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download log CSV", ldf.to_csv(index=False), "bet_log.csv", "text/csv")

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
