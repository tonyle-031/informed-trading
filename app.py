"""Streamlit game shell.  Run:  streamlit run app.py"""

import glob
import os

import pandas as pd
import streamlit as st

import bot as botlib
import narrator
import table
from engine import Game

GAME_DIR = os.path.join("data", "game")
DAY_LABELS = {
    "20250406": "Apr 6, 2025: calm, windy",
    "20250407": "Apr 7, 2025: wind collapses overnight",
    "20260823": "Aug 23, 2026: wind misses forecast",
}

st.set_page_config(page_title="Informed Trader", page_icon="♠", layout="wide")
st.markdown(table.CSS, unsafe_allow_html=True)


@st.cache_data
def load_day(tag):
    return pd.read_csv(os.path.join(GAME_DIR, f"{tag}.csv"))


days = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(GAME_DIR, "*.csv")))
if not days:
    st.error("No game data yet. Run `python build_game_data.py` first.")
    st.stop()

# ---- sidebar: setup ------------------------------------------------------------
with st.sidebar:
    st.header("Setup")
    day = st.selectbox("Day", days, format_func=lambda d: DAY_LABELS.get(d, d))
    maker_name = st.radio("Market maker", list(botlib.MAKERS))
    mu = st.slider("Share of informed traders the bot assumes", 0.05, 0.5, 0.15, 0.05)
    n_random = st.slider("Random traders per hour", 2, 10, 5)
    noise = st.slider("Your signal noise", 0.0, 1.0, 0.25, 0.05,
                      help="0 = you see the real price exactly. Higher = fuzzier.")
    seed = st.number_input("Seed", 0, 10_000, 7)
    narrate_on = st.toggle("Voice narrator (ElevenLabs)", value=False,
                           disabled=not narrator.available(),
                           help="Reads the recap after each hour. Needs ELEVENLABS_API_KEY in .env.")
    if st.button("New game", type="primary") or "game" not in st.session_state:
        st.session_state.game = Game(load_day(day), maker_name, mu, n_random,
                                     signal_noise=noise, seed=int(seed))
        st.session_state.phase = "start"
        st.session_state.last = None

g: Game = st.session_state.game

st.title("♠ Informed Trader")
st.caption("Texas Hold'em, on Texas power. The community cards are public and the bot sees them too. "
           "Your hole card is a private read on this hour's ERCOT real-time price. Bet against the market-making "
           "bot without giving away your tells. Every trade settles at the showdown price (HB_NORTH).")
for note in g.notes:
    st.info(note)

# ---- end of game ------------------------------------------------------------------
if g.done and st.session_state.phase != "reveal":
    t = g.totals()
    st.subheader("Final scorecard")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Your PnL", f"${t['player']:,.0f}")
    c2.metric("Bot total PnL", f"${t['bot']:,.0f}")
    c3.metric("Bot earned from random traders", f"${t['bot_vs_random']:,.0f}")
    c4.metric("Bot lost to you (informed)", f"${-t['bot_vs_player']:,.0f}")
    st.write(f"You were **{g.player_id}**. Bot's final suspicion of you: "
             f"**{g.tracker.prob(g.player_id):.0%}**.")
    st.dataframe(g.history(), hide_index=True, width="stretch")
    st.stop()

# ---- start hour if needed ------------------------------------------------------------
if st.session_state.phase == "start":
    g.start_hour()
    st.session_state.phase = "trade"

if st.session_state.phase == "reveal" and st.session_state.last is not None:
    r = g.hours[g.hours.hour == st.session_state.last.hour].iloc[0]
    shown_idx = g.idx - 1
else:
    r = g.row
    shown_idx = g.idx
prev = g.hours[g.hours.hour == int(r.hour) - 1]
prev_rt = float(prev.rt_price.iloc[0]) if len(prev) else None
revealed = float(r.rt_price) if st.session_state.phase == "reveal" else None
label = f"Hour {int(r.hour):02d}:00  ·  hand {shown_idx + 1} of {len(g.hours)}  ·  you are {g.player_id}"
st.markdown(table.table_html(r, prev_rt, g.signal, revealed, g.totals(), label), unsafe_allow_html=True)

hist = g.history()
if not hist.empty:
    with st.expander("Price history so far"):
        st.line_chart(hist.set_index("hour")[["day-ahead", "public fair", "real-time"]])

# ---- trading ---------------------------------------------------------------------
if st.session_state.phase == "trade":
    before = [x for x in g.cur.trades]
    if before:
        st.caption(f"{len(before)} trade(s) hit the bot before your turn this hour.")
    q = g.player_quote()
    if q is None:
        st.error("The bot won't quote you this hour. It's suspicious.")
        if st.button("Continue"):
            g.player_act(None)
            st.session_state.last = g.finish_hour()
            st.session_state.phase = "reveal"
            st.rerun()
    else:
        bid, ask = q
        st.markdown(f"### The bot deals you a quote: bid **${bid:,.2f}**  /  ask **${ask:,.2f}**")
        size = st.select_slider("Bet size (units)", [1, 2, 3], value=1)
        b1, b2, b3 = st.columns(3)
        action = None
        if b1.button(f"BUY (bet up) at ${ask:,.2f}", width="stretch"):
            action = "buy"
        if b2.button(f"SELL (bet down) at ${bid:,.2f}", width="stretch"):
            action = "sell"
        if b3.button("Fold (pass)", width="stretch"):
            action = "pass"
        if action:
            g.player_act(None if action == "pass" else action, size)
            st.session_state.last = g.finish_hour()
            st.session_state.phase = "reveal"
            st.rerun()

# ---- reveal --------------------------------------------------------------------------
if st.session_state.phase == "reveal":
    res = st.session_state.last
    recap = g.explain(res)
    st.success(recap)
    if narrate_on:
        audio = narrator.narrate(recap)
        if audio:
            st.audio(audio, format="audio/mp3", autoplay=True)
        else:
            st.caption("Narrator couldn't reach ElevenLabs, so no audio this hour.")
    tape = pd.DataFrame([{
        "trader": ("YOU " if x.trader == g.player_id else "") + x.trader,
        "side": x.side, "price": None if x.refused else round(x.price, 2),
        "note": "refused" if x.refused else "",
    } for x in res.trades])
    if not tape.empty:
        with st.expander("Trade tape for this hour"):
            st.dataframe(tape, hide_index=True, width="stretch")
    if st.button("Deal next hand ▶", type="primary"):
        st.session_state.phase = "start"
        st.rerun()

# ---- tells: the bot's read on every seat ------------------------------------------------
st.divider()
st.markdown("**The bot's read on each seat: P(informed).** Green looks random, red looks like a shark.")
st.markdown(table.seats_html(g.trader_ids, g.player_id, g.tracker.prob), unsafe_allow_html=True)
