#!/usr/bin/env python3
"""The BTC plan image: an HTML/SVG card rendered with headless Chrome.

Left rail: bias + price ladder in the same order as on the chart. Right: the last 24h of
M15 candles framed on the plan, with the entry zone, targets, cancel level and the two
scenarios (plan / cancelled). Bottom: the three entry conditions.
"""

import base64
import html
import math
import os
import shutil
import subprocess
import tempfile
from datetime import datetime

import btc_daily_bot as bot

W, H, SCALE = 1600, 900, 1.6  # 2560x1440, the largest size Telegram keeps
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
FONTS = [("Barlow", 500, "Barlow-Medium.ttf"), ("Barlow", 600, "Barlow-SemiBold.ttf"),
         ("Barlow", 700, "Barlow-Bold.ttf"), ("Barlow Condensed", 800, "BarlowCondensed-ExtraBold.ttf")]
CHROME = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")

INK, TEXT, MUTED, AMBER = "#0b0e13", "#eef1f5", "#8d97a6", "#f2a33a"
UP, DOWN = "#22b880", "#e5505f"          # candles
LONG, SHORT = "#2fd692", "#ff5c6c"       # bias
EMAS = (("e20", "20", "#e8d9a0"), ("e50", "50", "#7fb2ff"), ("e200", "200", "#a78bfa"))

# Chart box and the "future" strip right of the last candle
CX0, CX1, CY0, CY1 = 508, 1364, 96, 722
NOW_X = 1124
TAG_W = 186
BARS = 96

BTC_LOGO = (
    '<svg viewBox="0 0 64 64" width="{s}" height="{s}"><path fill="#f7931a" d="M63.04 39.741c-4.274 17.143-21.638 '
    '27.575-38.783 23.301C7.12 58.768-3.313 41.404.962 24.262 5.234 7.117 22.597-3.317 39.737.957c17.144 4.274 '
    '27.576 21.64 23.302 38.784z"/><path fill="#fff" d="M46.11 27.441c.636-4.258-2.606-6.547-7.039-8.074l1.438-5.768'
    '-3.512-.875-1.4 5.616c-.922-.23-1.87-.447-2.812-.662l1.41-5.653-3.509-.875-1.439 5.766c-.764-.174-1.514-.346'
    '-2.242-.527l.004-.018-4.842-1.209-.934 3.75s2.605.597 2.55.634c1.422.355 1.68 1.296 1.636 2.042l-1.638 6.571'
    'c.098.025.225.061.365.117l-.37-.092-2.297 9.205c-.174.432-.615 1.08-1.609.834.035.051-2.552-.637-2.552-.637'
    'l-1.743 4.02 4.57 1.139c.85.213 1.683.436 2.502.646l-1.453 5.835 3.507.875 1.44-5.772c.957.26 1.887.5 2.797.726'
    'l-1.434 5.745 3.511.875 1.453-5.823c5.987 1.133 10.49.676 12.383-4.738 1.527-4.36-.075-6.875-3.225-8.516 '
    '2.294-.531 4.022-2.04 4.483-5.157zm-8.022 11.249c-1.086 4.36-8.426 2.004-10.807 1.412l1.928-7.729c2.38.594 '
    '10.011 1.77 8.88 6.317zm1.086-11.312c-.99 3.966-7.1 1.951-9.083 1.457l1.748-7.01c1.983.494 8.367 1.416 7.335 '
    '5.553z"/></svg>')


def spread(items, gap, lo, hi):
    """Move (y, ...) tags apart so neighbours are at least `gap` px from each other, inside [lo, hi]."""
    items = sorted(items, key=lambda t: t[0])
    ys = [t[0] for t in items]
    for _ in range(60):
        for i in range(len(ys) - 1):
            need = (gap(items[i], items[i + 1])) - (ys[i + 1] - ys[i])
            if need > 0.1:
                ys[i] -= need / 2
                ys[i + 1] += need / 2
        ys = [min(max(y, lo), hi) for y in ys]
    return [(y,) + tuple(t) for y, t in zip(ys, items)]


def chart_svg(data, a):
    p, price, short = a["primary"], a["price"], a["direction"] == "SHORT"
    accent = SHORT if short else LONG
    candles = data["M15"][-BARS:]
    n = len(candles)
    step = (NOW_X - CX0) / n

    # Frame the plan; recent candles may extend the frame a little, old spikes may not.
    levels = [p["tp1"], p["tp2"], p["lo"], p["hi"], p["cancel"], price]
    base = max(levels) - min(levels)
    recent = candles[-40:]
    lo = min(min(levels), max(min(c["l"] for c in recent), min(levels) - 0.3 * base)) - base * 0.09
    hi = max(max(levels), min(max(c["h"] for c in recent), max(levels) + 0.3 * base)) + base * 0.09

    def y(v):
        return CY1 - (v - lo) / (hi - lo) * (CY1 - CY0)

    def x(i):
        return CX0 + (i + 0.5) * step

    o = [f'<svg class="chart" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         f'<defs><clipPath id="c"><rect x="{CX0}" y="{CY0}" width="{NOW_X - CX0}" height="{CY1 - CY0}"/></clipPath>'
         f'<linearGradient id="z" x1="0" x2="1"><stop offset="0" stop-color="{accent}" stop-opacity="0"/>'
         f'<stop offset=".45" stop-color="{accent}" stop-opacity=".26"/>'
         f'<stop offset="1" stop-color="{accent}" stop-opacity=".34"/></linearGradient></defs>']

    # grid: a few round prices, very quiet
    rng = hi - lo
    gstep = next(s for s in (50, 100, 200, 250, 500, 1000, 2000, 5000) if rng / s <= 6)
    grid = []
    v = (int(lo / gstep) + 1) * gstep
    while v < hi:
        grid.append(v)
        o.append(f'<line x1="{CX0}" x2="{CX1}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#fff" stroke-opacity=".055"/>')
        v += gstep
    for i, c in enumerate(candles):
        t = datetime.fromtimestamp(c["t"], bot.TZ)
        if t.minute == 0 and t.hour % 6 == 0 and 30 < x(i) - CX0 and x(i) < NOW_X - 30:
            lab = f"{t:%d %b}" if t.hour == 0 else f"{t:%H:%M}"
            o.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{CY0}" y2="{CY1}" stroke="#fff" stroke-opacity=".04"/>'
                     f'<text x="{x(i):.1f}" y="{CY1 + 32}" class="ax" text-anchor="middle">{lab}</text>')
    # the future strip
    o.append(f'<rect x="{NOW_X}" y="{CY0}" width="{CX1 - NOW_X}" height="{CY1 - CY0}" fill="#fff" fill-opacity=".028"/>')

    # entry zone: fades in from the left so it does not cover older candles
    zt, zb = y(p["hi"]), y(p["lo"])
    zx = CX0 + (NOW_X - CX0) * 0.3
    o.append(f'<rect x="{zx:.1f}" y="{zt:.1f}" width="{CX1 - zx:.1f}" height="{zb - zt:.1f}" fill="url(#z)"/>')

    # candles + EMAs
    o.append('<g clip-path="url(#c)">')
    for key, _, col in EMAS:
        pts = [(x(i), y(v)) for i, v in enumerate(a["sig"]["M15"][key][-n:]) if v is not None]
        if pts:
            o.append(f'<polyline points="{" ".join(f"{px:.1f},{py:.1f}" for px, py in pts)}" fill="none" '
                     f'stroke="{col}" stroke-width="2" stroke-opacity=".75" stroke-linejoin="round"/>')
    bw = step * 0.64
    for i, c in enumerate(candles):
        col = UP if c["c"] >= c["o"] else DOWN
        top, bot_ = y(max(c["o"], c["c"])), y(min(c["o"], c["c"]))
        o.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{y(c["h"]):.1f}" y2="{y(c["l"]):.1f}" stroke="{col}" '
                 f'stroke-width="1.5"/><rect x="{x(i) - bw / 2:.1f}" y="{top:.1f}" width="{bw:.1f}" '
                 f'height="{max(bot_ - top, 1.5):.1f}" rx=".8" fill="{col}"/>')
    o.append('</g>')

    # levels: drawn from the present into the future only
    lx = NOW_X - 150
    for v, col, dash in ((p["tp1"], LONG, ""), (p["tp2"], LONG, ""), (p["cancel"], AMBER, "10 8")):
        o.append(f'<line x1="{lx}" x2="{CX1}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{col}" stroke-width="2" stroke-opacity=".8"'
                 + (f' stroke-dasharray="{dash}"' if dash else "") + '/>')
    o.append(f'<line x1="{CX0}" x2="{CX1}" y1="{y(price):.1f}" y2="{y(price):.1f}" stroke="{TEXT}" stroke-width="1.5" '
             f'stroke-opacity=".45" stroke-dasharray="2 7" stroke-linecap="round"/>')

    # the plan, drawn like a trader's projection: straight legs, sharp corners, solid arrowhead.
    # Now -> entry zone -> TP1 -> shallow pullback -> TP2
    x0, room = x(n - 1) + step, CX1 - NOW_X
    yp, yz, y1, y2, yc = y(price), y((p["lo"] + p["hi"]) / 2), y(p["tp1"]), y(p["tp2"]), y(p["cancel"])
    xz, d = NOW_X + room * 0.21, 1 if y1 < yz else -1
    legs = [(x0, yp), (xz, yz), (NOW_X + room * 0.52, y1 + d * 5), (NOW_X + room * 0.67, y1 + (yz - y1) * 0.27),
            (NOW_X + room * 0.92, y2 + d * 3)]
    (ax, ay), (tx, ty_) = legs[-2], legs[-1]
    ang = math.atan2(ty_ - ay, tx - ax)
    head, half = 27, 10.5
    bx, by = tx - head * math.cos(ang), ty_ - head * math.sin(ang)   # the line stops at the arrowhead's base
    nx, ny = -math.sin(ang) * half, math.cos(ang) * half
    pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in legs[:-1] + [(bx + 4 * math.cos(ang), by + 4 * math.sin(ang))])

    # cancelled: straight through the zone to the cancel level
    xc = NOW_X + room * 0.62
    o.append(f'<line x1="{xz:.1f}" y1="{yz:.1f}" x2="{xc:.1f}" y2="{yc:.1f}" stroke="{AMBER}" stroke-width="3" '
             f'stroke-dasharray="9 7"/>'
             f'<circle cx="{xc:.1f}" cy="{yc:.1f}" r="16" fill="{INK}" stroke="{AMBER}" stroke-width="3"/>'
             f'<path d="M{xc - 5.5:.1f} {yc - 5.5:.1f}l11 11m0-11l-11 11" stroke="{AMBER}" stroke-width="3.2" stroke-linecap="round"/>')
    o.append(f'<polyline points="{pts}" fill="none" stroke="{accent}" stroke-width="4.5" stroke-linejoin="miter" '
             f'stroke-miterlimit="12"/>'
             f'<polygon points="{tx:.1f},{ty_:.1f} {bx + nx:.1f},{by + ny:.1f} {bx - nx:.1f},{by - ny:.1f}" fill="{accent}"/>'
             f'<circle cx="{x0:.1f}" cy="{yp:.1f}" r="5.5" fill="{TEXT}"/>')

    # price tags in the right gutter
    tags = [(y(p["tp1"]), "TP1", bot.k_fmt(p["tp1"]), "line", LONG), (y(p["tp2"]), "TP2", bot.k_fmt(p["tp2"]), "line", LONG),
            (yz, "Entry", bot.k_fmt(p["entry"]), "fill", accent), (yc, "Cancel", bot.k_fmt(p["cancel"]), "line", AMBER),
            (yp, "Now", bot.k_fmt(price), "now", TEXT)]
    placed = spread(tags, lambda s, t: 50, CY0 + 22, CY1 - 22)
    for ty, y0, name, val, kind, col in placed:
        if abs(ty - y0) > 3:
            o.append(f'<path d="M{CX1} {y0:.1f} L{CX1 + 12} {ty:.1f}" stroke="{col}" stroke-width="2" stroke-opacity=".6"/>')
        fill, ink = {"fill": (col, INK), "now": (TEXT, INK), "line": ("none", col)}[kind]
        if fill != "none":
            o.append(f'<rect x="{CX1 + 10}" y="{ty - 22:.1f}" width="{TAG_W}" height="44" rx="6" fill="{fill}"/>')
        o.append(f'<text x="{CX1 + 22}" y="{ty + 8:.1f}" class="tn" fill="{ink}">{name}</text>'
                 f'<text x="{CX1 + TAG_W - 3}" y="{ty + 10:.1f}" class="tv" fill="{ink}" text-anchor="end">{val}</text>')
    # axis prices where no tag sits
    for v in grid:
        if all(abs(y(v) - t[0]) > 40 for t in placed):
            o.append(f'<text x="{CX1 + TAG_W - 3}" y="{y(v) + 7:.1f}" class="ax" text-anchor="end">{v:,.0f}</text>')

    # EMA key
    kx = CX0
    o.append(f'<text x="{kx}" y="68" class="key" fill="{MUTED}">EMA</text>')
    kx += 58
    for _, name, col in EMAS:
        o.append(f'<line x1="{kx}" x2="{kx + 26}" y1="60" y2="60" stroke="{col}" stroke-width="4" stroke-linecap="round"/>'
                 f'<text x="{kx + 36}" y="68" class="key" fill="{TEXT}">{name}</text>')
        kx += 36 + 13 * len(name) + 28
    o.append('</svg>')
    return "".join(o)


def build_html(data, a, now, session=None):
    p, short = a["primary"], a["direction"] == "SHORT"
    accent = SHORT if short else LONG
    zone = bot.zone_fmt(p["lo"], p["hi"], " – ")
    entry = ("Entry", zone, "entry")
    tp1, tp2 = ("TP1", bot.k_fmt(p["tp1"]), "tp"), ("TP2", bot.k_fmt(p["tp2"]), "tp")
    cancel = ("Cancel", bot.k_fmt(p["cancel"]), "cancel")
    ladder = [cancel, entry, tp1, tp2] if short else [tp2, tp1, entry, cancel]  # same order as on the chart
    rows = "".join(f'<div class="row {k}"><span>{n}</span><b>{v}</b></div>' for n, v, k in ladder)
    side = "above" if short else "below"
    steps = [f"{'Rebound' if short else 'Pullback'} into the zone", f"{'Bearish' if short else 'Bullish'} rejection candle",
             "M15, M30 and H1 agree"]
    steps = "".join(f'<li><i>{k}</i>{html.escape(s)}</li>' for k, s in enumerate(steps, 1))
    faces = ""
    for fam, wt, fn in FONTS:
        with open(os.path.join(FONT_DIR, fn), "rb") as f:
            faces += (f"@font-face{{font-family:'{fam}';font-weight:{wt};"
                      f"src:url(data:font/ttf;base64,{base64.b64encode(f.read()).decode()})}}")
    meta = f"{now:%d %b %Y}"
    sess = f'<em>{html.escape(session.title().replace("Us ", "US "))}</em>' if session else ""
    return f"""<!doctype html><meta charset="utf-8"><style>{faces}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{width:{W}px;height:{H}px;overflow:hidden;background:{INK};color:{TEXT};font-family:Barlow;font-weight:500;
 position:relative;-webkit-font-smoothing:antialiased}}
.chart{{position:absolute;inset:0}}
text{{font-family:Barlow}}
.ax{{font-size:21px;font-weight:500;fill:{MUTED}}}
.key{{font-size:23px;font-weight:600}}
.tn{{font-size:23px;font-weight:600}} .tv{{font-size:30px;font-weight:700}}
.rail{{position:absolute;left:0;top:0;width:460px;height:{H}px;padding:48px 0 0 52px;
 background:radial-gradient(520px 420px at 90px 250px,{accent}24,transparent 72%),#10141b}}
.sym{{display:flex;align-items:center;gap:16px;font-size:36px;font-weight:700;letter-spacing:-.2px}}
.meta{{margin-top:10px;font-size:25px;color:{MUTED};display:flex;gap:14px}} .meta em{{font-style:normal;color:{TEXT}}}
.bias{{font:800 {160 if short else 190}px/152px 'Barlow Condensed';color:{accent};margin:44px 0 0 {-6 if short else -8}px;
 letter-spacing:-2px;white-space:nowrap}}
.act{{font-size:32px;font-weight:600;line-height:1.22;margin-top:20px;white-space:nowrap}}
.lad{{margin:34px 0 0 -20px;width:396px}}
.row{{display:flex;justify-content:space-between;align-items:center;height:66px;padding:0 20px;
 font-size:28px;color:{MUTED}}}
.row b{{font-size:42px;font-weight:700;color:{TEXT};letter-spacing:-.4px}}
.row+.row{{border-top:1px solid #ffffff12}}
.entry{{background:{accent};border-radius:8px;color:{INK};border-top:0!important;height:76px;font-weight:600}}
.entry b{{color:{INK}}} .entry+.row{{border-top:0}} .tp b{{color:{LONG}}} .cancel b{{color:{AMBER}}}
.note{{position:absolute;left:52px;bottom:44px;font-size:24px;line-height:1.3;color:{MUTED}}}
ol{{position:absolute;left:{CX0}px;right:50px;bottom:54px;white-space:nowrap;display:flex;justify-content:space-between;list-style:none;
 font-size:27px;font-weight:600}}
li{{display:flex;align-items:center;gap:14px}}
li i{{font-style:normal;font-weight:700;font-size:24px;width:40px;height:40px;border-radius:50%;display:grid;place-items:center;
 color:{accent};border:2.5px solid {accent}}}
</style><body>
<div class="rail"><div class="sym">{BTC_LOGO.format(s=54)}BTC/USDT</div>
<div class="meta"><span>{meta}</span><span>M15</span>{sess}</div>
<div class="bias">{a['direction']}</div>
<div class="act">{'Sell the rebound' if short else 'Buy the pullback'},<br>don't chase the move</div>
<div class="lad">{rows}</div>
<div class="note">Cancelled if an H1 candle<br>closes {side} {bot.k_fmt(p['cancel'])}</div></div>
{chart_svg(data, a)}
<ol>{steps}</ol></body>"""


def render(html_text, path):
    """Screenshot the card with headless Chrome (preinstalled on GitHub's Ubuntu runners)."""
    chrome = os.environ.get("CHROME_BIN") or next((c for c in map(shutil.which, CHROME) if c), None)
    if not chrome:
        raise RuntimeError("no Chrome/Chromium found")
    from PIL import Image  # installed with matplotlib
    with tempfile.TemporaryDirectory() as tmp:
        page, shot = os.path.join(tmp, "card.html"), os.path.join(tmp, "shot.png")
        with open(page, "w", encoding="utf-8") as f:
            f.write(html_text)
        # The window is taller than the card because new headless Chrome subtracts its toolbar.
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        f"--force-device-scale-factor={SCALE}", f"--window-size={W},{H + 200}",
                        f"--user-data-dir={tmp}/profile", "--virtual-time-budget=2000",
                        f"--screenshot={shot}", f"file://{page}"],
                       check=True, timeout=60, capture_output=True)
        with Image.open(shot) as im:
            im.convert("RGB").crop((0, 0, round(W * SCALE), round(H * SCALE))).save(path, optimize=True)
    return path


def draw(data, a, now, path, session=None):
    return render(build_html(data, a, now, session), path)
