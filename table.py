"""Poker-table look for the game: HTML/CSS snippets rendered with st.markdown.

Mapping (Texas Hold'em, on Texas power):
  Flop   = day-ahead price, wind forecast at the 10 AM deadline, load forecast
  Turn   = latest wind forecast (posted just before the hour)
  River  = last hour's real-time price
  Hole   = your weather desk's private read on this hour's price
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
.red{color:#c0282d}.blk{color:#1b1b1b}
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
</style>
"""

SUITS = {"price": ("♦", "red"), "wind": ("♠", "blk"), "load": ("♣", "blk"), "hole": ("♥", "red")}


def card(value, label, kind="price", delta=None, extra=""):
    suit, color = SUITS[kind]
    d = f'<div class="delta {"red" if delta and delta.startswith("-") else ""}">{delta}</div>' if delta else ""
    return (f'<div class="card {extra}"><span class="suit {color}">{suit}</span>'
            f'<div class="val {color}">{value}</div><div class="lbl">{label}</div>{d}'
            f'<span class="suit br {color}">{suit}</span></div>')


def back(label="?"):
    return f'<div class="card back show"><div class="val">?</div><div class="lbl" style="color:#fbfaf6">{label}</div></div>'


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
    hole = card(money(signal), "Your weather desk", "hole", extra="hole")
    show = (card(money(revealed_rt), "Real-time settle", "price", extra="show")
            if revealed_rt is not None else back("Showdown"))
    pot = (f'<div class="pot"><div class="chip"><span class="dot" style="background:#c9a227"></span>'
           f'You {money(totals["player"])}</div><div class="chip"><span class="dot" style="background:#3a6ea5">'
           f'</span>Bot {money(totals["bot"])}</div></div>')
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
