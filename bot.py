"""The market maker's brain.  THIS FILE IS YOURS (Tristan).

The game (engine.py / app.py) only talks to the bot through the three things below:

  1. A market maker class with:
       __init__(self, v_low, v_high, prior_high, informed_share)
       quotes(self) -> (bid, ask)
       on_trade(self, side)        side is "buy" or "sell" FROM THE TRADER'S VIEW
                                   ("buy" = trader bought from the bot at the ask)
     A fresh maker is created at the start of every hour.

  2. SuspicionTracker: one per game, remembers every trader across hours.

  3. widen_for_suspicion(bid, ask, p_informed): how the bot changes the quote it
     shows one specific trader, given how suspicious it is of them.

NaiveMaker is finished and works, so the game runs tonight.
BayesianMaker, SuspicionTracker and widen_for_suspicion are stubs for you to write.
Read BOT_SPEC.md first. Until you fill them in, the game falls back to safe defaults.
"""

MU_MIN, MU_MAX = 0.02, 0.90

class NaiveMaker:
    """Reference bot (done). Fixed spread around the public fair value, and a small
    nudge after every trade. Ignores who is trading and what the flow is saying."""

    def __init__(self, v_low, v_high, prior_high, informed_share):
        self.guess = prior_high * v_high + (1 - prior_high) * v_low  # = public fair value
        self.half_spread = max(2.0, 0.05 * abs(self.guess))
        self.nudge = max(0.5, 0.02 * abs(self.guess))

    def quotes(self):
        return self.guess - self.half_spread, self.guess + self.half_spread

    def on_trade(self, side):
        self.guess += self.nudge if side == "buy" else -self.nudge


class BayesianMaker:
    """Glosten-Milgrom market maker. YOUR CODE. See BOT_SPEC.md part 1."""

    def __init__(self, v_low, v_high, prior_high, informed_share):
        self.v_low = v_low
        self.v_high = v_high
        self.p = prior_high  # current belief that the high scenario is true
        self.mu = informed_share

    def _posterior(self, side):
        """P(spike | the next trade is `side`). Does not change self.p."""
        p_buy_spike = self.mu + (1 - self.mu)/2
        p_buy_normal = (1 - self.mu)/2
        if (side == "buy"):
            like_spike = p_buy_spike
            like_normal = p_buy_normal
        else:
            like_spike = p_buy_normal
            like_normal = p_buy_spike
        numerator = like_spike * self.p
        denominator = numerator + like_normal * (1 - self.p)
        return numerator /denominator

    def quotes(self):
        # return (bid, ask) where ask = E[value | next trade is a buy]
        #                       bid = E[value | next trade is a sell]
        ask = self.v_low + self._posterior("buy") * (self.v_high - self.v_low)
        bid = self.v_low + self._posterior("sell") * (self.v_high - self.v_low)
        return bid, ask

    def on_trade(self, side):
        # update self.p with Bayes' rule given the trade direction
        self.p = self._posterior(side)


class SuspicionTracker:
    """Per-trader Bayesian 'is this trader informed?' score. YOUR CODE.
    See BOT_SPEC.md part 2. The stub below never changes its mind."""

    def __init__(self, prior=0.1, win_rate_informed=0.8, win_rate_random=0.5):
        self.prior = prior
        self.q_inf = win_rate_informed
        self.q_rand = win_rate_random
        self.scores = {}

    def prob(self, trader_id):
        return self.scores.get(trader_id, self.prior)

    def update(self, trader_id, won):
        s = self.prob(trader_id)
        if won:
            a, b = self.q_inf, self.q_rand
        else:
            a, b = 1 - self.q_inf, 1 - self.q_rand
        self.scores[trader_id] = a * s / (a * s + b * (1 - s))


REFUSE_ABOVE = 0.75

def widen_for_suspicion(bid, ask, p_informed):
    return None if p_informed > REFUSE_ABOVE else (bid, ask)

def mu_from_suspicion(p_informed):
    """Weight the house gives a trader's actions, as a function of P(informed)."""
    return min(max(p_informed, MU_MIN), MU_MAX)


MAKERS = {"Naive bot": NaiveMaker, "Bayesian bot (yours)": BayesianMaker}


if __name__ == "__main__":
    m = BayesianMaker(30, 250, 0.1, 0.2)
    print(m.quotes())
    m.on_trade("buy")
    print(m.quotes())
