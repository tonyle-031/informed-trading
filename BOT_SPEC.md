# Bot spec: your three pieces

Everything you write goes in `bot.py`. Note: the game creates a fresh maker at the start of each street (flop, turn, river) with that street's public info, so `__init__` runs three times per hand. Nothing in your code changes because of that. The game already runs with the Naive bot, so you can play while you build. When your code is in, pick "Bayesian bot (yours)" in the sidebar.

Write them in this order. Each part has a worked example. Check your code against it by hand before you play.

---

## Part 1. `BayesianMaker` (Glosten-Milgrom)

### The setup in plain language

The bot doesn't know this hour's real price, but it thinks the price will be one of two things:

- **v_low**: a normal hour, a bit under the public fair value
- **v_high**: a spike

It starts with a belief **p** = P(spike). The game data hands you v_low, v_high and the starting p (`prior_high`) for every hour, built so that p·v_high + (1 − p)·v_low equals the public fair value.

There are two kinds of traders:

- **Informed** (a share **mu** of all trades): they know which scenario is true. They buy if it's a spike, sell if it's normal.
- **Random** (the other 1 − mu): they buy or sell 50/50, no matter what.

### The key idea

The bot can't see who is informed, but it can see whether the trade was a buy or a sell. A buy is a bit more likely when it's a spike, because informed traders only buy in a spike. So every buy should push p up a little, and every sell should push it down. That update is just Bayes' rule.

### Step 1. How likely is a buy, in each scenario?

| | Spike (high) | Normal (low) |
|---|---|---|
| P(buy) | mu + (1 − mu)/2 | (1 − mu)/2 |
| P(sell) | (1 − mu)/2 | mu + (1 − mu)/2 |

Read the first cell as "in a spike, a buy comes from an informed trader (all of them buy) or from a random trader who happens to buy (half of them)."

### Step 2. Bayes: what's P(spike) after seeing a buy?

P(spike | buy) = P(buy | spike) · p ÷ [ P(buy | spike) · p + P(buy | normal) · (1 − p) ]

Same shape for a sell, using the sell row.

### Step 3. The quotes

The bot sets its prices so it breaks even against the trade that hits it:

- **ask** = what the price is worth *if the next trade is a buy* = P(spike | buy) · v_high + (1 − P(spike | buy)) · v_low
- **bid** = what it's worth *if the next trade is a sell* = P(spike | sell) · v_high + (1 − P(spike | sell)) · v_low

That's where the spread comes from. Nobody chose it. It's the bot protecting itself from the informed share. More informed traders (bigger mu) means a wider spread.

### Step 4. After a trade

`on_trade(side)` replaces p with P(spike | buy) or P(spike | sell), whichever side happened. The next `quotes()` call uses the new p.

### What your methods do

- `__init__(v_low, v_high, prior_high, informed_share)`: store the four numbers. p starts at prior_high.
- `quotes()`: returns (bid, ask) from Step 3. It must NOT change p, because the game calls it just to look.
- `on_trade(side)`: side is "buy" or "sell" from the trader's view. Update p (Step 4).

### Worked example (check yourself against this)

v_low = 30, v_high = 250, p = 0.1, mu = 0.2

- P(buy | spike) = 0.2 + 0.8/2 = 0.6, and P(buy | normal) = 0.8/2 = 0.4
- P(spike | buy) = (0.6 · 0.1) ÷ (0.6 · 0.1 + 0.4 · 0.9) = 0.06 ÷ 0.42 = 1/7 ≈ 0.1429
- **ask** = 30 + (1/7) · 220 ≈ **61.43**
- P(spike | sell) = (0.4 · 0.1) ÷ (0.4 · 0.1 + 0.6 · 0.9) = 0.04 ÷ 0.58 ≈ 0.0690
- **bid** = 30 + 0.0690 · 220 ≈ **45.17**

Now someone buys. p becomes 1/7. Quote again:

- P(spike | buy) = (0.6 · 1/7) ÷ (0.6 · 1/7 + 0.4 · 6/7) = 0.6 ÷ (0.6 + 2.4) = **0.2**, so **ask = 74.00**
- P(spike | sell) = (0.4 · 1/7) ÷ (0.4 · 1/7 + 0.6 · 6/7) = 0.4 ÷ 4.0 = **0.1**, so **bid = 52.00**

The whole quote moved up after one buy. That's the bot learning from order flow.

**Edge cases:** if p hits exactly 0 or 1, the formulas still work (no dividing by zero, because the denominators stay positive while 0 < mu < 1). Don't worry about other edge cases tonight.

---

## Part 2. `SuspicionTracker`

### Plain language

After each hour, the game tells the tracker, for every trader who traded: **did their trading make money?** A random trader wins about half the time. An informed one wins more, say 80%. So a trader who keeps winning is probably informed. Same Bayes update as Part 1, just per trader.

### The update

For one trader with current score s = P(informed):

- If they **won**: s_new = 0.8 · s ÷ [ 0.8 · s + 0.5 · (1 − s) ]
- If they **lost**: s_new = 0.2 · s ÷ [ 0.2 · s + 0.5 · (1 − s) ]

(0.8 and 0.5 are `win_rate_informed` and `win_rate_random`, and 0.2 = 1 − 0.8.)

### What your methods do

- `prob(trader_id)`: already written. Returns the score, or the prior (0.1) for a new trader.
- `update(trader_id, won)`: apply the rule above and save the new score in `self.scores`.

### Worked example

Start at 0.1.

- Win: 0.08 ÷ (0.08 + 0.45) = **0.1509**
- Win again: (0.8 · 0.1509) ÷ (0.8 · 0.1509 + 0.5 · 0.8491) = 0.1207 ÷ 0.5453 = **0.2214**
- Instead, if the first hour was a loss: 0.02 ÷ (0.02 + 0.45) = **0.0426**

---

## Part 3. `widen_for_suspicion(bid, ask, p_informed)`

This is your design choice, so there's no single right answer. It decides how the bot treats one trader given their suspicion score. Return a new (bid, ask), or `None` to refuse to quote them.

A simple version to start with:

- Keep the middle of the quote the same.
- Multiply the half-spread by (1 + 3 · p_informed), so a trader at 50% suspicion sees a spread 2.5 times wider.
- If p_informed is above 0.8, return None (refuse).

Play with the numbers. Too strict and the bot refuses random traders by bad luck. Too loose and you never get caught.

---

## How you'll know it works

1. Part 1: run the worked example by hand in a Python shell and get 45.17 / 61.43, then 52.00 / 74.00.
2. `streamlit run app.py`, pick "Bayesian bot (yours)", and play Apr 7. The quotes should drift up during the hour when traders buy.
3. Part 2: win a few hours in a row and watch your meter climb while the random traders' meters sink.
