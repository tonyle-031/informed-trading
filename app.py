"""Streamlit game shell.  Run:  streamlit run app.py"""

import glob
import os

import pandas as pd
import streamlit as st

import bot as botlib
import narrator
from engine import Game

GAME_DIR = os.path.join("data", "game")
DAY_LABELS = {
    "20250406": "Apr 6, 2025: calm, windy",
    "20250407": "Apr 7, 2025: wind collapses overnight",
    "20260823": "Aug 23, 2026: wind misses forecast",
}

st.set_page_config(page_title="Informed Trader", page_icon="⚡", layout="wide")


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

st.title("⚡ Informed Trader")
st.caption("You have a private read on ERCOT's real-time power price. Trade against a market-making "
           "bot without getting caught. Every trade settles at the hour's real-time price (HB_NORTH).")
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
left, right = st.columns([3, 2])

with left:
    st.subheader(f"Hour {int(r.hour):02d}:00 ({shown_idx + 1} of {len(g.hours)})")
    t = g.totals()
    m1, m2, m3 = st.columns(3)
    m1.metric("Your PnL", f"${t['player']:,.0f}")
    m2.metric("Bot PnL", f"${t['bot']:,.0f}")
    m3.metric("You are", g.player_id)

    hist = g.history()
    if not hist.empty:
        st.line_chart(hist.set_index("hour")[["day-ahead", "public fair", "real-time"]])

with right:
    st.markdown("**Public info (the bot sees this too)**")
    p1, p2 = st.columns(2)
    p1.metric("Day-ahead price", f"${r.da_price:,.2f}")
    p2.metric("Public fair value", f"${r.public_fair:,.2f}")
    w1, w2 = st.columns(2)
    w1.metric("Wind fcst at 10 AM yesterday", f"{r.wind_fcst_dam / 1000:,.1f} GW")
    w2.metric("Latest wind fcst", f"{r.wind_fcst_latest / 1000:,.1f} GW",
              delta=f"{(r.wind_fcst_latest - r.wind_fcst_dam) / 1000:+.1f} GW")
    st.markdown("**Your private signal**")
    st.metric("Your weather desk expects", f"${g.signal:,.0f}")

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
        st.markdown(f"### Bot quotes you: bid **${bid:,.2f}**  /  ask **${ask:,.2f}**")
        size = st.select_slider("Size (units)", [1, 2, 3], value=1)
        b1, b2, b3 = st.columns(3)
        action = None
        if b1.button(f"BUY at ${ask:,.2f}", width="stretch"):
            action = "buy"
        if b2.button(f"SELL at ${bid:,.2f}", width="stretch"):
            action = "sell"
        if b3.button("Pass", width="stretch"):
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
    if st.button("Next hour ▶", type="primary"):
        st.session_state.phase = "start"
        st.rerun()

# ---- suspicion meters -------------------------------------------------------------------
st.divider()
st.markdown("**Bot's suspicion meters: P(informed) per trader**")
cols = st.columns(len(g.trader_ids))
for c, tid in zip(cols, g.trader_ids):
    p = g.tracker.prob(tid)
    c.progress(min(max(p, 0.0), 1.0), text=f"{tid}{' (you)' if tid == g.player_id else ''}: {p:.0%}")
