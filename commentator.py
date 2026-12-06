"""The table commentator: short lines that explain what's happening and nudge the player.

Pure functions of the game state, so it never touches the house's logic. app.py decides
when to call them and whether to read them aloud (narrator.py).

Modes:
  Teach  comments on every new card, on how the house's price moved, on your turn, and
         at the showdown
  Hints  only your turn and the showdown
  Off    silent

Lines are built from templates filled with the hand's real numbers, so they're accurate,
fast, and each one only costs ElevenLabs credits once (narrator.py caches by text).
"""

import math

MODES = ["Teach", "Hints", "Off"]


def _gw(mw):
    return abs(mw) / 1000.0


def _money(x):
    return f"${x:,.0f}" if abs(x) >= 10 else f"${x:,.2f}"


# ---- a new card lands -----------------------------------------------------------------
def street_line(street, r, fair, prev_fair, prev_hour_row=None):
    """What the newly dealt public card means, and how the house's public price moved."""
    if street == "flop":
        return (f"Flop. The day-ahead market priced this hour at {_money(r.da_price)}. "
                f"That's yesterday's best guess, and the house starts its quotes right around it.")
    move = fair - prev_fair if prev_fair is not None else 0.0
    moved = (f"so the house moves its public price from {_money(prev_fair)} to {_money(fair)}."
             if abs(move) >= 1 else "so the house's public price barely moves.")
    if street == "turn":
        if math.isnan(r.wind_fcst_latest) or math.isnan(r.wind_fcst_dam):
            return "Turn. No fresh wind forecast this hour, " + moved
        miss = r.wind_fcst_latest - r.wind_fcst_dam
        if miss < -300:
            return (f"Turn. Wind is coming in {_gw(miss):.1f} gigawatts under yesterday's forecast. "
                    f"Less wind means pricier power plants have to run, {moved}")
        if miss > 300:
            return (f"Turn. Wind is coming in {_gw(miss):.1f} gigawatts over the forecast. "
                    f"Extra free wind power pushes prices down, {moved}")
        return f"Turn. Wind is right about where yesterday's forecast said, {moved}"
    if street == "river":
        if prev_hour_row is None:
            return "River. There's no earlier hour today to learn from, " + moved
        gap = prev_hour_row.rt_price - prev_hour_row.da_price
        if abs(gap) < 5:
            return (f"River. Last hour settled at {_money(prev_hour_row.rt_price)}, right on its "
                    f"day-ahead price. Nothing surprising, {moved}")
        word = "above" if gap > 0 else "below"
        return (f"River. Last hour settled {_money(abs(gap))} {word} its day-ahead price. "
                f"Prices tend to stick from one hour to the next, {moved}")
    return ""


# ---- the house reacts to order flow ----------------------------------------------------
def flow_line(trades, q_before, q_after):
    """Trades that happened before the player's turn on this street, and the quote move."""
    done = [t for t in trades if not t.refused]
    if not done:
        return "Quiet table so far. Nobody has traded on this street yet."
    if q_before is None or q_after is None:
        return ""
    buys = sum(t.side == "buy" for t in done)
    sells = len(done) - buys
    mid_move = (q_after[0] + q_after[1]) / 2 - (q_before[0] + q_before[1]) / 2
    if abs(mid_move) < 1:
        return (f"{buys} buy{'s' if buys != 1 else ''} and {sells} sell{'s' if sells != 1 else ''} "
                f"before you, and they mostly cancel out, so the house holds its price.")
    if mid_move > 0:
        return (f"{buys} buy{'s' if buys != 1 else ''} before you, and the house raised its prices "
                f"about {_money(mid_move)}. It can't tell who's informed, so every buy makes it "
                f"a little more worried about a spike.")
    return (f"{sells} sell{'s' if sells != 1 else ''} before you, and the house cut its prices about "
            f"{_money(-mid_move)}. Every sell makes it think the hour will settle lower.")


# ---- your turn ------------------------------------------------------------------------
def hint_line(signal, quote, noise, suspicion):
    """A nudge about the player's edge, in words, plus a warning if the house is onto them."""
    if quote is None:
        return refused_line()
    bid, ask = quote
    sd = noise * abs(signal) + 10.0
    z_buy, z_sell = (signal - ask) / sd, (bid - signal) / sd
    if z_buy > 1:
        line = "Your forecast is way above the house's ask. That's a real edge, if you trust it."
    elif z_buy > 0.3:
        line = ("Your forecast is a bit above the ask. That's an edge, but your forecast is fuzzy, "
                "so maybe bet small.")
    elif z_sell > 1:
        line = "Your forecast is way below the house's bid. That's a real edge on the sell side."
    elif z_sell > 0.3:
        line = "Your forecast is a bit below the bid. A small edge for selling, so keep the bet small."
    else:
        line = ("Your forecast lands inside the house's spread. There's no edge here, "
                "and checking is a perfectly good move.")
    if suspicion > 0.5:
        line += " Careful: the house already suspects you, so your prices are worse than everyone else's."
    elif suspicion > 0.25:
        line += " The house is starting to watch you. Winning every hand is a tell."
    return line


def refused_line():
    return ("The house won't trade with you anymore. In real markets, that's what happens to a "
            "trader everyone knows is informed: nobody wants to be on the other side.")


# ---- showdown ---------------------------------------------------------------------------
def showdown_line(res, player_id):
    """One teaching point from how the hand settled."""
    fair = res.fair_by_street.get("river", float("nan"))
    rt = res.rt_price
    mine = [t for t in res.trades if t.trader == player_id and not t.refused]
    if not math.isnan(fair) and rt - fair > max(30.0, 0.3 * abs(fair)):
        return (f"Spike! The real price came in {_money(rt - fair)} above the house's best public guess. "
                f"That's the risk the spread is there to cover, and why informed buyers are so dangerous to it.")
    if mine and res.player_pnl > 0:
        return ("You beat the house this hand. Your edge came from information it didn't have, which is "
                "exactly the informed trader the house prices against.")
    if mine and res.player_pnl < 0:
        return ("You lost this one. Even a good forecast misses sometimes, and the edge only shows up "
                "over many hands.")
    if res.bot_pnl_vs_random > 0:
        return (f"You sat this one out. The house still made {_money(res.bot_pnl_vs_random)} from the random "
                f"traders, just by charging them the spread.")
    return "You sat this one out. The random traders got lucky against the house this time."
