---
title: NBA Value
emoji: 🏀
colorFrom: green
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# NBA Value (phone-friendly web app)

Elo + rest model -> win probabilities -> compared with bookmaker odds -> value
bets as phone-friendly cards. The app builds its own model from ESPN results,
so no computer or terminal is needed.

## Phone-only setup (Hugging Face Spaces, free)
1. In your phone browser, sign up at huggingface.co.
2. New Space -> choose "Docker" as the SDK (blank template) -> set it to Private.
3. Files tab -> Add file -> Upload files. Upload everything from the unzipped
   folder, including the hidden .streamlit folder if your phone shows it
   (optional, only sets the dark theme). Dockerfile and README.md must be at the top level.
4. Space Settings -> Variables and secrets -> add a SECRET:
       ODDS_API_KEY = your key from the-odds-api.com (free tier)
   and optionally a variable BANKROLL = 1000
5. Wait for it to build, open the Space, tap "Build model" the first time,
   then Share -> Add to Home Screen.

Free Spaces sleep when idle and wipe local files on restart, so after a
restart tap "Build model" again (1-3 min). Download your bet log CSV regularly.

## Running on a computer instead
    pip install -r requirements.txt
    export ODDS_API_KEY=your_key
    streamlit run app.py

## Notes
- Odds are cached 10 minutes; each refresh costs 1 Odds API request (~500/month free).
- Results come from ESPN's unofficial public scoreboard, which can change without notice.
- Beating the backtest baseline does not mean beating the bookmaker. Compare to
  closing odds and paper trade before staking real money.
