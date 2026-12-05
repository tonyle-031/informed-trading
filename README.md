# Informed Trader

![Your turn on the Apr 7, 2025 spike hand](docs/screenshot.png)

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

## How a round works

One hand is one hour of a real day. The bot (the dealer) quotes a bid and an ask on that hour's real-time price at HB_NORTH. The other seats are random traders: they act one at a time around the table, then it's your turn, then the rest act. Every trade settles at the showdown (the hour's real-time price). The bot learns from order flow during the hand, and from who won after it.

## Simplifications (say these out loud in the pitch)

- Nobody continuously trades "this hour's real-time price" in ERCOT. Treat the product as a stylized balance-of-day contract.
- The bot reasons over two scenarios (normal or spike), as in the Glosten-Milgrom model.
- Your private signal is the real price plus noise. It stands in for having a better weather model than the market.
