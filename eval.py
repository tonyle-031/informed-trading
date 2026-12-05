"""Headless test harness for the house bot.  Run:  python eval.py

Plays thousands of hands with no UI: a scripted "player" sits at the table with the
usual random traders, against each house bot in bot.MAKERS, on every day in data/game/.
It prints how the house did against each kind of player, so you can tell whether a
change to bot.py made the house smarter or dumber.

Scripted players (all get the same noisy hole card a human would):
  obvious  trades its signal every street, max size, whenever it beats the quote
  sneaky   trades only when the edge is over one SD, size 1, sits out a third of the
           time, and makes a small random "cover" trade now and then
  noise    a random trader in the player's seat (the control: house should beat it)
  check    never trades (shows what the house makes off the random traders alone)

What "smart" looks like:
  - house PnL vs player close to 0 against obvious/sneaky (not bleeding to sharks)
  - house PnL vs random traders still positive (still earning the spread)
  - informed players get caught fast (low "hands to catch"), random ones don't
    (low "false alarm" rate)

Options:
  python eval.py --games 50          more seeds per day (default 20)
  python eval.py --mu 0.2 --noise 0.25
  python eval.py --csv results.csv   also save every hand to a CSV
"""

import argparse
import glob
import os
import warnings

import numpy as np
import pandas as pd

import bot as botlib
from engine import Game

warnings.filterwarnings("ignore")
GAME_DIR = os.path.join("data", "game")
CATCH = 0.5  # suspicion above this counts as "caught"


# ---- scripted players ---------------------------------------------------------
def sigma_from(signal, noise):
    """The player's own guess at its signal's SD (same formula the engine uses,
    with the signal standing in for the unknown real price)."""
    return noise * abs(signal) + 10.0


def obvious(g, quote, rng, noise):
    bid, ask = quote
    s = g.signal
    if s > ask:
        return "buy", 3
    if s < bid:
        return "sell", 3
    return None, 0


def sneaky(g, quote, rng, noise):
    bid, ask = quote
    s, sd = g.signal, sigma_from(g.signal, noise)
    if rng.random() < 0.33:
        return None, 0
    if (s - ask) / sd > 1:
        return "buy", 1
    if (bid - s) / sd > 1:
        return "sell", 1
    if rng.random() < 0.15:  # cover trade so it doesn't look like it only trades winners
        return ("buy" if rng.random() < 0.5 else "sell"), 1
    return None, 0


def noise_player(g, quote, rng, noise):
    if rng.random() < g.trade_prob:
        return ("buy" if rng.random() < 0.5 else "sell"), 1
    return None, 0


def check(g, quote, rng, noise):
    return None, 0


PLAYERS = {"obvious": obvious, "sneaky": sneaky, "noise": noise_player, "check": check}


# ---- one game (one day) --------------------------------------------------------
def play_day(hours, maker, strategy, mu, noise, seed):
    g = Game(hours, maker, informed_share=mu, signal_noise=noise, seed=seed)
    rng = np.random.default_rng(seed + 10_000)
    rows, caught_at, refusals = [], None, 0
    while not g.done:
        g.start_hour()
        while True:
            q = g.player_quote()
            if q is None:
                refusals += 1
                side, size = None, 0
            else:
                side, size = strategy(g, q, rng, noise)
            g.player_act(side, size)
            g.finish_street()
            if g.last_street:
                break
            g.next_street()
        res = g.finish_hour()
        p_player = g.tracker.prob(g.player_id)
        p_random = float(np.mean([g.tracker.prob(t) for t in g.random_ids]))
        if caught_at is None and p_player > CATCH:
            caught_at = len(g.results)
        rows.append({"hour": res.hour, "player_pnl": res.player_pnl,
                     "house_vs_player": res.bot_pnl_vs_player,
                     "house_vs_random": res.bot_pnl_vs_random,
                     "susp_player": p_player, "susp_random": p_random,
                     "false_alarms": sum(g.tracker.prob(t) > CATCH for t in g.random_ids)})
    return rows, caught_at, refusals, g.notes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", type=int, default=20, help="seeds per day")
    ap.add_argument("--mu", type=float, default=0.15, help="informed share the house assumes")
    ap.add_argument("--noise", type=float, default=0.25, help="player's signal noise")
    ap.add_argument("--makers", nargs="*", default=list(botlib.MAKERS))
    ap.add_argument("--players", nargs="*", default=list(PLAYERS))
    ap.add_argument("--csv", default=None)
    args = ap.parse_args()

    days = sorted(glob.glob(os.path.join(GAME_DIR, "*.csv")))
    if not days:
        raise SystemExit("No game data. Run `python build_game_data.py` first.")
    data = {os.path.basename(p)[:-4]: pd.read_csv(p) for p in days}

    all_rows, summary, notes = [], [], set()
    for maker in args.makers:
        for pname in args.players:
            hands, catches, refused, n_games = [], [], 0, 0
            for tag, hours in data.items():
                for seed in range(args.games):
                    rows, caught_at, refusals, nts = play_day(hours, maker, PLAYERS[pname],
                                                              args.mu, args.noise, seed)
                    notes.update(nts)
                    for r in rows:
                        r.update(maker=maker, player=pname, day=tag, seed=seed)
                    hands += rows
                    catches.append(caught_at)
                    refused += refusals
                    n_games += 1
            h = pd.DataFrame(hands)
            all_rows += hands
            caught = [c for c in catches if c is not None]
            summary.append({
                "house": maker,
                "player": pname,
                "hands": len(h),
                "house vs player $/hand": h.house_vs_player.mean(),
                "  ± SD": h.house_vs_player.std(),
                "house vs random $/hand": h.house_vs_random.mean(),
                "caught (% of days)": 100 * len(caught) / n_games,
                "hands to catch": np.mean(caught) if caught else float("nan"),
                "end suspicion: player": h.groupby(["day", "seed"]).susp_player.last().mean(),
                "end suspicion: randoms": h.groupby(["day", "seed"]).susp_random.last().mean(),
                "false alarms / day": h.groupby(["day", "seed"]).false_alarms.last().mean(),
                "refusals / day": refused / n_games,
            })

    for n in sorted(notes):
        print(f"NOTE: {n}")
    out = pd.DataFrame(summary)
    with pd.option_context("display.width", 200, "display.max_columns", 20,
                           "display.float_format", "{:,.2f}".format):
        print(out.to_string(index=False))
    print(f"\n{len(data)} day(s) x {args.games} seeds x 24 hands per row. "
          f"Positive 'house vs' numbers = the house made money. Caught = suspicion > {CATCH:.0%}.")
    if args.csv:
        pd.DataFrame(all_rows).to_csv(args.csv, index=False)
        print(f"Every hand saved to {args.csv}")


if __name__ == "__main__":
    main()
