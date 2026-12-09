"""The house's brain: how the market-making bot sets prices and decides who to trust.

Written by Tristan (BayesianMaker, Part 1) and Tony (SuspicionTracker and the
per-trader informed share, Parts 2-3). See BOT_SPEC.md for the math with worked examples.

How the game uses this file (engine.py is the only caller):

  1. A market maker class (the "house") with
       __init__(v_low, v_high, prior_high, informed_share)
       quotes(mu=None)          -> (bid, ask)
       on_trade(side, mu=None)  side is "buy" or "sell" FROM THE TRADER'S VIEW
                                ("buy" = the trader bought from the house at the ask)
     mu is the informed share to assume for the trader in question (see 3).
     A fresh house is created at the flop of every hand.

  2. SuspicionTracker: one per game. After every hand it updates, per trader,
     P(this trader is informed) from whether they made money.

  3. mu_from_suspicion + widen_for_suspicion: turn that suspicion into how much the
     house trusts a trader's trades (their personal mu) and whether it deals to them at all.

The two-scenario world (Glosten-Milgrom, 1985):
  The house doesn't know this hour's real price. It assumes the price will be either
  v_low (a normal hour) or v_high (a spike), and believes P(spike) = p. A share mu of
  traders are informed: they buy in a spike and sell in a normal hour. Everyone else
  flips a coin. So a buy is slightly more likely in a spike, and every trade is evidence.
"""

# Bounds on the informed share the house will assume for any one trader.
MU_MIN, MU_MAX = 0.02, 0.90


class NaiveMaker:
    """Baseline house. A fixed spread around the public fair value, nudged a little after
    every trade. It doesn't reason about who is trading or why."""

    def __init__(self, v_low, v_high, prior_high, informed_share):
        # Start at the public fair value (the expected price under the public prior).
        self.guess = prior_high * v_high + (1 - prior_high) * v_low
        self.half_spread = max(2.0, 0.05 * abs(self.guess))  # 5% each side, at least $2
        self.nudge = max(0.5, 0.02 * abs(self.guess))        # move 2% per trade, at least $0.50

    def quotes(self, mu=None):  # mu is ignored: the naive bot doesn't model traders
        return self.guess - self.half_spread, self.guess + self.half_spread

    def on_trade(self, side, mu=None):
        # Buys push the price up, sells push it down, by the same fixed amount.
        self.guess += self.nudge if side == "buy" else -self.nudge


class BayesianMaker:
    """Glosten-Milgrom house (BOT_SPEC Part 1). It keeps a belief p = P(spike) and
    updates it with Bayes' rule after every trade. Its quotes are break-even prices:
    the ask is what the hour is worth GIVEN the next trade is a buy, the bid what it's
    worth given a sell. The gap between them (the spread) is the house protecting itself
    from informed traders. Nobody picks it by hand."""

    def __init__(self, v_low, v_high, prior_high, informed_share):
        self.v_low = v_low       # price if it turns out to be a normal hour
        self.v_high = v_high     # price if it turns out to be a spike
        self.p = prior_high      # current belief that the spike scenario is true
        self.mu = informed_share  # default share of informed traders

    def _posterior(self, side, mu=None):
        """P(spike | the next trade is `side`). Does not change self.p.
        mu: informed share for THIS trader (from suspicion); defaults to self.mu."""
        mu = self.mu if mu is None else mu
        # Likelihoods. In a spike, every informed trader buys and half the random ones do.
        # In a normal hour, only the random half buys.
        p_buy_spike = mu + (1 - mu)/2
        p_buy_normal = (1 - mu)/2
        if (side == "buy"):
            like_spike = p_buy_spike
            like_normal = p_buy_normal
        else:
            # A sell is the mirror image: likely in a normal hour, less likely in a spike.
            like_spike = p_buy_normal
            like_normal = p_buy_spike
        # Bayes' rule: posterior = likelihood x prior / (sum over both scenarios).
        numerator = like_spike * self.p
        denominator = numerator + like_normal * (1 - self.p)
        return numerator /denominator

    def quotes(self, mu=None):
        # ask = E[value | next trade is a buy], bid = E[value | next trade is a sell].
        # Written as v_low + P(spike) x (v_high - v_low), which is the same expected value.
        # A bigger mu (a more suspicious trader) makes both posteriors move more,
        # so that trader sees a wider spread.
        ask = self.v_low + self._posterior("buy", mu) * (self.v_high - self.v_low)
        bid = self.v_low + self._posterior("sell", mu) * (self.v_high - self.v_low)
        return bid, ask

    def on_trade(self, side, mu=None):
        # The trade happened, so its posterior becomes the new belief. Every later quote
        # starts from here. That's the house learning from order flow.
        self.p = self._posterior(side, mu)


class SuspicionTracker:
    """Per-trader Bayesian score: P(this trader is informed) (BOT_SPEC Part 2).

    After each hand, the engine reports whether each trader made money. An informed
    trader wins about 75% of the time and a random one about 50%, so a trader who keeps
    winning is probably informed. It's the same Bayes update as the house, run per trader."""

    def __init__(self, prior=0.1, win_rate_informed=0.75, win_rate_random=0.5, volume_power=0.5, max_weight=3.0):
        self.volume_power = volume_power
        self.max_weight = max_weight
        self.prior = prior               # everyone starts at 10% suspicion
        self.q_inf = win_rate_informed   # P(win | informed)
        self.q_rand = win_rate_random    # P(win | random)
        self.scores = {}                 # trader id -> current P(informed)

    def prob(self, trader_id):
        return self.scores.get(trader_id, self.prior)

    def update(self, trader_id, won, volume=1):
        s = self.prob(trader_id)
        
        # Likelihood of this outcome if informed (a) vs if random (b).
        if won:
            a, b = self.q_inf, self.q_rand
        else:
            a, b = 1 - self.q_inf, 1 - self.q_rand
        # Bayes' rule. A win pushes suspicion up (0.75 > 0.5); a loss pulls it down (0.25 < 0.5).
        self.scores[trader_id] = a * s / (a * s + b * (1 - s))
        w = self.weight(volume)
        a, b = self.q_inf ** w, self.q_rand ** w

    def weight(self, volume):
        return min(max(volume, 1) ** self.volume_power, self.max_weight)

# Above this suspicion the house refuses to trade with someone at all.
REFUSE_ABOVE = 0.75

def widen_for_suspicion(bid, ask, p_informed):
    """The quote one specific trader sees (BOT_SPEC Part 3). Widening already happens
    through that trader's personal mu in quotes(), so this only handles refusal."""
    return None if p_informed > REFUSE_ABOVE else (bid, ask)

def mu_from_suspicion(p_informed, floor=MU_MIN):
    """Weight the house gives a trader's actions, as a function of P(informed).
    floor: never treat anyone as less informed than the house's base informed share,
    or the house quotes "known random" traders almost no spread and stops earning."""
    return min(max(p_informed, floor, MU_MIN), MU_MAX)

# The houses the sidebar offers.
MAKERS = {"Naive bot": NaiveMaker, "Bayesian bot (yours)": BayesianMaker}

if __name__ == "__main__":
    # Check against BOT_SPEC Part 1: expect (45.17, 61.43), then (52.0, 74.0) after a buy.
    m = BayesianMaker(30, 250, 0.1, 0.2)
    print(m.quotes())
    m.on_trade("buy")
    print(m.quotes())
