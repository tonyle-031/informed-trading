# Informed Trader

![Turn betting on Apr 7, 2025](docs/screenshot.png)

Texas Hold'em, on Texas power. A playable market on real ERCOT power prices. You get a private read on the real-time price and trade against a market-making bot that tries to work out whether you're informed.

## Run it

The game data for three days is already in `data/game/`, so you can play without an ERCOT account.

```
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

To pull more days: copy `.env.example` to `.env`, fill in your free ERCOT Public API login (apiexplorer.ercot.com), then run `python fetch_data.py` and `python build_game_data.py`.

## Voice narrator (optional)

Put `ELEVENLABS_API_KEY` in `.env`, then flip **Voice narrator** on in the sidebar. It reads the recap after each hour. Clips are cached in `data/audio/`, so play your demo run once beforehand and the live demo needs no network. Test your key with `python narrator.py`.

## Files

| File | Who | What |
|---|---|---|
| `fetch_data.py` | done | pulls ERCOT data into `data/raw/` |
| `build_game_data.py` | done | makes one 24-hour game file per day in `data/game/` |
| `engine.py` | done | random traders, your private signal, trading, settlement, PnL split |
| `app.py` | done | the Streamlit game |
| `table.py` | done | poker-table look (cards, chips, seats) |
| `narrator.py` | done | optional ElevenLabs voice for the recaps |
| `bot.py` | **Tristan** | the market maker's brain: `BayesianMaker`, `SuspicionTracker`, `widen_for_suspicion` |
| `BOT_SPEC.md` | read first | what each bot piece does, with worked examples |

## How a hand works

One hand is one hour of a real day, played in three betting rounds like Texas Hold'em:

| Street | Card(s) dealt (public, the bot sees them) | How the bot's public price moves |
|---|---|---|
| Flop | day-ahead price, wind forecast at the 10 AM deadline, load forecast | starts at the day-ahead price |
| Turn | latest wind forecast | +$4 per GW of wind shortfall vs the deadline forecast |
| River | last hour's real-time price | + half of last hour's real-time vs day-ahead gap |
| Showdown | this hour's real-time price | every trade from all three streets settles here |

Your hole card (a noisy private read on the showdown price) is dealt before the flop. On each street the random traders act one at a time around the table, you get a turn (buy, sell, or check), and the bot re-quotes after every trade. The bot learns from order flow within a street, and from who won after the hand.

Suits: $ price, 🌬 wind, ⚡ load, 👁 your private read.

## Simplifications (say these out loud in the pitch)

- Nobody continuously trades "this hour's real-time price" in ERCOT. Treat the product as a stylized balance-of-day contract.
- The bot reasons over two scenarios (normal or spike), as in the Glosten-Milgrom model.
- Each street's new public info resets the bot's prior (a fresh maker per street). Order-flow learning doesn't carry across streets.
- Your private signal is the real price plus noise. It stands in for having a better weather model than the market.
