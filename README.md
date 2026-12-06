# Informed Trader

![Turn betting on Apr 7, 2025](docs/screenshot.png)

Texas Hold'em, on Texas power. A playable market on real ERCOT power prices. You get a private read on the real-time price and trade against **the house**, a market-making bot (like the house in blackjack) that tries to work out whether you're informed.

## Run it

The game data for three days is already in `data/game/`, so you can play without an ERCOT account.

```
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

To pull more days: copy `.env.example` to `.env`, fill in your free ERCOT Public API login (apiexplorer.ercot.com), then run `python fetch_data.py` and `python build_game_data.py`.

## Commentator and voice

A table commentator (`commentator.py`) explains the game as you play. Pick a mode in the sidebar:
- **Teach**: explains each new card, how the house moved its price after the other players' trades, a hint on your turn, and a lesson at the showdown.
- **Hints**: only your turn and the showdown.
- **Off**: silent.

Lines are templates filled with the hand's real numbers. To hear them, put `ELEVENLABS_API_KEY` in `.env` and flip **Voice (ElevenLabs)** on. Pick a voice from the [educational voice library](https://elevenlabs.io/app/voice-library?use_cases=informative_educational) and set `ELEVENLABS_VOICE_ID`. The default model is `eleven_flash_v2_5` (fast). Clips are cached in `data/audio/`, so play the demo run once beforehand and the live demo replays instantly with no network. Test your key with `python narrator.py`.

## Files

| File | Who | What |
|---|---|---|
| `fetch_data.py` | done | pulls ERCOT data into `data/raw/` |
| `build_game_data.py` | done | makes one 24-hour game file per day in `data/game/` |
| `engine.py` | done | random traders, your private signal, trading, settlement, PnL split |
| `app.py` | done | the Streamlit game |
| `table.py` | done | poker-table look (cards, chips, seats) |
| `narrator.py` | done | optional ElevenLabs voice for the recaps |
| `bot.py` | **Tristan** (Part 1), **Tony** (Parts 2-3) | the house's brain: `BayesianMaker`, `SuspicionTracker`, `widen_for_suspicion` |
| `fit_spike_model.py` | Tony | learns P(spike) from public info on past days (training days only) |
| `days.py` | shared | which days the game plays; the no-peeking rule |
| `commentator.py` | Claude | the table commentator's lines (Teach / Hints / Off) |
| `eval.py` | Claude | headless test harness: scripted players vs each house bot, thousands of hands |
| `BOT_SPEC.md` | read first | what each house piece does, with worked examples |

## Test the house bot (no UI)

```
python eval.py              # 3 days x 20 seeds x 24 hands, every house bot vs every scripted player
python eval.py --games 50 --csv results.csv
```

Scripted players: `obvious` (trades its signal every time, max size), `sneaky` (only big edges, small size, cover trades), `noise` (a random trader in the player's seat) and `check` (never trades). A smarter house loses less to `obvious`/`sneaky`, still earns from the random traders, catches informed players in fewer hands, and doesn't flag random ones. Runs in about 5 seconds.

## No peeking

The game plays the days listed in `days.py`. Any model that shapes the house's beliefs trains only on *other* days, never a game day or a day right next to one. `build_game_data.py` puts game days in `data/game/` and the rest in `data/train/`, skipping days within a day of a game day. `fit_spike_model.py` stops if a game day sneaks into training, and a saved model that has seen a game day refuses to load.

## How a hand works

One hand is one hour of a real day, played in three betting rounds like Texas Hold'em:

| Street | Card(s) dealt (public, the house sees them) | How the house's public price moves |
|---|---|---|
| Flop | day-ahead price, wind forecast at the 10 AM deadline, load forecast | starts at the day-ahead price |
| Turn | latest wind forecast | +$4 per GW of wind shortfall vs the deadline forecast |
| River | last hour's real-time price | + half of last hour's real-time vs day-ahead gap |
| Showdown | this hour's real-time price | every trade from all three streets settles here |

Your hand unfolds too: one private card per street (actual wind, actual demand, final call), each carrying a noisy price read that gets sharper every street. On each street the random traders act one at a time around the table, you get a turn (buy, sell, or check), and the house re-quotes after every trade. The house learns from order flow, and from who won after the hand.

Suits: $ price, 🌬 wind, ⚡ load, 👁 your private read.

## Simplifications (say these out loud in the pitch)

- Nobody continuously trades "this hour's real-time price" in ERCOT. Treat the product as a stylized balance-of-day contract.
- The house reasons over two scenarios (normal or spike), as in the Glosten-Milgrom model.
- If the house has `on_news` (BOT_SPEC Part 4), it keeps its order-flow learning across streets. Otherwise each street's new public info starts a fresh house bot.
- Your private signal is the real price plus noise. It stands in for having a better weather model than the market.
