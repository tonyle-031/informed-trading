"""Poker-table look for the game: HTML/CSS snippets rendered with st.markdown.

Mapping (Texas Hold'em, on Texas power):
  Flop   = day-ahead price, wind forecast at the 10 AM deadline, load forecast
  Turn   = latest wind forecast (posted just before the hour)
  River  = last hour's real-time price
  Hole   = your private price forecast for this hour (from your own weather model)
  Showdown = this hour's real-time price, revealed after you act
"""

CSS = """
<style>
.felt{background:radial-gradient(ellipse at center,#1f7a4a 0%,#145c37 60%,#0e4429 100%);
  border:10px solid #5b3a1e;border-radius:140px;padding:22px 28px 26px;margin:6px 0 14px;
  box-shadow:inset 0 0 40px rgba(0,0,0,.45),0 6px 18px rgba(0,0,0,.25);color:#f3f3ee}
.felt-title{text-align:center;font-size:.85rem;letter-spacing:.18em;text-transform:uppercase;
  opacity:.75;margin-bottom:10px}
.row{display:flex;gap:14px;justify-content:center;flex-wrap:wrap;align-items:flex-end}
.stage{display:flex;flex-direction:column;align-items:center;gap:6px}
.stage-label{font-size:.72rem;letter-spacing:.14em;text-transform:uppercase;opacity:.7}
.cards{display:flex;gap:10px}
.card{width:104px;height:146px;background:#fbfaf6;color:#1b1b1b;border-radius:10px;
  box-shadow:0 3px 8px rgba(0,0,0,.4);position:relative;display:flex;flex-direction:column;
  align-items:center;justify-content:center;text-align:center;padding:6px}
.card .suit{position:absolute;top:6px;left:9px;font-size:1.05rem;line-height:1}
.card .suit.br{top:auto;left:auto;bottom:6px;right:9px;transform:rotate(180deg)}
.card .val{font-size:1.35rem;font-weight:700;line-height:1.1}
.card .lbl{font-size:.68rem;color:#555;margin-top:6px;line-height:1.15}
.card .delta{font-size:.72rem;font-weight:600;margin-top:3px}
.red{color:#c0282d}.blk{color:#1b1b1b}.grn{color:#1f7a3e}.blu{color:#2b6cb0}.amb{color:#b7791f}
.card .suit.grn{font-weight:800;font-size:1.15rem}
.card.back{background:repeating-linear-gradient(45deg,#7d1d22 0 8px,#9b262c 8px 16px);
  border:5px solid #fbfaf6;color:#fbfaf6}
.card.back .val{font-size:2rem}
.card.hole{outline:3px solid #f2c14e;outline-offset:2px}
.card.show{outline:3px solid #f2c14e}
.pot{display:flex;gap:26px;justify-content:center;margin-top:16px;flex-wrap:wrap}
.chip{display:flex;align-items:center;gap:8px;background:rgba(0,0,0,.25);border-radius:999px;
  padding:5px 14px 5px 6px;font-weight:600}
.chip .dot{width:26px;height:26px;border-radius:50%;border:4px dashed #fff;display:inline-block}
.seats{display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin:4px 0 2px}
.seat{width:92px;text-align:center;font-size:.8rem}
.seat .ring{width:58px;height:58px;margin:0 auto 4px;border-radius:50%;display:flex;
  align-items:center;justify-content:center;font-weight:700;font-size:.95rem;color:#fff}
.seat.you .ring{box-shadow:0 0 0 3px #f2c14e}
.steps{display:flex;gap:8px;justify-content:center;margin:2px 0 6px;flex-wrap:wrap}
.stp{padding:4px 14px;border-radius:999px;font-size:.78rem;font-weight:600;
  background:#1b2a21;color:#8aa396;border:1px solid #2f5d43}
.stp.done{color:#cfe3d6;background:#20382b}
.stp.now{background:#f2c14e;color:#1b1b1b;border-color:#f2c14e}
.comm{margin:0 0 22px;padding:14px 18px;line-height:1.55}
.comm p{margin:0 0 8px}
.comm p:last-child{margin-bottom:0}
.hand{margin:0 0 22px}
.hand .stage-label{margin-bottom:12px;letter-spacing:.1em}
.hand .cards{gap:14px}
.comm{margin:0 0 26px}
.hand{margin-top:12px}
.hand .stage-label{margin-bottom:12px}
</style>
"""

# The street_tracker_html function helps as a visual aid to the player on what turn of the hour they're at.
def street_tracker_html(street):
    steps = ["flop", "turn", "river", "showdown"]
    cur = steps.index(street) if street in steps else 3
    chips = "".join(
        f'<span class="stp {"done" if i < cur else "now" if i == cur else ""}">{i+1}. {s.title()}</span>'
        for i, s in enumerate(steps))
    return f'<div class="steps">{chips}</div>'

# Custom suits, one per category: price = dollar, wind = wind gust, load = lightning bolt (demand),
# your private read = eye (inside information).
SUITS = {"price": ("$", "grn"), "wind": ("🌬", "blu"), "load": ("⚡", "amb"), "hole": ("👁", "red")}

# The card function 
def card(value, label, kind="price", delta=None, extra=""):
    suit, color = SUITS[kind]
    d = f'<div class="delta {"red" if delta and delta.startswith("-") else ""}">{delta}</div>' if delta else ""
    return (f'<div class="card {extra}"><span class="suit {color}">{suit}</span>'
            f'<div class="val {color}">{value}</div><div class="lbl">{label}</div>{d}'
            f'<span class="suit br {color}">{suit}</span></div>')


def back(label="?", extra="show"):
    return (f'<div class="card back {extra}"><div class="val">?</div>'
            f'<div class="lbl" style="color:#fbfaf6">{label}</div></div>')


def stage(name, cards_html):
    return f'<div class="stage"><div class="stage-label">{name}</div><div class="cards">{cards_html}</div></div>'


def money(x):
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def table_html(r, prev_rt, signal, revealed_rt, totals, hour_label):
    flop = (card(f"${r.da_price:,.0f}", "Day-ahead price", "price")
            + card(f"{r.wind_fcst_dam / 1000:,.1f} GW", "Wind fcst at deadline", "wind")
            + card(f"{r.load_fcst_dam / 1000:,.0f} GW", "Load forecast", "load"))
    d = (r.wind_fcst_latest - r.wind_fcst_dam) / 1000
    turn = card(f"{r.wind_fcst_latest / 1000:,.1f} GW", "Latest wind fcst", "wind", delta=f"{d:+.1f} GW")
    river = card(money(prev_rt) if prev_rt is not None else "n/a", "Last hour real-time", "price")
    hole = card(money(signal), "Your price forecast", "hole", extra="hole")
    show = (card(money(revealed_rt), "Real-time settle", "price", extra="show")
            if revealed_rt is not None else back("Showdown"))
    pot = (f'<div class="pot"><div class="chip"><span class="dot" style="background:#c9a227"></span>'
           f'You {money(totals["player"])}</div><div class="chip"><span class="dot" style="background:#3a6ea5">'
           f'</span>House {money(totals["bot"])}</div></div>')
    return (f'<div class="felt"><div class="felt-title">{hour_label}</div><div class="row">'
            f'{stage("Flop", flop)}{stage("Turn", turn)}{stage("River", river)}'
            f'{stage("Your hand", hole)}{stage("Showdown", show)}</div>{pot}</div>')


def seats_html(trader_ids, player_id, prob):
    out = []
    for tid in trader_ids:
        p = prob(tid)
        hue = int(120 * (1 - min(max(p, 0), 1)))  # green -> red
        you = tid == player_id
        out.append(f'<div class="seat {"you" if you else ""}"><div class="ring" '
                   f'style="background:hsl({hue},60%,40%)">{p:.0%}</div>{tid}{" (you)" if you else ""}</div>')
    return f'<div class="seats">{"".join(out)}</div>'


# ---- turn-based table (seats around an oval) ------------------------------------------
import math  # noqa: E402

CSS += """
<style>
.ptable{position:relative;width:100%;height:560px;margin:46px 0 54px}
.ptable .oval{position:absolute;left:10%;right:10%;top:60px;bottom:60px;border-radius:50%/50%;
  background:radial-gradient(ellipse at center,#1f7a4a 0%,#145c37 62%,#0e4429 100%);
  border:12px solid #5b3a1e;box-shadow:inset 0 0 50px rgba(0,0,0,.5),0 8px 20px rgba(0,0,0,.25)}
.ptable .center{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);
  display:flex;flex-direction:column;align-items:center;gap:7px;color:#f3f3ee;width:72%}
.house{background:rgba(0,0,0,.35);border-radius:999px;padding:6px 16px;font-weight:600;font-size:.95rem;
  white-space:nowrap}
.house b{color:#f2c14e}
.hl{font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;opacity:.75}
.card.sm{width:76px;height:108px;padding:4px}
.card.sm .val{font-size:1.02rem}.card.sm .lbl{font-size:.6rem;margin-top:4px}
.card.sm .delta{font-size:.62rem}
.ptable .card.sm{width:60px;height:86px;padding:3px;border-radius:8px}
.ptable .card.sm .val{font-size:.84rem}.ptable .card.sm .lbl{font-size:.5rem;margin-top:2px}
.ptable .card.sm .delta{font-size:.52rem}.ptable .card.sm .suit{font-size:.8rem;top:3px;left:5px}
.ptable .card.sm .suit.br{bottom:3px;right:5px}
.ptable .cards{gap:5px}.ptable .row{gap:8px;flex-wrap:nowrap}.ptable .stage-label{font-size:.6rem}
.ptable .house{font-size:.78rem;padding:4px 12px}.ptable .hl{font-size:.62rem}
.ptable .pot .chip{font-size:.8rem}
.card.lg{width:130px;height:184px}.card.lg .val{font-size:1.7rem}.card.lg .lbl{font-size:.8rem}
.pseat{position:absolute;transform:translate(-50%,-50%);width:120px;text-align:center;z-index:2;
  transition:transform .2s}
.pseat .av{width:64px;height:64px;margin:0 auto;border-radius:50%;display:flex;align-items:center;
  justify-content:center;font-weight:700;color:#fff;border:3px solid #fbfaf6;
  box-shadow:0 3px 8px rgba(0,0,0,.35);font-size:.95rem}
.pseat .nm{font-weight:700;font-size:.85rem;margin-top:3px}
.pseat .sub{font-size:.68rem;opacity:.7}
.pseat .act{display:inline-block;margin-top:4px;border-radius:8px;padding:3px 8px;font-size:.78rem;
  font-weight:700;color:#fff;background:#888;white-space:nowrap}
.act.buy{background:#2f8f46}.act.sell{background:#c0392b}.act.out{background:#6b6b6b}
.act.wait{background:transparent;color:inherit;opacity:.5;font-weight:500}
.act.turn{background:#f2c14e;color:#1b1b1b}.act.refused{background:#7d1d22}
.pseat.active{transform:translate(-50%,-50%) scale(1.12)}
.pseat.active .av{box-shadow:0 0 0 5px #f2c14e,0 0 24px #f2c14e}
.pseat.you .av{border-color:#f2c14e}
.comm{background:#14231b;border:1px solid #2f5d43;border-radius:14px;padding:10px 16px;margin:8px 0 4px;
  color:#e8efe9;font-size:.95rem;line-height:1.45}
.comm .who{font-size:.72rem;letter-spacing:.08em;text-transform:uppercase;color:#f2c14e;margin-bottom:4px}
.comm p{margin:2px 0}
.comm p.new{color:#fff;font-weight:600}
.hand{display:flex;gap:18px;align-items:center}
.hand .chips{display:flex;flex-direction:column;gap:8px}
</style>
"""


def _seat_xy(i, n):
    """Seat 0 is the player at the bottom; others go clockwise around the oval."""
    a = math.pi / 2 + 2 * math.pi * i / n
    return 50 + 44 * math.cos(a), 50 + 46 * math.sin(a)


def seat_html(s, x, y):
    p = s["p"]
    hue = int(120 * (1 - min(max(p, 0), 1)))
    cls = "pseat" + (" active" if s.get("active") else "") + (" you" if s["you"] else "")
    name = "YOU" if s["you"] else s["id"]
    return (f'<div class="{cls}" style="left:{x:.1f}%;top:{y:.1f}%">'
            f'<div class="av" style="background:hsl({hue},60%,38%)">{p:.0%}</div>'
            f'<div class="nm">{name}</div><div class="sub">{"seat " + s["id"] if s["you"] else "&nbsp;"}</div>'
            f'<div class="act {s["kind"]}">{s["text"]}</div></div>')


def poker_table_html(r, prev_rt, revealed_rt, quote, seats, hour_label, totals, street=None, fair=None):
    """seats: list of dicts {id, you, p, kind, text, active}; the player must be first.
    street: "flop" / "turn" / "river" (cards up to it are face up) or None for showdown."""
    shown = {"flop": 1, "turn": 2, "river": 3}.get(street, 3)
    d = (r.wind_fcst_latest - r.wind_fcst_dam) / 1000
    flop = (card(f"${r.da_price:,.0f}", "Day-ahead", "price", extra="sm")
            + card(f"{r.wind_fcst_dam / 1000:,.1f} GW", "Wind at deadline", "wind", extra="sm")
            + card(f"{r.load_fcst_dam / 1000:,.0f} GW", "Load fcst", "load", extra="sm"))
    turn = (card(f"{r.wind_fcst_latest / 1000:,.1f} GW", "Latest wind", "wind", delta=f"{d:+.1f} GW", extra="sm")
            if shown >= 2 else back("Turn", "sm"))
    river = (card(money(prev_rt) if prev_rt is not None else "n/a", "Last hour RT", "price", extra="sm")
             if shown >= 3 else back("River", "sm"))
    show = (card(money(revealed_rt), "Real-time settle", "price", extra="sm show")
            if revealed_rt is not None else back("Showdown", "show sm"))
    q = (f'House quotes &nbsp;bid <b>${quote[0]:,.2f}</b> / ask <b>${quote[1]:,.2f}</b>'
         if quote else "The house")
    street_txt = (f"{street.upper()} betting" if street else "SHOWDOWN")
    fair_txt = f' · public price <b>${fair:,.0f}</b>' if fair is not None else ""
    center = (f'<div class="center"><div class="hl">{hour_label} · {street_txt}</div>'
              f'<div class="house">🎩 {q}{fair_txt}</div>'
              f'<div class="row">{stage("Flop", flop)}{stage("Turn", turn)}{stage("River", river)}'
              f'{stage("Showdown", show)}</div>'
              f'<div class="pot" style="margin-top:4px"><div class="chip"><span class="dot" style="background:#c9a227">'
              f'</span>You {money(totals["player"])}</div><div class="chip"><span class="dot" style="background:#3a6ea5">'
              f'</span>House {money(totals["bot"])}</div></div></div>')
    n = len(seats)
    seat_divs = "".join(seat_html(s, *_seat_xy(i, n)) for i, s in enumerate(seats))
    return f'<div class="ptable"><div class="oval"></div>{center}{seat_divs}</div>'


def hand_html(r, signals, sds, shown):
    """Your private hand: one card per street, each a sharper read from your weather desk.
    signals/sds: street -> price read / its fuzziness. shown: how many cards are face up (0-3)."""
    def gw(x):
        return "n/a" if x != x else f"{x / 1000:,.1f} GW"

    def miss(a, b):
        return None if (a != a or b != b) else f"{(a - b) / 1000:+.1f} GW vs fcst"

    specs = [
        ("flop", f"Wind now {gw(r.wind_actual)}", miss(r.wind_actual, r.wind_fcst_dam)),
        ("turn", f"Demand now {gw(r.load_actual)}", miss(r.load_actual, r.load_fcst_dam)),
        ("river", "Final call", None),
    ]
    cards = []
    for i, (street, label, delta) in enumerate(specs):
        if i < shown and street in signals:
            val = f"{money(signals[street])}"
            lbl = f"{label}<br><b>read ±{money(sds[street])}</b>"
            cards.append(card(val, lbl, "hole", delta=delta, extra="hole"))
        else:
            cards.append(back(street.capitalize(), ""))
    return (f'<div class="hand"><div class="stage"><div class="stage-label" style="opacity:.8">'
            f'Your hand · your weather desk&#39;s private reads, sharper each street</div>'
            f'<div class="cards">{"".join(cards)}</div></div></div>')


def commentary_html(lines):
    """The commentator's bubble. The newest line is bold."""
    if not lines:
        return ""
    body = "".join(f'<p class="{"new" if i == len(lines) - 1 else ""}">{l}</p>' for i, l in enumerate(lines))
    return f'<div class="comm"><div class="who">🎙 Commentator</div>{body}</div>'
