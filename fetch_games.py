"""Optional CLI: download/update games.csv and retrain.  python fetch_games.py"""
from pipeline import build_model

if __name__ == "__main__":
    info = build_model(lambda d, t: print(f"\r{d}/{t} days", end="", flush=True))
    print("\n", info)
