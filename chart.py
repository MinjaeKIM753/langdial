"""Draw chart.svg from results/. python chart.py"""
from analyze import SMALL, boot, load, table

BG, INK, DIM, LINE, UP, DOWN, FLAT = "#0e0f12", "#ecece8", "#9a9a94", "#2b2e35", "#bee65a", "#e86252", "#77777a"
NAMES = [("types", "types, list[int]"), ("angle", "types, list<int>"), ("needs", "effects"), ("contracts", "contracts"), ("errors", "detailed errors")]
MODELS = ["gpt-6-luna", "claude-haiku-5-5"]
W, LEFT, PANEL, GAP, TOP, ROW, LO, HI = 1200, 230, 440, 50, 170, 58, -60, 30

rows = [r for r in load() if r["task"] not in SMALL]
H = TOP + ROW * len(NAMES) + 70
out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Inter,Segoe UI,Helvetica,Arial,sans-serif" fill="{INK}">',
       f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>',
       '<text x="36" y="52" font-size="27" font-weight="700">Only one clear effect: types made gpt-6-luna worse</text>',
       f'<text x="36" y="84" font-size="18" fill="{DIM}">Change in pass rate against the same language without the feature, in points. Lines are 95% intervals.</text>']
for k, model in enumerate(MODELS):
    rs, x0 = [r for r in rows if r["model"] == model], LEFT + k * (PANEL + GAP)
    t = table(rs)
    x = lambda v: x0 + (v - LO) / (HI - LO) * PANEL
    out.append(f'<text x="{x0}" y="{TOP - 34}" font-size="20" font-weight="700">{model}</text>'
               f'<text x="{x0 + PANEL}" y="{TOP - 34}" font-size="17" fill="{DIM}" text-anchor="end">{t["base"]["pass"]:.0%} pass without any feature</text>')
    bottom = TOP + ROW * len(NAMES)
    for v in (-60, -40, -20, 0, 20):
        out.append(f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{TOP - 14}" y2="{bottom}" stroke="{DIM if v == 0 else LINE}" stroke-width="{2 if v == 0 else 1}"/>'
                   f'<text x="{x(v):.1f}" y="{bottom + 28}" font-size="16" fill="{DIM}" text-anchor="middle">{v:+d}</text>'.replace("+0<", "0<"))
    for i, (c, name) in enumerate(NAMES):
        y = TOP + ROW * i + ROW / 2 - 8
        if k == 0:
            out.append(f'<text x="36" y="{y + 6}" font-size="19">{name.replace("<", "&lt;").replace(">", "&gt;")}</text>')
        d = 100 * (t[c]["pass"] - t["base"]["pass"])
        a, b = (100 * v for v in boot(rs, c, lambda r: r["passed"], False))
        color = DOWN if b < 0 else UP if a > 0 else FLAT
        out.append(f'<line x1="{x(a):.1f}" x2="{x(b):.1f}" y1="{y}" y2="{y}" stroke="{color}" stroke-width="3" stroke-linecap="round"/>'
                   f'<circle cx="{x(d):.1f}" cy="{y}" r="8" fill="{color}" stroke="{BG}" stroke-width="2"/>'
                   f'<text x="{x(d):.1f}" y="{y - 14}" font-size="17" font-weight="700" text-anchor="middle">{d:+.0f}</text>'.replace(">+0<", ">0<").replace(">-0<", ">0<"))
open("chart.svg", "w").write("\n".join(out) + "\n</svg>\n")
