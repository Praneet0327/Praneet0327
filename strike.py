#!/usr/bin/env python3
"""Contribution Strike: turns a GitHub contribution graph into an animated SVG
where a turret locks on and destroys every active day.

Usage:
  python strike.py <github-username> <output.svg>
  python strike.py --html contributions.html <output.svg>   (offline)
"""
import math, re, sys, urllib.request, datetime

# ---------------------------------------------------------------- data
def fetch_html(user):
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions",
                                 headers={"User-Agent": "contribution-strike"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8")


def parse(html):
    cells = []
    for td in re.findall(r"<td[^>]*data-date[^>]*>", html):
        date = re.search(r'data-date="([\d-]+)"', td).group(1)
        lvl = int(re.search(r'data-level="(\d)"', td).group(1))
        m = re.search(r'contribution-day-component-(\d+)-(\d+)', td)
        if not m:
            continue
        cells.append(dict(date=date, level=lvl, day=int(m.group(1)), week=int(m.group(2))))
    total = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    total = int(total.group(1).replace(",", "")) if total else None
    return cells, total


# ---------------------------------------------------------------- style
BG, PANEL, OLIVE, OLIVE_D = "#0a0d08", "#10150c", "#6b7a3a", "#2e3519"
AMBER, KHAKI, DIM, GREEN = "#ffb000", "#d8d2b4", "#8a8f72", "#7cff6b"
EMPTY = "#161c10"
LEVELS = {1: "#2f6b2a", 2: "#3f9a36", 3: "#5ccc4c", 4: "#7cff6b"}
MONO = "'JetBrains Mono','Fira Code',Consolas,'DejaVu Sans Mono',monospace"

W, H = 1200, 330
CELL, GAP = 14, 4
STEP = CELL + GAP
GX, GY = 125, 78                 # grid origin
RAIL_Y = 292                     # rail line
PIVOT_Y = 270                    # turret pivot (barrel base)
BARREL = 34

T_MOVE, T_LOCK, T_FIRE, T_BOOM = 0.55, 0.30, 0.12, 0.45
T_TGT = T_MOVE + T_LOCK + T_FIRE + T_BOOM
T_END = 2.6                      # pause after the last kill before the grid resets


def fmt(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


class Timeline:
    """Every animation shares one cycle length, so the whole scene loops in sync."""
    def __init__(self, total):
        self.L = total

    def kt(self, ts):
        return ";".join(fmt(min(max(t / self.L, 0), 1)) for t in ts)

    def anim(self, attr, ts, vals, extra=""):
        return (f'<animate attributeName="{attr}" dur="{fmt(self.L)}s" repeatCount="indefinite" '
                f'keyTimes="{self.kt(ts)}" values="{";".join(map(str, vals))}" {extra}/>')

    def anim_tf(self, typ, ts, vals):
        return (f'<animateTransform attributeName="transform" type="{typ}" dur="{fmt(self.L)}s" '
                f'repeatCount="indefinite" keyTimes="{self.kt(ts)}" values="{";".join(vals)}"/>')


def build(cells, total):
    weeks = max(c["week"] for c in cells) + 1
    targets = sorted([c for c in cells if c["level"] > 0], key=lambda c: (c["week"], c["day"]))
    n = len(targets)
    L = max(n * T_TGT + T_END, 4.0)
    tl = Timeline(L)

    def cxy(c):
        return GX + c["week"] * STEP + CELL / 2, GY + c["day"] * STEP + CELL / 2

    out = []

    # ---- frame, title bar
    out.append(f'<rect width="{W}" height="{H}" rx="6" fill="{BG}"/>')
    out.append(f'<rect width="{W}" height="{H}" rx="6" fill="url(#grid)"/>')
    out.append(f'<rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="6" fill="none" stroke="{OLIVE}" stroke-width="1.5"/>')
    out.append(f'<text x="30" y="36" font-family="{MONO}" font-weight="700" font-size="14" fill="{AMBER}" letter-spacing="4">CONTRIBUTION STRIKE</text>')
    sub = f"{n} TARGETS" + (f" · {total} CONTRIBUTIONS" if total is not None else "") + " · LAST 12 MONTHS"
    out.append(f'<text x="300" y="36" font-family="{MONO}" font-size="12" fill="{DIM}" letter-spacing="2">{sub}</text>')

    # month labels
    seen = set()
    for c in cells:
        if c["day"] == 0:
            d = datetime.date.fromisoformat(c["date"])
            key = (d.year, d.month)
            if d.day <= 7 and key not in seen:
                seen.add(key)
                out.append(f'<text x="{GX + c["week"]*STEP}" y="{GY-10}" font-family="{MONO}" font-size="10.5" fill="{DIM}">{d.strftime("%b").upper()}</text>')
    for i, lab in [(1, "MON"), (3, "WED"), (5, "FRI")]:
        out.append(f'<text x="{GX-12}" y="{GY + i*STEP + 11}" text-anchor="end" font-family="{MONO}" font-size="10" fill="{DIM}">{lab}</text>')

    # ---- grid cells
    for c in cells:
        x, y = GX + c["week"] * STEP, GY + c["day"] * STEP
        if c["level"] == 0:
            out.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{EMPTY}"/>')

    # ---- rail
    rail_x0, rail_x1 = GX - 20, GX + weeks * STEP + 20
    out.append(f'<line x1="{rail_x0}" y1="{RAIL_Y}" x2="{rail_x1}" y2="{RAIL_Y}" stroke="{OLIVE}" stroke-width="2"/>')
    for x in range(int(rail_x0), int(rail_x1), 24):
        out.append(f'<line x1="{x}" y1="{RAIL_Y+3}" x2="{x+10}" y2="{RAIL_Y+3}" stroke="{OLIVE_D}" stroke-width="3"/>')

    if n == 0:
        out.append(f'<text x="{W/2}" y="{GY+70}" text-anchor="middle" font-family="{MONO}" font-size="16" fill="{AMBER}" letter-spacing="4">NO HOSTILES DETECTED</text>')
        return wrap(out, L)

    # ---- per-target timings + turret path
    park_x = rail_x0 + 30
    tx_list, ang_list, ts_list = [park_x], [0], [0]
    events = []
    for i, c in enumerate(targets):
        t0 = i * T_TGT
        cx, cy = cxy(c)
        side = -1 if (i % 2 == 0) else 1
        px = min(max(cx + side * 70, rail_x0 + 20), rail_x1 - 20)
        ang = math.degrees(math.atan2(cx - px, PIVOT_Y - cy))
        t_arr = t0 + T_MOVE
        t_fire = t_arr + T_LOCK
        t_hit = t_fire + T_FIRE
        events.append(dict(c=c, cx=cx, cy=cy, px=px, ang=ang, t0=t0, t_arr=t_arr, t_fire=t_fire, t_hit=t_hit))
        tx_list += [px, px]
        ang_list += [ang, ang]
        ts_list += [t_arr, t0 + T_TGT]
    tx_list += [park_x, park_x]
    ang_list += [0, 0]
    ts_list += [n * T_TGT + 0.8, L]

    # ---- targets (cells that get destroyed)
    for e in events:
        c = e["c"]
        x, y = GX + c["week"] * STEP, GY + c["day"] * STEP
        col = LEVELS[c["level"]]
        th = e["t_hit"]
        out.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{col}">'
                   + tl.anim("fill", [0, th - 0.01, th, th + 0.12, th + 0.5, L - 0.25, L],
                             [col, col, "#ffffff", AMBER, "#2a1608", "#2a1608", col])
                   + '</rect>')
        # ember glow left on destroyed cell
        out.append(f'<rect x="{x+3}" y="{y+3}" width="{CELL-6}" height="{CELL-6}" rx="1" fill="#ff5a1f" opacity="0">'
                   + tl.anim("opacity", [0, th + 0.3, th + 0.6, th + 1.6, L], [0, 0, 0.55, 0.12, 0])
                   + '</rect>')

    # ---- explosions + debris
    for i, e in enumerate(events):
        th, cx, cy = e["t_hit"], e["cx"], e["cy"]
        ts = [0, th - 0.001, th, th + T_BOOM, L]
        out.append(f'<circle cx="{cx}" cy="{cy}" r="0" fill="none" stroke="{AMBER}" stroke-width="2.5" filter="url(#glow)">'
                   + tl.anim("r", ts, [0, 0, 3, 24, 24]) + tl.anim("opacity", ts, [0, 0, 1, 0, 0]) + '</circle>')
        out.append(f'<circle cx="{cx}" cy="{cy}" r="0" fill="#fff3c4">'
                   + tl.anim("r", [0, th - 0.001, th, th + 0.18, L], [0, 0, 9, 0, 0]) + '</circle>')
        for k in range(7):
            a = (k / 7) * 2 * math.pi + i
            d = 18 + (k * 7 % 11)
            dx, dy = d * math.cos(a), d * math.sin(a)
            out.append(f'<rect x="{cx-1.5:.1f}" y="{cy-1.5:.1f}" width="3" height="3" fill="{AMBER if k%2 else KHAKI}" opacity="0">'
                       + tl.anim("opacity", [0, th - 0.001, th, th + 0.4, L], [0, 0, 1, 0, 0])
                       + tl.anim_tf("translate", [0, th, th + 0.4, L], ["0 0", "0 0", f"{dx:.1f} {dy:.1f}", f"{dx:.1f} {dy:.1f}"])
                       + '</rect>')

    # ---- reticle
    rts, rpos, rop = [0], [f"{events[0]['cx']} {events[0]['cy']}"], [0]
    for e in events:
        p = f"{e['cx']} {e['cy']}"
        rts += [e["t0"] + 0.15, e["t_hit"], e["t_hit"] + 0.05]
        rpos += [p, p, p]
        rop += [0, 1, 0]
    rts.append(L); rpos.append(rpos[-1]); rop.append(0)
    s = 13
    out.append(f'<g opacity="0">' + tl.anim("opacity", rts, rop) + tl.anim_tf("translate", rts, rpos) +
               f'<g stroke="{AMBER}" stroke-width="1.6" fill="none">'
               f'<path d="M{-s} {-s+5} V{-s} H{-s+5}"/><path d="M{s-5} {-s} H{s} V{-s+5}"/>'
               f'<path d="M{-s} {s-5} V{s} H{-s+5}"/><path d="M{s-5} {s} H{s} V{s-5}"/>'
               f'<line x1="0" y1="{-s-6}" x2="0" y2="{-s+2}"/><line x1="0" y1="{s-2}" x2="0" y2="{s+6}"/>'
               f'<line x1="{-s-6}" y1="0" x2="{-s+2}" y2="0"/><line x1="{s-2}" y1="0" x2="{s+6}" y2="0"/></g></g>')

    # ---- tracers + muzzle flash
    for e in events:
        a = math.radians(e["ang"])
        bx, by = e["px"] + BARREL * math.sin(a), PIVOT_Y - BARREL * math.cos(a)
        tf = e["t_fire"]
        out.append(f'<line x1="{bx:.1f}" y1="{by:.1f}" x2="{e["cx"]:.1f}" y2="{e["cy"]:.1f}" stroke="#fff3c4" stroke-width="2" filter="url(#glow)" opacity="0">'
                   + tl.anim("opacity", [0, tf - 0.001, tf, e["t_hit"] + 0.05, L], [0, 0, 1, 0, 0]) + '</line>')
        out.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="0" fill="{AMBER}" filter="url(#glow)">'
                   + tl.anim("r", [0, tf - 0.001, tf, tf + 0.14, L], [0, 0, 8, 0, 0]) + '</circle>')

    # ---- turret
    tpos = [f"{fmt(x)} 0" for x in tx_list]
    out.append('<g>' + tl.anim_tf("translate", ts_list, tpos) +
               f'<g transform="translate(0 {PIVOT_Y})">'
               # barrel (rotates)
               f'<g>' + tl.anim_tf("rotate", ts_list, [f"{fmt(a)} 0 0" for a in ang_list]) +
               f'<rect x="-3" y="{-BARREL}" width="6" height="{BARREL}" fill="{KHAKI}"/>'
               f'<rect x="-4.5" y="{-BARREL}" width="9" height="6" fill="{OLIVE}"/>'
               f'<rect x="-4" y="-14" width="8" height="10" fill="{OLIVE}"/></g>'
               # hull
               f'<path d="M-16 0 A16 14 0 0 1 16 0 Z" fill="{OLIVE}" stroke="{KHAKI}" stroke-width="1"/>'
               f'<rect x="-28" y="0" width="56" height="12" rx="2" fill="{OLIVE_D}" stroke="{OLIVE}" stroke-width="1"/>'
               f'<rect x="-30" y="12" width="60" height="9" rx="4.5" fill="#1b2010" stroke="{OLIVE}" stroke-width="1"/>'
               + "".join(f'<circle cx="{wx}" cy="16.5" r="2.6" fill="{OLIVE}"/>' for wx in range(-22, 23, 11)) +
               f'<circle cx="0" cy="-5" r="2" fill="{GREEN}"/>'
               '</g></g>')

    # ---- counter
    pad = len(str(n))
    for k in range(n + 1):
        t_on = 0 if k == 0 else events[k - 1]["t_hit"]
        t_off = L if k == n else events[k]["t_hit"]
        if k == n:
            ts, vals = [0, t_on - 0.001, t_on, L - 0.25, L], [0, 0, 1, 1, 0]
        elif k == 0:
            ts, vals = [0, t_off - 0.001, t_off, L - 0.25, L], [1, 1, 0, 0, 1]
        else:
            ts, vals = [0, t_on - 0.001, t_on, t_off - 0.001, t_off, L], [0, 0, 1, 1, 0, 0]
        col = GREEN if k == n else KHAKI
        out.append(f'<text x="{W-30}" y="36" text-anchor="end" font-family="{MONO}" font-weight="700" font-size="13" fill="{col}" letter-spacing="2" opacity="{1 if k==0 else 0}">'
                   f'NEUTRALIZED {str(k).zfill(pad)}/{n}' + tl.anim("opacity", ts, vals) + '</text>')
    t_done = events[-1]["t_hit"] + 0.4
    out.append(f'<text x="{W/2}" y="{GY + 7*STEP + 32}" text-anchor="middle" font-family="{MONO}" font-weight="700" font-size="13" fill="{GREEN}" letter-spacing="6" opacity="0">SECTOR CLEAR'
               + tl.anim("opacity", [0, t_done - 0.001, t_done, L - 0.3, L], [0, 0, 1, 1, 0]) + '</text>')
    return wrap(out, L)


def wrap(body, L):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<defs>
<pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M24 0 H0 V24" fill="none" stroke="{OLIVE}" stroke-width="0.6" opacity="0.08"/></pattern>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
{chr(10).join(body)}
</svg>"""


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--html":
        html = open(args[1], encoding="utf-8").read()
        out_path = args[2]
    else:
        html = fetch_html(args[0])
        out_path = args[1]
    cells, total = parse(html)
    if not cells:
        sys.exit("No contribution cells found; GitHub may have changed its markup.")
    open(out_path, "w").write(build(cells, total))
    print(f"wrote {out_path}: {sum(c['level']>0 for c in cells)} targets")
