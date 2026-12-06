"""Which days the game plays, and which days models may train on.

THE NO-PEEKING RULE: a model that sets the house's beliefs must never train on a day the
game plays, or the house would secretly know the answers. Days right next to a game day
are also off limits (BUFFER_DAYS), because weather and prices carry over from one day to
the next.

  game days      -> data/game/   (the app and eval.py play these)
  training days  -> data/train/  (fit_spike_model.py learns from these)
  too close      -> skipped      (within BUFFER_DAYS of a game day)

To add a new game day: add it here, rerun build_game_data.py, and refit any model.
"""

import pandas as pd

GAME_DAYS = ["20250406", "20250407", "20260823"]
BUFFER_DAYS = 1

# Boolean to check for the particular game day.
def is_game_day(tag):
    return str(tag) in GAME_DAYS


def too_close(tag):
    """True if `tag` is a game day or within BUFFER_DAYS of one."""
    d = pd.Timestamp(str(tag))
    return any(abs((d - pd.Timestamp(g)).days) <= BUFFER_DAYS for g in GAME_DAYS)


def assert_no_peeking(tags, what="training data"):
    bad = sorted(t for t in tags if too_close(t))
    if bad:
        raise SystemExit(f"NO PEEKING: {what} includes game days or days within {BUFFER_DAYS} "
                         f"day(s) of one: {', '.join(bad)}. Remove them (see days.py).")
