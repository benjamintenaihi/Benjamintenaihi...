# NBA Value (phone-friendly web app)

Elo + rest model -> win probabilities -> compared with bookmaker odds -> value
bets as phone-friendly cards. The app builds its own model from ESPN results,
so no computer or terminal is needed.

## Phone-only setup (free: GitHub + Streamlit Community Cloud)
1. Unzip the file on your phone (Files app). 
2. In your phone browser, sign up at github.com (free). Tip: if buttons look
   missing, switch the browser to "Desktop site".
3. Create a new repository, set it to Private.
4. Add file -> Upload files. Select all the unzipped files (app.py, engine.py,
   value.py, model.py, data.py, pipeline.py, playerstats.py, injuries.py, betlog.py, props.py, settle.py, fetch_games.py, requirements.txt,
   README.md) and commit. The .streamlit folder is optional (dark theme only).
5. Go to share.streamlit.io, sign in with GitHub, tap Create app, pick your
   repo, branch main, main file app.py.
6. Before deploying, open Advanced settings -> Secrets and paste:
       ODDS_API_KEY = "your key from the-odds-api.com"
       BANKROLL = "1000"
7. Deploy. Open the app, tap "Build model" the first time (1-3 minutes), then
   Share -> Add to Home Screen.

Free apps sleep when idle and may wipe local files on restart, so after a
restart tap "Build model" again. Download your bet log CSV regularly.
If a private repo is not accepted on your plan, make the repo public: it
holds no secrets, because your API key lives in Secrets, not in the files.

## Running on a computer instead
    pip install -r requirements.txt
    export ODDS_API_KEY=your_key
    streamlit run app.py

## Notes
- Injuries: ESPN's injury feed is weighted by each player's recent box-score production and converted to an Elo penalty per team. Only players seen in the last 21 days count. It is a heuristic and is NOT backtested; the toggle is in Settings.
- Props tab: per-event player-prop odds from The Odds API (costs markets x regions credits per game; pick games first). Model = recent form vs line; flagged only when the best price beats the market consensus. Props are mostly US-bookmaker; Australian books may have none.
- Multi slip (Log tab): add legs from cards or by hand, combined odds are multiplied, saved as one bet.
- Settle finished bets (Log tab): looks up final scores / box scores on ESPN and proposes won/lost/void for bets logged from the Bets and Props cards (and multis built from them). You approve before it applies. Hand-typed bets are settled by hand.
- Players tab and injuries both download box scores (cached 6 hours).
- Odds are cached 10 minutes; each refresh costs 1 Odds API request (~500/month free).
- Results come from ESPN's unofficial public scoreboard, which can change without notice.
- Beating the backtest baseline does not mean beating the bookmaker. Compare to
  closing odds and paper trade before staking real money.

## Live data
- **Live tab**: today's NBA scores, clock and a rough in-game win chance, refreshing every 30 seconds.
- **Bets tab**: odds refresh automatically (Settings > Auto-refresh odds). Each refresh costs 1 Odds API credit.
- Alerts for new value bets and line moves show while the app is open (phone push alerts are not built).
- Games that have started are excluded from value bets, because in-play prices can't be compared with the pre-game model.
