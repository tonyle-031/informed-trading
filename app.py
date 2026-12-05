"""Streamlit game shell.  Run:  streamlit run app.py"""

import glob
import os
import time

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
    maker_name = st.radio("The house plays", list(botlib.MAKERS), format_func=lambda n: n.replace(" bot", ""))
    mu = st.slider("Share of informed traders the house assumes", 0.05, 0.5, 0.15, 0.05)
    n_random = st.slider("Random traders per hour", 2, 10, 5)
    noise = st.slider("Your signal noise", 0.0, 1.0, 0.25, 0.05,
                      help="0 = you see the real price exactly. Higher = fuzzier.")
    seed = st.number_input("Seed", 0, 10_000, 7)
    fast = st.toggle("Fast deal", value=False, help="Speed up the other players' turns.")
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
st.caption("Texas Hold'em, on Texas power. You play against the house, a market-making bot, like the house "
           "in blackjack. The community cards are public and the house sees them too. Your hole card is a "
           "private read on this hour's ERCOT real-time price. Bet against the house without giving away your "
           "tells. Every trade settles at the showdown price (HB_NORTH).")
with st.expander("How to play"):
    st.markdown(
        "**You play against the house**, like in blackjack. The house is a market-making bot that quotes every player at the table a price "
        "to buy at (the ask) and a price to sell at (the bid). Everyone trades against the house, never "
        "against each other.\n\n"
        "**One hand = one hour of real Texas power prices.** The flop, turn and river are public news "
        "(day-ahead price, wind forecasts, last hour's price). The house sees them and moves its price.\n\n"
        "**Your hole card is your edge.** It's a private, noisy read on where this hour's real-time price "
        "will settle. If it's above the house's ask, buy. If it's below the bid, sell. Otherwise check.\n\n"
        "**The house is watching you.** The other seats are random traders who buy and sell at random. The "
        "house learns from every trade, and it tracks who keeps winning. Win too obviously and the house "
        "widens your quotes, then stops dealing you in. Hide in the noise.\n\n"
        "**Showdown.** After the river, the real price is revealed and every trade settles against it.")
for note in g.notes:
    st.info(note)

# ---- end of game ------------------------------------------------------------------
if g.done and st.session_state.phase != "reveal":
    t = g.totals()
    st.subheader("Final scorecard")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Your PnL", f"${t['player']:,.0f}")
    c2.metric("House total PnL", f"${t['bot']:,.0f}")
    c3.metric("House earned from random traders", f"${t['bot_vs_random']:,.0f}")
    c4.metric("House lost to you (informed)", f"${-t['bot_vs_player']:,.0f}")
    st.write(f"You were **{g.player_id}**. The house's final suspicion of you: "
             f"**{g.tracker.prob(g.player_id):.0%}**.")
    st.dataframe(g.history(), hide_index=True, width="stretch")
    st.stop()

# ---- helpers -------------------------------------------------------------------------
def current_row():
    if st.session_state.phase == "reveal" and st.session_state.last is not None:
        return g.hours[g.hours.hour == st.session_state.last.hour].iloc[0], g.idx - 1
    return g.row, g.idx


def seats(active=None):
    """Seat info for every trader, player first, from this hour's trades so far."""
    phase = st.session_state.phase
    out = []
    order = [g.player_id] + [t for t in g.trader_ids if t != g.player_id]
    trades = g.cur.trades if g.cur else []
    if phase != "reveal":
        trades = [t for t in trades if t.street == g.street]  # bubbles show this street only
    for tid in order:
        mine = [t for t in trades if t.trader == tid]
        you = tid == g.player_id
        if mine and mine[-1].refused:
            kind, text = "refused", "refused by the house"
        elif mine:
            t = mine[-1]
            n = len(mine)
            kind = t.side
            text = f"{'BUY' if t.side == 'buy' else 'SELL'}{f' x{n}' if n > 1 else ''} @ ${t.price:,.2f}"
        elif you and phase == "trade":
            kind, text = "turn", "your turn"
        elif you and phase in ("closing", "reveal"):
            kind, text = "out", "checked"
        elif tid in g.sitting_out:
            kind, text = "out", "sits out"
        else:
            kind, text = "wait", "waiting"
        out.append({"id": tid, "you": you, "p": g.tracker.prob(tid), "kind": kind,
                    "text": text, "active": tid == active})
    return out


def render(slot, active=None, show_quote=True):
    r, idx = current_row()
    prev = g.hours[g.hours.hour == int(r.hour) - 1]
    prev_rt = float(prev.rt_price.iloc[0]) if len(prev) else None
    reveal = st.session_state.phase == "reveal"
    revealed = float(r.rt_price) if reveal else None
    quote = g.maker.quotes() if (show_quote and g.maker is not None) else None
    street = None if reveal else g.street
    fair = g.cur.fair_by_street.get(g.street) if (g.cur and not reveal) else None
    label = f"Hour {int(r.hour):02d}:00 · hand {idx + 1} of {len(g.hours)}"
    slot.markdown(table.poker_table_html(r, prev_rt, revealed, quote, seats(active), label, g.totals(),
                                         street=street, fair=fair),
                  unsafe_allow_html=True)


delay = 0.35 if fast else 0.9

# ---- round flow ------------------------------------------------------------------------
if st.session_state.phase == "start":
    g.start_hour()
    st.session_state.phase = "dealing"

table_slot = st.empty()

if st.session_state.phase == "dealing":
    render(table_slot)
    time.sleep(delay)  # let the newly dealt card land before anyone acts
    while g.pending_before():
        time.sleep(delay)
        t = g.step()
        render(table_slot, active=t.trader)
    time.sleep(delay / 2)
    st.session_state.phase = "trade"
    st.rerun()

if st.session_state.phase == "closing":
    render(table_slot)
    while g.pending_after():
        time.sleep(delay)
        t = g.step()
        render(table_slot, active=t.trader)
    time.sleep(delay)
    if g.last_street:
        st.session_state.last = g.finish_hour()
        st.session_state.phase = "reveal"
    else:
        g.next_street()  # deal the turn / river: new public info for the house
        st.session_state.phase = "dealing"
    st.rerun()

render(table_slot, active=g.player_id if st.session_state.phase == "trade" else None)

# ---- your seat: hand + actions -----------------------------------------------------------
hand_col, act_col = st.columns([1, 2])
hand_col.markdown(table.hand_html(g.signal), unsafe_allow_html=True)

with act_col:
    if st.session_state.phase == "trade":
        q = g.player_quote()
        if q is None:
            st.error("The house won't deal you in this hand. It has you pegged as a shark.")
            if st.button("Continue", type="primary"):
                g.player_act(None)
                st.session_state.phase = "closing"
                st.rerun()
        else:
            bid, ask = q
            st.markdown(f"#### Your turn on the {g.street}. The house quotes you **${bid:,.2f}** / **${ask:,.2f}**")
            size = st.select_slider("Bet size (units)", [1, 2, 3], value=1)
            b1, b2, b3 = st.columns(3)
            action = None
            if b1.button(f"BUY (bet up) at ${ask:,.2f}", width="stretch"):
                action = "buy"
            if b2.button(f"SELL (bet down) at ${bid:,.2f}", width="stretch"):
                action = "sell"
            if b3.button("Check (pass)", width="stretch"):
                action = "pass"
            if action:
                g.player_act(None if action == "pass" else action, size)
                st.session_state.phase = "closing"
                st.rerun()

    elif st.session_state.phase == "reveal":
        res = st.session_state.last
        recap = g.explain(res)
        st.success(recap)
        if narrate_on:
            audio = narrator.narrate(recap)
            if audio:
                st.audio(audio, format="audio/mp3", autoplay=True)
            else:
                st.caption("Narrator couldn't reach ElevenLabs, so no audio this hour.")
        if st.button("Deal next hand ▶", type="primary"):
            st.session_state.phase = "start"
            st.rerun()

hist = g.history()
if not hist.empty:
    with st.expander("Price history so far"):
        st.line_chart(hist.set_index("hour")[["day-ahead", "public fair", "real-time"]])
