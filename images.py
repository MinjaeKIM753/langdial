"""Draw the README images from results/. Needs Node with Playwright, and the Inter and JetBrains Mono fonts.

python images.py
"""
import json
import subprocess

from analyze import SMALL, boot, load, price, table

RED, LIME, AMB, GRAY = "#e86252", "#bee65a", "#ebb95f", "#9a9a94"
CSS = """*{box-sizing:border-box;margin:0}body{width:1280px;background:#0e0f12;color:#ecece8;font-family:Inter,sans-serif;padding:40px 44px}
h1{font-size:40px;letter-spacing:-.8px;line-height:1.2}.s{font-size:27px;color:#b9b9b3;margin-top:8px;line-height:1.35}
.m{font-family:"JetBrains Mono",monospace}.k{background:#1b1d22;border-radius:12px}.row{display:flex;align-items:center}
.n{font-size:25px;color:#9a9a94;margin-top:22px;line-height:1.4}b{font-weight:700}.a{color:#ebb95f}.r{color:#e86252}.l{color:#bee65a}"""
CONDS = [("base", "no feature"), ("types", "types"), ("needs", "effects"), ("contracts", "contracts"), ("errors", "detailed errors")]
BIG = ["gpt-6.3-astra", "claude-opus-5-6", "gemini-4-carbon", "gemini-4-hydrogen", "claude-haiku-5-5", "gpt-6-luna"]
RUNS = [r for r in load() if r["cond"] != "angle"]

SHOT = """
const {chromium} = require('playwright'), docs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
(async () => {
  const b = await chromium.launch(), p = await b.newPage({viewport: {width: 1280, height: 200}, deviceScaleFactor: 1.5});
  for (const [name, html] of Object.entries(docs)) {
    await p.setContent(html);
    const wide = await p.evaluate(() => [...document.querySelectorAll('div')].filter(e => e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > 1240).map(e => e.textContent.slice(0, 40)));
    if (wide.length) console.log(name, 'too wide:', wide.slice(0, 4));
    await p.screenshot({path: `images/${name}.png`, fullPage: true});
  }
  await b.close();
})()"""


def sign(v):
    return f"{v:+.0f}".replace("-", "−") if abs(v) >= .5 else "0"


def switches():
    rows = [
        ("no feature", "A wrong call just runs.", 'pay("7", "ten")', GRAY, "no error", 'wrong result: “paid ten”'),
        ("types", "Every value has a kind.", 'fn pay(id<b class="a">: str</b>, amount<b class="a">: int</b>)<br>pay("7", "ten")', RED, "stopped before it runs", "needs a number, got text"),
        ("effects", "Using files, network or clock must be declared.", 'fn mail(to, text) {<br>&nbsp; http_post(to, text); }', RED, "stopped before it runs", '<b class="a m">needs net</b> is missing'),
        ("contracts", "Each function states its conditions.", 'fn pay(id, amount) <b class="a">requires<br>&nbsp; amount &gt; 0</b><br>pay("7", -500)', RED, "stopped while it runs", "−500 is not above 0"),
        ("detailed errors", "Same code, better message.", "fn total(xs) {<br>&nbsp; return xs[0; }", AMB, "the error says how to fix it", """expected “]”, got “;”<br>fix: put ']' before this"""),
    ]
    out = "<h1>What each switch does</h1><div class='s'>One typical mistake per row, and what the language does about it</div>"
    for name, what, code, color, head, detail in rows:
        out += (f'<div class="row" style="gap:16px;margin-top:20px"><div style="width:290px;flex:none"><div style="font-size:33px;font-weight:700">{name}</div>'
                f'<div style="font-size:25px;color:#b9b9b3;line-height:1.3;margin-top:4px">{what}</div></div>'
                f'<div class="k m" style="width:440px;flex:none;padding:18px 18px;font-size:24px;line-height:1.4;white-space:nowrap">{code}</div>'
                f'<div style="font-size:38px;color:#77777a">→</div><div class="k" style="flex:1;padding:16px 20px;border-left:8px solid {color}">'
                f'<div style="font-size:26px;font-weight:700;color:{color}">{head}</div><div style="font-size:25px;line-height:1.35;margin-top:4px">{detail}</div></div></div>')
    return out


def grid(title, sub, models, rows, kind, note, left="no feature"):
    """kind "pass": share solved. kind "cost": change of cost against no feature."""
    cell = "width:164px;flex:none;height:88px;border-radius:10px;display:flex;flex-direction:column;align-items:center;justify-content:center"
    head = "".join(f'<div style="width:164px;flex:none;text-align:center;font-size:24px;line-height:1.15;color:#b9b9b3">{left if c == "base" else n}</div>' for c, n in CONDS)
    out = f'<h1>{title}</h1><div class="s">{sub}</div><div class="row" style="gap:10px;margin-top:26px"><div style="width:318px;flex:none"></div>{head}</div>'
    for model in models:
        rs = [r for r in rows if r["model"] == model]
        t = table(rs)
        out += f'<div class="row" style="gap:10px;margin-top:10px"><div style="width:318px;flex:none;font-size:29px">{model}</div>'
        for c, _ in CONDS:
            if c == "base":
                v = f"{t[c]['pass']:.0%}" if kind == "pass" else f"{100 * t[c]['cost']:.{1 if t[c]['cost'] > .01 else 2}f}¢"
                out += f'<div style="{cell};background:#2b2e35"><b style="font-size:33px">{v}</b></div>'
                continue
            lo, hi = boot(rs, c, (lambda r: r["passed"]) if kind == "pass" else price, kind == "cost")
            clear = lo > 0 or hi < 0
            good = (lo > 0) == (kind == "pass")
            bg, ink = (LIME if good else RED, "#0e0f12") if clear else ("#1b1d22", "#ecece8")
            d = t[c]["pass"] if kind == "pass" else t[c]["cost"] / t["base"]["cost"] - 1
            big = f"{d:.0%}" if kind == "pass" else sign(100 * d) + "%"
            # a bound just above or below 0 is shown with a decimal, so that it does not read as 0
            lo, hi = (f"{100 * v:+.1f}".replace("-", "−") if clear and abs(100 * v) < .5 else sign(100 * v) for v in (lo, hi))
            small = "" if kind == "pass" and lo == hi == "0" else f"{lo} to {hi}"
            out += (f'<div style="{cell};background:{bg};color:{ink}"><b style="font-size:33px;line-height:1.1">{big}</b>'
                    f'<span style="font-size:22px;color:{ink if clear else GRAY}">{small}</span></div>')
        out += "</div>"
    return out + f'<div class="n">{note}</div>'


def legend(*items):
    return "".join(f'<span style="display:inline-block;width:24px;height:24px;border-radius:5px;background:{c};vertical-align:-3px;margin-right:10px"></span>{t} &nbsp; &nbsp; ' for c, t in items)


def related():
    rows = [("langdial", "types, effects, contracts, error detail", "writes 20 small programs and makes 10 changes, in a language made for the test"),
            ("Type-Error Ablation", "error detail, for type errors", "repairs programs with one planted type error"),
            ("Evil Martians", "types", "works on real JavaScript, TypeScript and Ruby repositories"),
            ("ETAS", "effect types, as a new language", "no comparison of how well agents write code")]
    out = "<h1>How it differs from earlier work</h1>"
    out += '<div class="row" style="margin-top:24px;padding-left:22px;font-size:25px;color:#9a9a94"><div style="width:320px">study</div><div style="width:380px">what it looks at</div><div>what the AI does</div></div>'
    for name, what, task in rows:
        out += (f'<div class="row k" style="margin-top:12px;padding:20px 22px;border:3px solid {AMB if name == "langdial" else "#1b1d22"}"><div style="width:320px;flex:none;font-size:30px;font-weight:700">{name}</div>'
                f'<div style="width:350px;flex:none;font-size:27px;line-height:1.35;margin-right:30px">{what}</div><div style="font-size:27px;line-height:1.35;color:#b9b9b3">{task}</div></div>')
    return out


def main():
    shop, small = [r for r in RUNS if r["task"] not in SMALL], [r for r in RUNS if r["task"] in SMALL]
    how = "Small numbers: 95% interval of the change against no feature"
    pages = {
        "switches": switches(),
        "solved": grid("Tasks solved", "10 changes to a shop program of about 50 functions, checked with hidden tests", BIG, shop, "pass",
                       legend((RED, "clearly worse"), (LIME, "clearly better"), ("#1b1d22", "may be chance")) + "<br>" + how + ", in points."),
        "cost": grid("Cost per run", "Change against the same language with no feature", BIG, shop, "cost",
                     legend((RED, "clearly more expensive"), (LIME, "clearly cheaper"), ("#1b1d22", "may be chance")) + "<br>" + how + ". Input at full price, no cache discount.", "no feature, cents"),
        "small-solved": grid("20 small programs: solved", "Parsers, a spreadsheet, a template engine, a small virtual machine and more", BIG[4:], small, "pass", how + ", in points."),
        "small-cost": grid("20 small programs: cost per run", "Change against the same language with no feature", BIG[4:], small, "cost",
                           legend((RED, "clearly more expensive"), (LIME, "clearly cheaper"), ("#1b1d22", "may be chance")), "no feature, cents"),
        "related": related(),
    }
    docs = {k: f"<meta charset=utf-8><style>{CSS}</style>{v}" for k, v in pages.items()}
    subprocess.run(["node", "-e", SHOT], input=json.dumps(docs), text=True, check=True)


if __name__ == "__main__":
    main()
