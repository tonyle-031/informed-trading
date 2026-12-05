"""Game mechanics: random traders, the player's private signal, trading, settlement,
and the bot's PnL split. No bot logic lives here; it all goes through bot.py.

One round = one delivery hour:
  1. A fresh market maker is created from that hour's public info.
  2. Background random traders arrive in random order. The player gets a slot
     somewhere in that order and only sees the bot's quote when their turn comes.
  3. Every unit traded is a separate trade, so the bot re-quotes after each one.
     (Trading 3 units walks the price against you. That's price impact.)
  4. When the hour ends, every trade settles against the real-time price.
  5. The suspicion tracker learns, for each trader who traded, whether they won.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

import bot as botlib


@dataclass
class Trade:
    hour: int
    trader: str
    side: str  # "buy" / "sell" from the trader's view
    price: float
    refused: bool = False


@dataclass
class HourResult:
    hour: int
    trades: list = field(default_factory=list)
    rt_price: float = float("nan")
    open_bid: float = float("nan")
    open_ask: float = float("nan")
    close_bid: float = float("nan")
    close_ask: float = float("nan")
    player_pnl: float = 0.0
    bot_pnl_vs_random: float = 0.0
    bot_pnl_vs_player: float = 0.0


def trade_pnl(side, price, settle):
    """PnL for the TRADER of one unit. The bot gets the negative."""
    return (settle - price) if side == "buy" else (price - settle)


class Game:
    def __init__(self, hours: pd.DataFrame, maker_name="Naive bot", informed_share=0.15,
                 n_random=5, trade_prob=0.8, signal_noise=0.25, seed=0):
        self.hours = hours.reset_index(drop=True)
        self.maker_name = maker_name
        self.maker_cls = botlib.MAKERS[maker_name]
        self.mu = informed_share
        self.n_random = n_random
        self.trade_prob = trade_prob
        self.signal_noise = signal_noise
        self.rng = np.random.default_rng(seed)
        self.tracker = botlib.SuspicionTracker()

        n = n_random + 1
        ids = [f"T{i}" for i in range(1, n + 1)]
        self.player_id = ids[int(self.rng.integers(n))]
        self.trader_ids = ids
        self.random_ids = [t for t in ids if t != self.player_id]

        self.idx = 0
        self.results: list[HourResult] = []
        self.notes: list[str] = []  # warnings to show in the UI (e.g. fallback)
        self.cur: HourResult | None = None
        self.maker = None
        self._queue_before: list = []
        self._queue_after: list = []
        self.sitting_out: list = []
        self.signal = float("nan")

    # ---- helpers ---------------------------------------------------------
    @property
    def done(self):
        return self.idx >= len(self.hours)

    @property
    def row(self):
        return self.hours.iloc[self.idx]

    def _new_maker(self, r):
        args = (r.v_low, r.v_high, r.prior_high, self.mu)
        try:
            return self.maker_cls(*args)
        except NotImplementedError:
            msg = f"{self.maker_name} isn't written yet, so the Naive bot is standing in."
            if msg not in self.notes:
                self.notes.append(msg)
            return botlib.NaiveMaker(*args)

    def quote_for(self, trader):
        bid, ask = self.maker.quotes()
        return botlib.widen_for_suspicion(bid, ask, self.tracker.prob(trader))

    def _execute(self, trader, side):
        q = self.quote_for(trader)
        if q is None:
            t = Trade(self.cur.hour, trader, side, float("nan"), refused=True)
        else:
            bid, ask = q
            t = Trade(self.cur.hour, trader, side, ask if side == "buy" else bid)
            self.maker.on_trade(side)
        self.cur.trades.append(t)
        return t

    # ---- round flow ------------------------------------------------------
    def start_hour(self):
        r = self.row
        self.cur = HourResult(hour=int(r.hour))
        self.maker = self._new_maker(r)
        self.cur.open_bid, self.cur.open_ask = self.maker.quotes()

        # Player's private signal: a noisy look at the real price
        sigma = self.signal_noise * abs(r.rt_price) + 10.0
        self.signal = float(r.rt_price + self.rng.normal(0, sigma))

        # Random traders, shuffled, with the player's slot dropped in
        arrivals = [(tid, "buy" if self.rng.random() < 0.5 else "sell")
                    for tid in self.random_ids if self.rng.random() < self.trade_prob]
        self.rng.shuffle(arrivals)
        slot = int(self.rng.integers(len(arrivals) + 1))
        acting = {tid for tid, _ in arrivals}
        self.sitting_out = [tid for tid in self.random_ids if tid not in acting]
        # Traders before the player act one at a time via step(); the UI animates them.
        self._queue_before = arrivals[:slot]
        self._queue_after = arrivals[slot:]

    # ---- turn-by-turn ------------------------------------------------------
    def pending_before(self):
        return len(self._queue_before)

    def pending_after(self):
        return len(self._queue_after)

    def step(self):
        """Next random trader acts (before the player's turn, then after it).
        Returns the Trade, or None if nobody is left to act."""
        queue = self._queue_before if self._queue_before else self._queue_after
        if not queue:
            return None
        tid, side = queue.pop(0)
        return self._execute(tid, side)

    def _run_before(self):
        while self._queue_before:
            self.step()

    def player_quote(self):
        self._run_before()
        return self.quote_for(self.player_id)

    def player_act(self, side=None, size=1):
        self._run_before()
        if side in ("buy", "sell"):
            for _ in range(int(size)):
                self._execute(self.player_id, side)

    def finish_hour(self):
        for tid, side in self._queue_after:
            self._execute(tid, side)
        self._queue_after = []
        r = self.row
        self.cur.rt_price = float(r.rt_price)
        self.cur.close_bid, self.cur.close_ask = self.maker.quotes()

        per_trader = {}
        for t in self.cur.trades:
            if t.refused:
                continue
            p = trade_pnl(t.side, t.price, r.rt_price)
            per_trader[t.trader] = per_trader.get(t.trader, 0.0) + p
            if t.trader == self.player_id:
                self.cur.player_pnl += p
                self.cur.bot_pnl_vs_player -= p
            else:
                self.cur.bot_pnl_vs_random -= p

        # Suspicion learns once per trader per hour: did their trading make money?
        for trader, pnl in per_trader.items():
            self.tracker.update(trader, pnl > 0)

        self.results.append(self.cur)
        self.idx += 1
        return self.cur

    # ---- summaries ---------------------------------------------------------
    def history(self) -> pd.DataFrame:
        rows = []
        for res in self.results:
            r = self.hours[self.hours.hour == res.hour].iloc[0]
            rows.append({
                "hour": res.hour,
                "day-ahead": r.da_price,
                "public fair": r.public_fair,
                "real-time": res.rt_price,
                "bot bid (close)": res.close_bid,
                "bot ask (close)": res.close_ask,
                "your PnL": res.player_pnl,
                "bot PnL vs random": res.bot_pnl_vs_random,
                "bot PnL vs you": res.bot_pnl_vs_player,
            })
        return pd.DataFrame(rows)

    def totals(self):
        h = self.history()
        if h.empty:
            return {"player": 0.0, "bot": 0.0, "bot_vs_random": 0.0, "bot_vs_player": 0.0}
        return {
            "player": h["your PnL"].sum(),
            "bot": h["bot PnL vs random"].sum() + h["bot PnL vs you"].sum(),
            "bot_vs_random": h["bot PnL vs random"].sum(),
            "bot_vs_player": h["bot PnL vs you"].sum(),
        }

    def explain(self, res: HourResult) -> str:
        """One-line 'what just happened' after an hour."""
        mine = [t for t in res.trades if t.trader == self.player_id and not t.refused]
        refused = any(t.trader == self.player_id and t.refused for t in res.trades)
        mid_open = (res.open_bid + res.open_ask) / 2
        mid_close = (res.close_bid + res.close_ask) / 2
        moved = mid_close - mid_open
        parts = [f"Real-time settled at ${res.rt_price:,.2f}."]
        if refused:
            parts.append("The bot refused to trade with you. It thinks you're informed.")
        if mine:
            side = mine[0].side
            parts.append(f"You {'bought' if side == 'buy' else 'sold'} {len(mine)} unit(s) "
                         f"and made ${res.player_pnl:,.2f}.")
        else:
            parts.append("You passed.")
        parts.append(f"The bot's price moved {'+' if moved >= 0 else ''}{moved:,.2f} during the hour "
                     f"from order flow. It earned ${res.bot_pnl_vs_random:,.2f} from random traders "
                     f"and ${res.bot_pnl_vs_player:,.2f} from you.")
        return " ".join(parts)
