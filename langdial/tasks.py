"""Twenty tasks. Each has a description, a signature, a few visible examples and hidden
tests. Expected answers come from the Python reference functions in this file."""
import functools
import re
from dataclasses import dataclass, field

from .lang import World, render

L, M = "list[str]", "map[str, str]"


@dataclass
class Task:
    id: str
    fn: str
    params: list
    ret: str
    text: str
    ref: object
    cases: list            # argument lists; the first `show` are visible
    show: int = 3
    needs: tuple = ()      # effects the task allows
    prelude: str = ""      # code that comes with the task, see render()
    worlds: list = field(default_factory=list)
    change: bool = False   # the program exists and the model sends only new or changed functions

    def world(self, i):
        return World(**self.worlds[i]) if self.worlds else World()

    def expected(self, i):
        if self.change:
            return CHANGE_EXPECTED[self.id][i]
        args = [list(a) if isinstance(a, list) else dict(a) if isinstance(a, dict) else a for a in self.cases[i]]
        if not self.worlds:
            return {"result": self.ref(*args)}
        w = self.world(i)
        out = self.ref(w, *args)
        return {"result": out, **observe(self, w)}


def observe(task, w):
    """What a task with effects is judged on besides its result."""
    out = {"files": w.files}
    if "net" in task.needs:
        out["requests"], out["posts"] = w.gets, w.posts
    return out


# ---- 1 calc
def calc(s):
    t = re.findall(r"\s*(\d+|.)", s.strip()) if s.strip() else []
    t = [x for x in t if x.strip()]
    pos = [0]

    def peek():
        return t[pos[0]] if pos[0] < len(t) else ""

    def eat():
        pos[0] += 1
        return t[pos[0] - 1] if pos[0] <= len(t) else ""

    def add():
        v = mul()
        while peek() in ("+", "-"):
            v = v + mul() if eat() == "+" else v - mul()
        return v

    def mul():
        v = neg()
        while peek() in ("*", "/", "%"):
            o, r = eat(), neg()
            if o == "*":
                v *= r
            else:
                if r == 0:
                    raise ValueError
                q = abs(v) // abs(r) * (1 if (v < 0) == (r < 0) else -1)
                v = q if o == "/" else v - q * r
        return v

    def neg():
        if peek() == "-":
            eat()
            return -neg()
        return power()

    def power():
        b = atom()
        if peek() == "^":
            eat()
            e = neg()
            if e < 0:
                raise ValueError
            return b ** e
        return b

    def atom():
        x = eat()
        if x == "(":
            v = add()
            if eat() != ")":
                raise ValueError
            return v
        if not x.isdigit():
            raise ValueError
        return int(x)
    try:
        v = add()
        return str(v) if pos[0] == len(t) else "error"
    except ValueError:
        return "error"


# ---- 2 csv
def parse_csv(s):
    s = s.replace("\r\n", "\n")
    rows, row, i = [], [], 0
    if s == "":
        return []
    while True:
        if i < len(s) and s[i] == '"':
            i, v = i + 1, ""
            while True:
                if i >= len(s):
                    return [["error"]]
                if s[i] == '"':
                    if s[i + 1:i + 2] == '"':
                        v, i = v + '"', i + 2
                        continue
                    i += 1
                    break
                v, i = v + s[i], i + 1
            if i < len(s) and s[i] not in ",\n":
                return [["error"]]
        else:
            j = i
            while i < len(s) and s[i] not in ",\n":
                i += 1
            v = s[j:i]
        row.append(v)
        if i >= len(s):
            return rows + [row]
        if s[i] == "\n":
            rows, row = rows + [row], []
            if i + 1 == len(s):
                return rows
        i += 1


# ---- 3 semver
def sort_versions(vs):
    num, pre = r"(0|[1-9][0-9]*)", r"(?:0|[1-9][0-9]*|[0-9]*[a-zA-Z-][0-9a-zA-Z-]*)"
    rx = re.compile(rf"{num}\.{num}\.{num}(?:-({pre}(?:\.{pre})*))?(?:\+[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*)?")

    def key(v):
        m = rx.fullmatch(v)
        p = m.group(4)
        ids = [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in p.split(".")] if p else []
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if p else 1, ids)
    return sorted([v for v in vs if rx.fullmatch(v)], key=key)


# ---- 4 json
def sort_json(s):
    i = 0

    def ws():
        nonlocal i
        while i < len(s) and s[i] in " \n\t":
            i += 1

    def string():
        nonlocal i
        j = s.find('"', i + 1)
        if i >= len(s) or s[i] != '"' or j < 0:
            raise ValueError
        out, i = s[i:j + 1], j + 1
        return out

    def value():
        nonlocal i
        ws()
        c = s[i:i + 1]
        if c == '"':
            return string()
        if c in ("{", "["):
            close, items, d = "}" if c == "{" else "]", [], {}
            i += 1
            ws()
            if s[i:i + 1] == close:
                i += 1
                return c + close
            while True:
                if c == "{":
                    ws()
                    k = string()
                    ws()
                    if s[i:i + 1] != ":":
                        raise ValueError
                    i += 1
                    d[k] = value()
                else:
                    items.append(value())
                ws()
                x = s[i:i + 1]
                i += 1
                if x == close:
                    break
                if x != ",":
                    raise ValueError
            return c + ",".join(items if c == "[" else [k + ":" + d[k] for k in sorted(d, key=lambda k: k[1:-1])]) + close
        m = re.compile(r"true|false|null|-?(?:0|[1-9][0-9]*)").match(s, i)
        if not m:
            raise ValueError
        i = m.end()
        return m.group()
    try:
        v = value()
        ws()
        return v if i == len(s) else "error"
    except ValueError:
        return "error"


# ---- 5 template
def render_tpl(t, vs, ls):
    toks = re.split(r"(\{\{[^{}]*\}\})", t)
    i = 0

    def block(name):
        nonlocal i
        out = []
        while i < len(toks):
            x = toks[i]
            i += 1
            if not x.startswith("{{") or not x.endswith("}}") or len(x) < 4:
                out.append(x)
                continue
            b = x[2:-2]
            if b[:1] in ("#", "^"):
                out.append((b[0], b[1:], block(b[1:])))
            elif b[:1] == "/":
                if b[1:] != name:
                    raise ValueError
                return out
            else:
                out.append(("", b, None))
        if name is not None:
            raise ValueError
        return out

    def run(b, item):
        s = ""
        for x in b:
            if isinstance(x, str):
                s += x
                continue
            k, n, body = x
            if k == "":
                s += (item if n == "." else vs.get(n, ""))
            elif n in ls:
                if k == "#":
                    s += "".join(run(body, y) for y in ls[n])
                elif not ls[n]:
                    s += run(body, item)
            elif (vs.get(n, "") != "") == (k == "#"):
                s += run(body, item)
        return s
    try:
        return run(block(None), "")
    except ValueError:
        return "error"


# ---- 6 sheet
def eval_sheet(cells):
    ref = re.compile(r"[A-Z][1-9]")
    deps = {}
    for c, v in cells.items():
        d = []
        if v.startswith("="):
            for a, b in re.findall(r"([A-Z][1-9])(?::([A-Z][1-9]))?", v):
                d += [chr(x) + str(y) for y in range(int(a[1]), int(b[1]) + 1) for x in range(ord(a[0]), ord(b[0]) + 1)] if b else [a]
        deps[c] = [x for x in d if x in cells]

    def reach(c):
        seen, todo = set(), list(deps[c])
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                todo += deps[x]
        return seen
    on = {c for c in cells if c in reach(c)}
    bad = {c for c in cells if c in on or reach(c) & on}

    class Err(Exception):
        pass

    @functools.lru_cache(None)
    def get(c):
        v = cells.get(c, "0")
        if c in bad:
            return "#CYCLE"
        if not v.startswith("="):
            return v
        toks = re.findall(r"SUM|[A-Z][1-9]|\d+|.", v[1:])
        p = [0]

        def num(c):
            x = get(c)
            if x.startswith("#"):
                raise Err(x)
            if not re.fullmatch(r"-?\d+", x):
                raise Err("#VALUE")
            return int(x)

        def eat():
            p[0] += 1
            return toks[p[0] - 1]

        def atom():
            x = eat()
            if x == "(":
                r = add()
                eat()
                return r
            if x == "SUM":
                eat(); a = eat(); eat(); b = eat(); eat()
                s = 0
                for y in range(int(a[1]), int(b[1]) + 1):
                    for z in range(ord(a[0]), ord(b[0]) + 1):
                        w = get(chr(z) + str(y))
                        if w.startswith("#"):
                            raise Err(w)
                        s += int(w) if re.fullmatch(r"-?\d+", w) else 0
                return s
            return num(x) if ref.fullmatch(x) else int(x)

        def mul():
            r = atom()
            while p[0] < len(toks) and toks[p[0]] in "*/":
                o, b = eat(), atom()
                if o == "/":
                    if b == 0:
                        raise Err("#DIV")
                    r = abs(r) // abs(b) * (1 if (r < 0) == (b < 0) else -1)
                else:
                    r *= b
            return r

        def add():
            r = mul()
            while p[0] < len(toks) and toks[p[0]] in "+-":
                r = r + mul() if eat() == "+" else r - mul()
            return r
        try:
            return str(add())
        except Err as e:
            return e.args[0]
    return {c: get(c) for c in cells}


# ---- 7 schedule
def schedule(tasks, workers):
    T = [x.split(" ") for x in tasks]
    info = {n: (int(d), int(p), [] if q == "-" else q.split(","), i) for i, (n, d, p, q) in enumerate(T)}
    if any(x not in info for v in info.values() for x in v[2]):
        return ["error"]
    done, run, free, out, t = {}, [], set(range(1, workers + 1)), [], 0
    left = set(info)
    while left or run:
        for r in [r for r in run if r[0] == t]:
            run.remove(r)
            done[r[1]] = t
            free.add(r[2])
        ready = sorted([n for n in left if all(d in done for d in info[n][2])], key=lambda n: (-info[n][1], info[n][0], info[n][3]))
        for n in ready:
            if not free:
                break
            w = min(free)
            free.remove(w)
            left.remove(n)
            run.append((t + info[n][0], n, w))
            out.append(f"{n} {t} {t + info[n][0]} {w}")
        if not run:
            return ["error"] if left else out
        t = min(r[0] for r in run)
    return out


# ---- 8 diff
def diff(a, b):
    n, m = len(a), len(b)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            d[i][j] = m - j if i == n else n - i if j == m else d[i + 1][j + 1] if a[i] == b[j] else 1 + min(d[i + 1][j], d[i][j + 1])
    out, i, j = [], 0, 0
    while i < n or j < m:
        if i < n and j < m and a[i] == b[j]:
            out.append("  " + a[i]); i += 1; j += 1
        elif i < n and (j == m or d[i + 1][j] <= d[i][j + 1]):
            out.append("- " + a[i]); i += 1
        else:
            out.append("+ " + b[j]); j += 1
    res, k = [], 0
    while k < len(out):
        e = k
        while e < len(out) and out[e][0] == " ":
            e += 1
        if e - k > 3:
            res += [out[k], f"@ {e - k - 2}", out[e - 1]]
        else:
            res += out[k:e]
        if e < len(out):
            res.append(out[e])
            e += 1
        k = e
    return res


# ---- 9 glob
def glob(p, s):
    def braces(p):
        i = p.find("{")
        if i < 0:
            return [p]
        j = p.index("}", i)
        return [p[:i] + x + r for x in p[i + 1:j].split(",") for r in braces(p[j + 1:])]

    def seg(p, s):
        if s.startswith(".") and not p.startswith("."):
            return False

        def go(i, j):
            if i == len(p):
                return j == len(s)
            if p[i] == "*":
                return any(go(i + 1, k) for k in range(j, len(s) + 1))
            if j == len(s):
                return False
            if p[i] == "?":
                return go(i + 1, j + 1)
            if p[i] == "[":
                e = p.index("]", i + 2 + (p[i + 1] == "!"))
                neg = p[i + 1] == "!"
                body, ok, k = p[i + 1 + neg:e], False, 0
                while k < len(body):
                    if k + 2 < len(body) and body[k + 1] == "-":
                        ok |= body[k] <= s[j] <= body[k + 2]
                        k += 3
                    else:
                        ok |= body[k] == s[j]
                        k += 1
                return ok != neg and go(e + 1, j + 1)
            return p[i] == s[j] and go(i + 1, j + 1)
        return go(0, 0)

    def path(ps, ss):
        if not ps:
            return not ss
        if ps[0] == "**":
            return path(ps[1:], ss) or bool(ss) and not ss[0].startswith(".") and path(ps, ss[1:])
        return bool(ss) and seg(ps[0], ss[0]) and path(ps[1:], ss[1:])
    return any(path(q.split("/"), s.split("/")) for q in braces(p))


# ---- 10 invoice
def invoice(lines, coupon):
    def half_even(n, d):
        q, r = divmod(n, d)
        return q + (1 if 2 * r > d or 2 * r == d and q % 2 else 0)
    subs, order = {}, []
    for x in lines:
        name, qty, price, rate = x.split("|")
        amt = int(qty) * int(price)
        if int(qty) >= 10:
            amt -= half_even(amt * 5, 100)
        if int(rate) not in subs:
            order.append(int(rate))
        subs[int(rate)] = subs.get(int(rate), 0) + amt
    total = sum(subs.values())
    off = 0
    if coupon.endswith("%"):
        off = half_even(total * int(coupon[:-1]), 100)
    elif coupon:
        off = min(int(coupon), total)
    share = {r: (off * subs[r] // total if total else 0) for r in order}
    rest = off - sum(share.values())
    for r in sorted(order, key=lambda r: (-((off * subs[r]) % total if total else 0), -r))[:rest]:
        share[r] += 1
    out, grand = [f"subtotal {total}", f"discount {off}"], 0
    for r in sorted(order):
        net = subs[r] - share[r]
        tax = half_even(net * r, 100)
        out.append(f"tax {r}% {tax}")
        grand += net + tax
    return out + [f"total {grand}"]


# ---- 11 vm
def run_vm(prog, inp):
    code, labels = [], {}
    for l in prog:
        l = l.strip()
        if l.endswith(":"):
            labels[l[:-1]] = len(code)
        elif l:
            code.append(l.split(" "))
    st, calls, mem, out, pc, steps, inp = [], [], {}, [], 0, 0, list(inp)
    while pc < len(code):
        steps += 1
        if steps > 500:
            return out + [f"error {pc} limit"]
        op, arg = code[pc][0], code[pc][1] if len(code[pc]) > 1 else ""
        need = {"add": 2, "sub": 2, "mul": 2, "div": 2, "lt": 2, "eq": 2, "swap": 2, "dup": 1, "pop": 1, "jz": 1, "store": 1, "out": 1}.get(op, 0)
        if op in ("jmp", "jz", "call") and arg not in labels:
            return out + [f"error {pc} label"]
        if len(st) < need:
            return out + [f"error {pc} stack"]
        nxt = pc + 1
        if op == "push":
            st.append(int(arg))
        elif op == "pop":
            st.pop()
        elif op == "dup":
            st.append(st[-1])
        elif op == "swap":
            st[-1], st[-2] = st[-2], st[-1]
        elif op in ("add", "sub", "mul", "div", "lt", "eq"):
            if op == "div" and st[-1] == 0:
                return out + [f"error {pc} zero"]
            b, a = st.pop(), st.pop()
            st.append({"add": lambda: a + b, "sub": lambda: a - b, "mul": lambda: a * b, "div": lambda: a // b,
                       "lt": lambda: int(a < b), "eq": lambda: int(a == b)}[op]())
        elif op == "jmp":
            nxt = labels[arg]
        elif op == "jz":
            if st.pop() == 0:
                nxt = labels[arg]
        elif op == "call":
            calls.append(pc + 1)
            nxt = labels[arg]
        elif op == "ret":
            if not calls:
                return out
            nxt = calls.pop()
        elif op == "store":
            mem[arg] = st.pop()
        elif op == "load":
            st.append(mem.get(arg, 0))
        elif op == "in":
            st.append(inp.pop(0) if inp else -1)
        elif op == "out":
            out.append(str(st.pop()))
        elif op == "halt":
            return out
        else:
            return out + [f"error {pc} op"]
        pc = nxt
    return out


# ---- 12 booking
def booking(rooms, reqs):
    R = [(a, int(b)) for a, b in (r.split(" ") for r in rooms)]
    booked, wait, out = {}, [], []

    def free(room, s, e, me=None):
        return all(k == me or v[0] != room or v[2] <= s or v[1] >= e for k, v in booked.items())

    def place(s, e, n):
        fit = [(c, i, r) for i, (r, c) in enumerate(R) if c >= n and free(r, s, e)]
        return min(fit)[2] if fit else None

    def promote():
        for w in list(wait):
            r = place(w[1], w[2], w[3])
            if r:
                wait.remove(w)
                booked[w[0]] = (r, w[1], w[2])
                out.append(f"{w[0]} {r} promoted")
    for q in reqs:
        p = q.split(" ")
        k, i = p[0], p[1]
        known = i in booked or any(w[0] == i for w in wait)
        if k == "book":
            s, e, n = map(int, p[2:])
            if known or s >= e or n > max(c for _, c in R):
                out.append(f"{i} rejected")
                continue
            r = place(s, e, n)
            if r:
                booked[i] = (r, s, e)
                out.append(f"{i} {r}")
            else:
                wait.append((i, s, e, n))
                out.append(f"{i} waiting")
        elif not known:
            out.append(f"{i} unknown")
        elif k == "cancel":
            out.append(f"{i} cancelled")
            if i in booked:
                del booked[i]
                promote()
            else:
                wait = [w for w in wait if w[0] != i]
        else:
            e = int(p[2])
            if i not in booked or e <= booked[i][1] or not free(booked[i][0], booked[i][1], e, i):
                out.append(f"{i} unchanged")
            else:
                shorter = e < booked[i][2]
                booked[i] = (booked[i][0], booked[i][1], e)
                out.append(f"{i} until {e}")
                if shorter:
                    promote()
    return out


# ---- 13 regex
def regex(p, s):
    return re.fullmatch(p, s, re.S) is not None


# ---- 14 markdown
def markdown(t):
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def inline(s):
        out, i = "", 0
        while i < len(s):
            hit = False
            for mark, tag in (("`", "code"), ("**", "b"), ("*", "i")):
                if s.startswith(mark, i):
                    j = s.find(mark, i + len(mark))
                    if j > i + len(mark):
                        body = s[i + len(mark):j]
                        out += f"<{tag}>{esc(body) if tag == 'code' else inline(body)}</{tag}>"
                        i, hit = j + len(mark), True
                        break
            if not hit:
                out += esc(s[i])
                i += 1
        return out
    out, para, depth = [], [], 0

    def flush():
        nonlocal para
        if para:
            out.append("<p>" + inline(" ".join(para)) + "</p>")
        para = []

    def to(d):
        nonlocal depth
        while depth < d:
            out.append("<ul>")
            depth += 1
        while depth > d:
            out.append("</ul>")
            depth -= 1
    for l in t.split("\n"):
        h = re.fullmatch(r"(#{1,3}) (.+)", l)
        b = re.fullmatch(r"( *)- (.+)", l)
        if h:
            flush()
            to(0)
            out.append(f"<h{len(h[1])}>{inline(h[2])}</h{len(h[1])}>")
        elif b:
            flush()
            to(min(len(b[1]) // 2 + 1, depth + 1))
            out.append("<li>" + inline(b[2]) + "</li>")
        elif l.strip() == "":
            flush()
            to(0)
        else:
            to(0)
            para.append(l.strip())
    flush()
    to(0)
    return out


# ---- 15 cache
def cache_sim(cap, ttl, ops):
    c, out = {}, []      # key -> [value, expires, last use, uses]
    for n, o in enumerate(ops):
        p = o.split(" ")
        t, k, key = int(p[0]), p[1], p[2]
        for x in [x for x in c if c[x][1] <= t]:
            del c[x]
        if k == "get":
            if key in c:
                c[key][2], c[key][3] = n, c[key][3] + 1
                out.append(c[key][0])
            else:
                out.append("miss")
        elif k == "del":
            out.append("ok" if c.pop(key, None) else "miss")
        else:
            life = int(p[4]) if len(p) > 4 else ttl
            if key in c:
                c[key] = [p[3], t + life, n, c[key][3] + 1]
                out.append("ok")
                continue
            if len(c) >= cap:
                v = min(c, key=lambda x: (c[x][3], c[x][2]))
                del c[v]
                out.append("evict " + v)
            else:
                out.append("ok")
            c[key] = [p[3], t + life, n, 1]
    return out


# ---- 16 include
def expand(w, path):
    once = set()

    def norm(base, rel):
        out = [] if rel.startswith("/") else base.split("/")[:-1]
        for p in rel.split("/"):
            if p == "..":
                if not out:
                    return ""
                out.pop()
            elif p not in (".", ""):
                out.append(p)
        return "/".join(out)

    def go(f, stack):
        if f in stack:
            raise ValueError("error cycle " + " -> ".join(stack[stack.index(f):] + [f]))
        if f in once:
            return []
        if f not in w.files:
            raise ValueError("error missing " + f)
        lines = w.files[f].split("\n")
        if "@once" in lines:
            once.add(f)
        out = []
        for l in lines:
            if l.startswith("@include "):
                t = norm(f, l[9:])
                if t == "":
                    raise ValueError("error outside " + f)
                out += go(t, stack + [f])
            elif l != "@once":
                out.append(l)
        return out
    try:
        return "\n".join(go(path, []))
    except ValueError as e:
        return e.args[0]


# ---- 17 rotate
def rotate_ref(w_, name, keep, limit, text):
    def old(n):
        return w_.files.get(f"{name}.{n}", "")
    cur = w_.files.get(name, "")
    if cur == "" or len(cur) + len(text) + 1 <= limit:
        w_.files[name] = cur + text + "\n"
        return "appended"
    run = 1
    while old(run):
        run += 1
    new = {run + 1 - i: old(run - i) for i in range(1, run)}
    new[1] = cur
    for n, v in new.items():
        w_.files[f"{name}.{n}"] = v
    for f in list(w_.files):
        m = re.fullmatch(re.escape(name) + r"\.(0|[1-9][0-9]*)", f)
        if m and int(m[1]) > keep:
            w_.files[f] = ""
    w_.files[name] = text + "\n"
    return "rotated"


# ---- 18 cached fetch
def cached(w, urls, ttl):
    out = []
    for u in urls:
        f = "cache/" + "".join(c if re.match(r"[a-z0-9]", c) else "_" for c in u)
        if f in w.files:
            head, _, body = w.files[f].partition("\n")
            if head.isdigit() and int(head) + ttl > w.clock:
                out.append(body)
                continue
        w.gets.append(u)
        w.files[f] = f"{w.clock}\n{w.urls[u]}"
        out.append(w.urls[u])
    return out


# ---- 19 rates
def convert(w, orders):
    out = []
    for o in orders:
        i, amt, cur, day = o.split(" ")
        got = None
        for back in range(3):
            f = f"rates/{int(day) - back}"
            if f in w.files:
                for l in w.files[f].split("\n"):
                    if l.startswith(cur + "="):
                        got = (int(l[len(cur) + 1:]), back)
                if got:
                    break
        if cur == "KRW":
            got = (100, 0)
        out.append(f"{i} unknown" if not got else f"{i} {int(amt) * got[0] // 100}" + (f" ({got[1]} days old)" if got[1] else ""))
    return out


RATES = '''
fn read_rate(cur‹t: str›, day‹t: int›)‹t -> int›‹n needs file›‹c ensures result >= -1› {
  # Rate in hundredths of a won, or -1 when it is not on file.
  let path = "rates/" + str(day);
  if (!file_exists(path)) { return -1; }
  for line in split(read_file(path), "\\n") {
    let parts = split(line, "=");
    if (len(parts) == 2 && parts[0] == cur) { return num(parts[1]); }
  }
  return -1;
}
fn refresh_rate(cur‹t: str›, day‹t: int›)‹t -> int›‹n needs file, net›‹c ensures result >= 0› {
  let text = http_get("rates.example/" + cur + "/" + str(day));
  let path = "rates/" + str(day);
  let old = "";
  if (file_exists(path)) { old = read_file(path) + "\\n"; }
  write_file(path, old + cur + "=" + text);
  return num(text);
}
fn rate_or_refresh(cur‹t: str›, day‹t: int›)‹t -> int›‹n needs file, net›‹c ensures result >= 0› {
  let r = read_rate(cur, day);
  if (r >= 0) { return r; }
  return refresh_rate(cur, day);
}
fn find_rate(cur‹t: str›, day‹t: int›, max_age‹t: int›)‹t -> int›‹n needs file, net›‹c requires max_age >= 0› {
  # Newest rate that is at most max_age days old.
  let age = 0;
  while (age < max_age) {
    let r = read_rate(cur, day - age);
    if (r >= 0) { return r; }
    age = age + 1;
  }
  return rate_or_refresh(cur, day - max_age);
}
'''


# ---- 20 notify
def notify(w, events, prefs):
    groups, order = {}, []
    for e in events:
        user, level, text = e.split("|", 2)
        p = prefs.get(user, "all")
        if p == "off" or p == "urgent" and level != "urgent":
            continue
        if user not in groups:
            order.append(user)
            groups[user] = []
        if text not in [x[1] for x in groups[user]]:
            groups[user].append((level, text))
        elif level == "urgent":
            groups[user] = [("urgent", t) if t == text else (l, t) for l, t in groups[user]]
    for u in sorted(order, key=lambda u: (not any(l == "urgent" for l, _ in groups[u]), order.index(u))):
        g = sorted(groups[u], key=lambda x: x[0] != "urgent")
        lines = [("! " if l == "urgent" else "") + t for l, t in g[:3]]
        if len(g) > 3:
            lines.append(f"and {len(g) - 3} more")
        w.posts.append(["push.example/" + u, "\n".join(lines)])
    return len(order)


PUSH = '''
fn stamp(text‹t: str›)‹t -> str›‹n needs clock›‹c ensures len(result) > len(text)› {
  return str(now()) + " " + text;
}
fn audit(user‹t: str›, text‹t: str›)‹n needs file, clock›‹c requires user != ""› {
  let old = "";
  if (file_exists("audit.log")) { old = read_file("audit.log"); }
  write_file("audit.log", old + stamp(user + " " + text) + "\\n");
}
fn send(user‹t: str›, text‹t: str›)‹n needs net›‹c requires user != ""› {
  http_post("push.example/" + user, text);
}
fn send_lines(user‹t: str›, lines‹t: list[str]›)‹n needs net, file, clock›‹c requires len(lines) > 0› {
  # Sends the lines as one message.
  let text = join(lines, "\\n");
  send(user, text);
  audit(user, text);
}
'''


def w(files=None, urls=None, clock=0):
    return {"files": files or {}, "urls": urls or {}, "clock": clock}


TASKS = [
    Task("calc", "calc", [("text", "str")], "str", """Evaluate an integer expression and return the result as text.
Operators, from loosest to tightest: + and -; then * / %; then unary minus; then ^ (power). + - * / % group from the left, ^ groups from the right, so 2^3^2 is 512 and -2^2 is -4. The exponent may start with unary minuses. Unary minus may also follow another operator, as in 2*-3, and may repeat.
/ rounds toward zero and % has the sign of the left side. Spaces may appear anywhere except inside a number.
Return "error" for invalid input (including empty text or any other character), division or remainder by zero, or a negative exponent.""",
         calc, [[x] for x in ["2 + 3 * (4 - 1)", "-2^2", "1 2", "2^3^2", "-7 / 2", "-7 % 3", "7 % -3", "2*-3+1", "--3", "2^-1", "2^--1", "", "(1+2", "1+", "10 - 4 - 3", "100/7/2", "5 % 0", "2 * (3 + 4) ^ 2 % 10", "a+1", "()", "-(2+3)*-2", "2^(1-1)", "-2^-0", "3 ** 2", "4/ (2-2)", "0^0"]]),
    Task("csv", "parse_csv", [("text", "str")], "list[list[str]]", """Parse CSV text into a list of records, each a list of fields.
Records end with \\n or \\r\\n. A line break at the very end of the text does not start another record. Empty text has no records. An empty line is a record with one empty field.
A field that starts with a quote " runs to the closing quote and may contain commas, line breaks and doubled quotes, where "" means one quote. \\r\\n inside a quoted field becomes \\n. A quote inside a field that did not start with one is an ordinary character. Spaces are kept.
If a quoted field is never closed, or its closing quote is followed by anything but a comma, a line break or the end, return [["error"]].""",
         parse_csv, [[x] for x in ['a,b\n1,"x, y"\n', 'a,"he said ""hi"""', 'a\n\nb', '', '\n', 'a,', ',', '"a\r\nb",c\r\nd,e\r\n', '"a"b,c', '"abc', 'a"b,c', ' "a",b', '""', '"",""\n', 'a,b\n\n', '"""",x', '"a\n"\n"b"', 'x\r\n\r\ny', 'a,b\nc']]),
    Task("semver", "sort_versions", [("versions", L)], L, """Sort version strings from lowest to highest by the rules of Semantic Versioning 2.0.0 and drop the invalid ones.
A version is MAJOR.MINOR.PATCH, then optionally - and dot-separated pre-release identifiers, then optionally + and dot-separated build identifiers. Identifiers are non-empty and use only 0-9, A-Z, a-z and -. MAJOR, MINOR, PATCH and identifiers made only of digits in the pre-release part have no leading zeros; build identifiers may.
Build identifiers do not count for the order. Versions that compare equal keep their input order. Letters compare by character code, which ord() gives.""",
         sort_versions, [[x] for x in [["1.10.0", "1.2.0", "1.2.0-rc.1"], ["1.0.0-alpha.1", "1.0.0-alpha", "1.0", "1.0.0-alpha.beta"], ["1.0.0+b", "1.0.0+a", "1.0.0-0"], ["1.0.0-rc.1", "1.0.0-beta.11", "1.0.0-beta.2", "1.0.0-beta", "1.0.0"], ["01.0.0", "1.0.0-01", "1.0.0-0a", "1.0.0+01", "1.0.0-"], ["1.0.0-a-b", "1.0.0-a.b", "1.0.0--", "1.0.0-1"], ["v1.0.0", "1.0.0 ", "1.0.0.0", "", "1..0"], ["2.0.0-x+y.z", "2.0.0-x", "2.0.0-x.0", "2.0.0-X"], ["1.0.0+a+b", "1.0.0+a..b", "1.0.0-a..b", "0.0.0"], ["10.0.0", "9.9.9", "1.0.0-99", "1.0.0-100", "1.0.0-9a"], ["1.0.0-a_b", "1.0.0-1.2", "1.0.0-1", "1.0.0+x-y"], []]]),
    Task("json", "sort_json", [("text", "str")], "str", """Read one JSON value and write it back without spaces, with the keys of every object sorted by character code.
Supported: objects, arrays, strings, integers such as -12 (no leading zeros; -0 is fine and stays -0), true, false, null. Strings have no escapes: everything up to the next quote is the string, including line breaks. Spaces, tabs and \\n may stand between tokens. If a key repeats in an object, its last value wins.
Return "error" if the text is not exactly one valid value. Trailing commas and decimals are not valid.""",
         sort_json, [[x] for x in ['{"b": 1, "a": [true, null]}', '[1, 2,]', '{"a":1,"a":2}', '', '  "x y" ', '{}', '[ ]', '01', '-', '-0', '{"b":{"d":1,"c":[]},"B":0}', '[1 2]', '{"a" 1}', '{a:1}', 'tru', 'truefalse', '[[[]]]', '{"":"","-":-5}', '1.5', '"abc', '{"a":1}}', '[{"z":1,"y":2},{"x":[{"b":0,"a":0}]}]', '{"a":1,}', '[,1]', '{"ab":1,"a":2,"a!":3}', '[1,\n\t2]']]),
    Task("template", "render", [("template", "str"), ("vars", M), ("lists", "map[str, list[str]]")], "str", """Fill in a text template.
{{name}} becomes the value of name in vars, or nothing if it is not there. {{.}} becomes the current item of the nearest list section around it, or nothing outside one.
{{#name}}...{{/name}} is a section. If name is in lists, the body repeats once per item. Otherwise the body appears once if vars has a non-empty value for name. {{^name}}...{{/name}} is the opposite: the body appears once when the list is empty, or, if name is not in lists, when vars has no non-empty value. lists wins over vars for sections; {{name}} only looks in vars. Sections nest.
A tag is {{, then characters other than { and }, then }}. Names are used exactly as written, including spaces. Anything else is plain text, and inserted values are never read as templates.
Return "error" if a section is not closed, is closed in the wrong order, or a closing tag has no opening tag, even in a part that would not appear.""",
         render_tpl, [["Hi {{name}}!", {"name": "Ann"}, {}], ["{{#xs}}<{{.}}>{{/xs}}{{^xs}}none{{/xs}}", {}, {"xs": ["a", "b"]}], ["{{#a}}x", {}, {}], ["{{#xs}}{{#ys}}{{.}}{{/ys}}{{.}};{{/xs}}", {}, {"xs": ["1", "2"], "ys": ["a", "b"]}], ["{{#v}}[{{.}}]{{/v}}", {"v": "1"}, {}], ["{{#xs}}{{#v}}{{.}}{{/v}}{{/xs}}", {"v": "y"}, {"xs": ["p", "q"]}], ["{{^xs}}none{{/xs}}|{{xs}}", {"xs": "full"}, {"xs": []}], ["{{a}}{{b}}", {"a": "{{b}}", "b": "B"}, {}], ["{{#a}}{{#b}}{{/a}}{{/b}}", {}, {}], ["x{{/a}}", {}, {}], ["{ {{ a }} } {{a}", {"a": "1", " a ": "2"}, {}], ["{{{a}}}", {"a": "1"}, {}], ["{{#no}}{{#z}}{{/no}}", {}, {}], ["{{^e}}E{{/e}}{{#e}}F{{/e}}", {"e": ""}, {}], ["{{}}a{{.}}", {"": "Z"}, {}], ["{{#xs}}{{^ys}}{{.}}{{/ys}}{{/xs}}", {}, {"xs": ["1", "2"], "ys": []}], ["", {}, {}]]),
    Task("sheet", "eval_sheet", [("cells", M)], M, """Evaluate a small spreadsheet. The keys are cell names, one letter A-Z and one digit 1-9. Return the shown value of every cell in the input.
A value that starts with = is a formula made of non-negative integers, cell names, + - * / with the usual precedence, parentheses, and SUM(X1:Y2), which adds every cell in the rectangle from the top-left to the bottom-right corner. Formulas are always well formed and contain no spaces. / rounds toward zero. Any other value is shown as it is.
A cell that is not in the input counts as 0. In arithmetic, a referenced cell must show an integer such as 12 or -3, otherwise the formula shows #VALUE. SUM skips cells whose text is not an integer. Dividing by zero shows #DIV.
If a formula uses a cell that shows an error (any value starting with #), including inside SUM, it shows that same error. With several errors, the first one met when evaluating from left to right counts, where an operator is applied after both of its sides; SUM goes row by row, left to right.
A cell that is part of a reference cycle, or refers directly or indirectly to one, shows #CYCLE no matter what else is in it. A reference counts even if an error comes before it.""",
         eval_sheet, [[x] for x in [{"A1": "2", "B1": "=A1*3+C9"}, {"A1": "=B1", "B1": "=A1", "C1": "=A1+1", "D1": "x"}, {"A1": "x", "A2": "4", "B1": "=SUM(A1:A2)", "B2": "=A1+1"}, {"A1": "=1/0", "B1": "=A1+C1", "C1": "hi"}, {"A1": "=C1+B1", "B1": "=1/0", "C1": "hi"}, {"A1": "=SUM(A1:B2)"}, {"A1": "1", "B1": "2", "A2": "3", "B2": "4", "C3": "=SUM(A1:B2)*SUM(A1:A1)"}, {"A1": "-7", "B1": "=A1/2", "C1": "=(1-4)/2"}, {"A1": "=1/0+B1", "B1": "=B1"}, {"A1": "=10-4-3", "B1": "=2*(3+4)-A1"}, {"A1": "#note", "B1": "=A1", "C1": "=SUM(A1:A1)"}, {"A1": "a", "B1": "=1/0", "A2": "=1/0", "C1": "=SUM(A1:B2)", "D1": "=A1/0"}, {"A1": "=B1+1", "B1": "=C1+1", "C1": "=D1+1", "D1": "5"}, {"A1": "3.5", "B1": "=A1", "C1": "", "D1": "=C1"}, {"A1": "=B2", "B1": "=SUM(A1:A2)", "A2": "=1", "B2": "=B1"}, {"A1": "=0/5", "B1": "=5/A1", "C1": "=B1*A9"}, {}]]),
    Task("schedule", "schedule", [("tasks", L), ("workers", "int")], L, """Simulate workers that run tasks. Each task is "name duration priority deps", where deps is a comma-separated list of task names, or - for none. Durations are positive.
Time starts at 0. A task is ready once all its deps have finished; a task that finishes at time t frees its worker and its dependents at t. Whenever a worker is free and a task is ready, a task starts at once. Ready tasks start in this order: higher priority first, then shorter duration, then input order. Each takes the free worker with the lowest number; workers are numbered from 1.
Return one line "name start end worker" per task in the order they start. If a dep does not exist, or some task can never start, return just ["error"].""",
         schedule, [[["a 3 1 -", "b 2 5 -", "c 1 1 a,b"], 2], [["a 1 1 b", "b 1 1 a"], 1], [["a 2 1 -", "b 2 1 -", "c 1 1 -"], 1], [["a 1 1 x"], 1], [["a 2 0 -", "b 2 0 -", "c 5 9 a", "d 1 9 b", "e 1 0 -"], 2], [["a 3 1 -", "b 1 1 -", "c 1 1 -", "d 1 1 -"], 2], [["a 1 1 -", "b 1 1 a", "c 1 1 b", "d 9 0 -"], 3], [["z 2 1 -", "a 2 1 -"], 1], [["a 1 1 a"], 1], [["a 2 1 -", "b 1 1 c", "c 1 1 b"], 1], [[], 2], [["a 4 1 -", "b 2 1 -", "c 2 3 b", "d 1 10 a,b", "e 3 2 b", "f 1 2 -"], 2], [["a 1 -1 -", "b 1 -2 -", "c 1 0 -"], 1]]),
    Task("diff", "diff", [("old", L), ("new", L)], L, """Compare two lists of lines. Produce a script with the fewest removals and additions that turns old into new: "- line" removes, "+ line" adds, "  line" (two spaces) keeps.
Several scripts can be equally short. Build it from the start: if the next lines of both lists are equal, keep the line. Otherwise remove the next old line if a shortest script can still do that, else add the next new line.
Then shorten long unchanged parts: in every longest run of more than 3 kept lines, leave the first and the last and replace the ones between with "@ N", where N is how many were replaced.""",
         diff, [[list(a), list(b)] for a, b in [("abc", "axc"), ("abcdef", "abcdefg"), ("ab", "ba"), ("", ""), ("", "ab"), ("ab", ""), ("abcabba", "cbabac"), ("aaaa", "aaaa"), ("aaa", "aaa"), ("abcdefgh", "abcdxefgh"), ("xabcde", "abcdey"), ("abab", "baba"), ("abcde", "edcba"), ("aab", "ab"), ("ab", "aab"), ("kitten", "sitting")]]),
    Task("glob", "glob", [("pattern", "str"), ("path", "str")], "bool", """Tell whether a file path matches a pattern. The whole path must match. Paths and patterns are split into parts at /.
* matches any number of characters, even none, and ? matches exactly one; neither crosses a /. [abc] matches one listed character, [a-f] a range, [!...] one character that is not listed; a ] right after [ or [! is an ordinary listed character. A - that is first or last in the list is ordinary.
A part that is exactly ** matches zero or more whole parts. In any other part, ** is the same as *.
{x,yy,z} stands for each of its choices in turn; a choice may be empty or contain / and wildcards. Braces do not nest, there may be several, and they are always closed. Sets are always closed too, and never contain / or braces.
A path part that starts with a dot only matches a pattern part that also starts with a literal dot; ** never matches such a part.""",
         glob, [["src/*.py", "src/a.py"], ["**/*.js", "a/b/c.js"], ["*", ".env"], ["**/*.js", "c.js"], ["a/**/b", "a/b"], ["a/**", "a"], ["a/**/b", "a/x/.y/b"], ["[!a-c]x", "dx"], ["[]a]", "]"], ["[a-]", "-"], ["{a,b}/{c,}", "b/"], ["{a/*,b}.md", "a/x.md"], ["*.{js,ts}", "x.tsx"], ["a**b", "a/b"], ["a**b", "axxb"], ["?", ".x"], ["?b", ".b"], [".*", ".git"], ["[.]a", ".a"], ["*a*a*b", "aaaab"], ["a/*", "a/"], ["a/*/c", "a/c"], ["**", "a/b/c"], ["**/.x", "a/.x"], ["**/**/a", "a"], ["[!]a]b", "]b"], ["{,x}a", "a"], ["A", "a"], ["{*,.x}/b", ".x/b"]]),
    Task("invoice", "invoice", [("lines", L), ("coupon", "str")], L, """Compute an invoice in whole cents. Each line is "name|quantity|unit price|tax rate", with price in cents and rate in percent.
A line's amount is quantity times price. From 10 units on, subtract 5% of that amount, rounded. Add the amounts up per tax rate. The subtotal is the sum of all amounts.
The coupon is "" (none), "N%" of the subtotal, rounded, or "N" cents, but never more than the subtotal. Split the discount over the tax rates in proportion to their amounts: give each rate its share rounded down, then give the cents left over one by one to the rates with the largest remainders, higher tax rate first if remainders are equal.
The tax of a rate is the rate times its amount after the discount, rounded. All rounding marked "rounded" goes to the nearest cent, and exact halves go to the even cent.
Return "subtotal N", "discount N", then "tax R% N" for every rate that occurs, lowest rate first, then "total N", the discounted amounts plus taxes.""",
         invoice, [[["tea|2|350|10", "cup|1|1200|20"], ""], [["a|10|99|5"], "10%"], [["a|1|100|10", "b|1|100|20", "c|1|100|0"], "100"], [["a|1|50|5"], ""], [["a|1|30|5"], "5%"], [["a|3|333|7", "b|12|45|19", "c|1|1|7"], "15%"], [["a|1|100|10"], "500"], [["a|1|5|10", "b|1|5|20"], "5"], [[], "50"], [["a|10|5|0"], ""], [["a|10|10|0", "b|10|30|0"], "50%"], [["a|1|1|8", "b|1|1|16", "c|1|1|24", "d|1|1|32"], "2"], [["a|0|100|10", "b|2|75|3"], "1"], [["a|7|1999|21", "b|20|349|9", "c|1|10000|0"], "33%"], [["a|1|0|10"], "10%"]]),
    Task("vm", "run_vm", [("program", L), ("input", "list[int]")], L, """Run a stack machine and return its output. Each program line, after removing spaces at both ends, is empty (ignored), a label "name:", or an instruction with at most one argument after one space. Instructions are numbered from 0; labels and empty lines are not counted. A label stands for the next instruction. If a label occurs twice, the last one counts.
push N; pop; dup; swap; add, sub, mul, div, lt, eq take the top b and the one below a and push a op b (div rounds down, toward negative infinity; lt and eq push 1 or 0); jmp L; jz L takes the top and jumps if it is 0; call L jumps and ret goes back to the instruction after the latest unfinished call; store X takes the top into memory X; load X pushes it, or 0 if never stored; in pushes the next input number, or -1 if none are left; out takes the top and adds it to the output as text; halt stops. The program also stops when it runs off the end, and ret with no unfinished call stops it too.
On a problem, stop and add "error P K" to the output, where P is the number of the instruction and K is: "limit" when 500 instructions have already run and another would start, "op" for an unknown instruction, "label" for an unknown label, "stack" for too few values, "zero" for division by zero. Check in that order. A failing instruction changes nothing.""",
         run_vm, [[["push 2", "push 3", "sub", "out"], []], [["loop:", "in", "dup", "push -1", "eq", "jz go", "halt", "go:", "out", "jmp loop"], [5, 6]], [["push 1", "add"], []], [["a:", "jmp a"], []], [["push 1", "push 0", "div", "out"], []], [["jz nowhere"], []], [["call f", "push 9", "out", "halt", "f:", "push 1", "out", "ret"], []], [["ret", "push 1", "out"], []], [["push -7", "push 2", "div", "out", "load x", "out"], []], [["push 1", "out", "foo"], []], [["", "  push 4  ", " x:", "out", "jmp x"], []], [["push 3", "store n", "l:", "load n", "jz end", "load n", "out", "load n", "push 1", "sub", "store n", "jmp l", "end:"], []], [["push 1", "push 2", "swap", "out", "out", "pop"], []], [["x:", "push 1", "out", "jmp x2", "x:", "push 2", "out", "halt", "x2:", "jmp x"], []], [["push 0", "div"], []], [["call f", "halt", "f:", "call g", "push 1", "out", "ret", "g:", "push 2", "out", "ret"], []], [["in", "in", "lt", "out", "in", "out"], [1, 2]], [["l:", "push 1", "pop", "jmp l"], []]]),
    Task("booking", "booking", [("rooms", L), ("requests", L)], L, """Assign meeting rooms. Each room is "name capacity". Handle the requests in order and return the output lines.
"book id start end people": rejected, "id rejected", if the id is already booked or waiting, if start >= end, or if no room is ever big enough. Otherwise take the smallest room that is big enough and free for the whole time, earlier in the list if sizes are equal: "id room". If none is free, the request joins the end of the waiting list: "id waiting". Bookings may touch: one may start when another ends.
"cancel id": "id cancelled", whether booked or waiting. If it was booked, go through the waiting list once from the front, and give every request that now fits a room by the same rule: "id room promoted". A cancelled id may be booked again.
"extend id end" changes the end of a booking, which stays in its room. If the id is waiting, the new end is not after the start, or the room is not free for the new time: "id unchanged". Otherwise "id until end", and if the booking became shorter, go through the waiting list as above.
For cancel and extend, an id that is neither booked nor waiting gives "id unknown".""",
         booking, [[["A 4", "B 10"], ["book x 1 3 2", "book y 2 4 2", "book z 2 3 9", "cancel y"]], [["A 4"], ["book x 1 3 5", "cancel q", "book x 3 3 1"]], [["A 4"], ["book a 1 5 1", "book b 2 3 1", "book c 3 4 1", "extend a 3", "cancel a"]], [["A 4", "B 4"], ["book a 1 2 1", "book b 1 2 1", "book c 2 3 1", "extend a 3", "extend b 3"]], [["B 6", "A 6", "C 3"], ["book a 1 9 4", "book b 1 9 4", "book c 1 9 2", "book d 1 9 2", "cancel b", "cancel c"]], [["A 2"], ["book a 1 5 1", "book b 1 3 1", "book c 2 4 1", "book d 3 5 1", "cancel a", "cancel c", "cancel c"]], [["A 2"], ["book a 1 5 1", "book b 1 3 1", "extend b 9", "extend a 1", "extend a 5", "extend a 0", "book b 7 8 1", "cancel b", "book b 7 8 1"]], [["A 1", "B 2"], ["book a 0 10 2", "book b 0 10 2", "book c 0 10 1", "book d 0 5 1", "cancel a", "cancel b"]], [["A 1"], ["book a 1 4 1", "extend a 2", "book b 2 4 1", "extend a 3", "extend b 9"]], [["A 1"], []], [["A 3"], ["book a 1 10 1", "book b 1 2 1", "book c 2 3 1", "book d 1 3 1", "extend a 2", "cancel a", "cancel b"]]]),
    Task("regex", "regex", [("pattern", "str"), ("text", "str")], "bool", """Tell whether a regular expression matches the whole text.
Supported: ordinary characters; . for any one character; * + ? after an item; | for alternatives, which binds loosest; ( ) for groups, which may be empty and may nest; [abc], [a-z] and [^...] sets; \\ before any character makes it ordinary, also inside sets. Alternatives may be empty. At most one of * + ? follows an item. The pattern is always valid.
It must be quick even for patterns like (a*)*b on texts of 20 characters.""",
         regex, [["a(b|c)*d", "abcbd"], ["a|bc", "abc"], ["[^a-c]+", "xyz"], ["", ""], ["", "a"], ["(a*)*b", "aaaaaaaaaaaaaaaaaaaa"], ["(a|)b", "b"], ["a\\*", "a*"], ["a\\*", "aa"], [".", "\n"], ["(ab?)+", "aabab"], ["[a\\-z]", "-"], ["[a\\-z]", "b"], ["[\\]]x", "]x"], ["((a|b)(c|d))+", "acbd"], ["((a|b)(c|d))+", "acb"], ["a?a?a?aaa", "aaa"], ["()", ""], ["()*a", "a"], ["(a|ab)(c|bcd)", "abcd"], ["x|", ""], ["[a-cx-z]*", "abxz"], ["(a+)+b", "aaaaaaaaaaaaaaaaaaaab"], ["[.]", "a"], ["a+|b+", "aab"]]),
    Task("markdown", "to_html", [("text", "str")], L, """Turn simple Markdown into a list of HTML lines. Handle the text line by line.
# , ## or ### and a space and then some text makes <h1>, <h2> or <h3>. Lines starting with any number of spaces, then "- " and some text, are list items: <li>...</li>. The depth of an item is its number of leading spaces divided by 2, rounded down, plus 1, but at most one more than the current depth. Put <ul> lines before the item or </ul> lines before it until the open depth equals the depth of the item. Any line that is not a list item closes all open lists first.
A blank line (empty or only spaces) ends a paragraph. Other lines, with spaces at both ends removed, are joined with one space into a paragraph: <p>...</p>. Headings and list items also end a paragraph.
Inside text, reading from left to right: `x` becomes <code>x</code>, **x** becomes <b>x</b>, *x* becomes <i>x</i>, tried in that order at each position. x runs to the next occurrence of the same mark and must not be empty; if there is no such x, try the next kind, and if none fits, the character is plain. Marks inside code stay as they are; inside b and i the rules apply again to x. In all text, & < > become &amp; &lt; &gt;.""",
         markdown, [[x] for x in ["# Hi\nsome *text*\nmore", "- a\n  - b\n- c", "a < b & `x*y*z`", "", "**bold *it* x**", "*a", "**a*", "- a\n    - b\n      - c\n- d", "#no\n#### four", "text\n- item\ntext2", "**", "***a***", "`**`**x**", "- a\n\n- b", "  # x\n ## y", "-x\n- ", "a\n  \nb\n\n\nc", "* *a* *", "`a` `b", "### *t* <", "   - a\n- b\n - c", "****a", "*a**b*"]]),
    Task("cache", "cache_sim", [("capacity", "int"), ("ttl", "int"), ("ops", L)], L, """Simulate a cache that holds at most capacity entries. Each op starts with a time; times never go down. Return one output line per op.
"T put key value" or "T put key value life" stores a value that expires at T plus life, or plus ttl if no life is given. "T get key" gives the value, or "miss". "T del key" gives "ok", or "miss" if the key is not there. An entry is gone as soon as the time reaches its expiry.
Every entry counts its uses: storing a new key starts at 1, and each later put or successful get of that key while it is there adds 1. A put on a key that is there replaces value and expiry and gives "ok".
When a new key is stored and the cache is full, first remove the entry with the fewest uses, or among those the one whose last use is the longest ago, and give "evict key" with the removed key instead of "ok". Expired entries do not take up room and do not count.""",
         cache_sim, [[2, 10, ["0 put a 1", "1 put b 2", "2 get a", "3 put c 3", "4 get b"]], [1, 5, ["0 put a 1", "5 get a", "6 put b 2"]], [2, 100, ["0 put a 1 3", "1 put b 2", "3 put c 3", "4 get a"]], [2, 10, ["0 put a 1", "0 put b 1", "0 get a", "0 get b", "0 put c 1", "0 put d 1", "0 get b"]], [2, 5, ["0 put a 1", "4 put a 2", "8 get a", "9 get a"]], [2, 10, ["0 put a 1", "1 get a", "2 get a", "3 del a", "4 put a 5", "5 put b 1", "6 get b", "7 put c 1"]], [1, 10, ["0 put a 1 0", "0 get a", "0 del a", "0 put b 1"]], [3, 10, ["0 put a 1", "0 put b 2", "0 put c 3", "1 get a", "1 get b", "1 get c", "2 get b", "3 put a 9", "4 put d 4", "5 put e 5", "6 get d"]], [2, 3, ["0 put a 1", "1 get a", "1 get a", "3 put a 7", "3 put b 1", "4 put c 1"]], [2, 10, []], [2, 10, ["0 get x", "0 del x", "1 put k miss", "2 get k"]]]),
    Task("include", "expand", [("path", "str")], "str", """Read a text file and return it with its includes filled in. Lines are separated by \\n.
A line that starts with "@include " is replaced by the expanded lines of the file named after it. The name is relative to the folder of the file that contains the line, or to the top folder if it starts with /. "." means the same folder and ".." the one above; ignore empty parts. File names in this task have no leading slash, such as lib/a.txt.
A file with a line that is exactly "@once" is filled in only the first time it is included during one call; later includes of it add no lines at all. "@once" lines themselves never appear in the output.
Stop at the first problem, in reading order, and return only its message: "error outside F" if a name in file F goes above the top folder, "error cycle A -> B -> A" if a file includes itself directly or through others (from the first repeated file around to itself), or "error missing F" if file F does not exist. A file that is still being filled in counts as a cycle even if it has "@once".
This task may read files. It must not change files or use the network or the clock.""",
         expand, [["main.txt"]] * 3 + [["a/b/m.txt"]] + [["main.txt"]] * 8, needs=("file",),
         worlds=[w(x) for x in [{"main.txt": "one\n@include lib/a.txt\ntwo", "lib/a.txt": "A\n@include b.txt", "lib/b.txt": "B"}, {"main.txt": "x\n@include main.txt"}, {"main.txt": "@include o\n@include o\nend", "o": "@once\nhey"},
                                {"a/b/m.txt": "@include ../c.txt\n@include /r.txt\n@include ./n/../d.txt", "a/c.txt": "C\n@include b/d.txt", "r.txt": "R", "a/b/d.txt": "D"}, {"main.txt": "@include ../x"}, {}, {"main.txt": "a\n\n@include e\nb", "e": ""}, {"main.txt": "@include d/p", "d/p": "1\n@include q", "d/q": "@once\n@include ../d/p"}, {"main.txt": "@include a\n@include b", "a": "@include o", "b": "@include o\nB", "o": "O\n@once"}, {"main.txt": "@includes x\n @include y\n@include z//w", "z/w": "W\n@once "}, {"main.txt": "@include m\n@include ../../x", "m": "@include nope"}, {"main.txt": "@include k", "k": "@include l\nK", "l": "@include k"}]]),
    Task("rotate", "append_log", [("name", "str"), ("keep", "int"), ("limit", "int"), ("text", "str")], "str", """Append text and a \\n to the log file called name, rotating first if needed. A missing log counts as empty.
Rotate if the log is not empty and its length after appending would be over limit. Old logs are called name.1, name.2 and so on, with 1 the newest. To rotate: the old logs 1, 2, 3, ... up to the first missing number each move up by one; old logs after that gap stay where they are. If the last one moves onto a number, that number was missing, so nothing is overwritten. The current log becomes name.1. Then no old log with a number above keep may exist, so remove those, and the new text starts a fresh log. If keep is 0, no old logs are kept.
Files cannot be deleted in this language, so "remove" means: write an empty text to the file. Count a numbered log as missing if it does not exist or is empty. Only names that end in a plain number without leading zeros are old logs. Do not write to files that do not change.
Return "rotated" or "appended". This task may read and write files. It must not use the network or the clock.""",
         rotate_ref, [["app", 2, 10, "hello"], ["app", 2, 10, "hello"], ["app", 1, 5, "new"], ["app", 3, 5, "xyz"], ["app", 0, 3, "abc"], ["app", 2, 100, "q"], ["app", 2, 4, "toolong"], ["app", 5, 1, "z"], ["app", 2, 6, "ab"], ["app", 2, 3, "n"]], needs=("file",),
         worlds=[w(x) for x in [{}, {"app": "12345\n", "app.1": "old\n"}, {"app": "aaaa\n", "app.1": "b\n", "app.2": "c\n"}, {"app": "aaaa\n", "app.1": "1", "app.3": "3", "app.4": "4"}, {"app": "x\n", "app.1": "y"}, {"app": "x\n", "app.9": "stay"}, {"other.1": "o"}, {"app": "x\n", "app.1": "1", "app.2": "", "app.3": "3", "app.01": "zero", "app.x": "x"}, {"app": "abc"}, {"app": "zz", "app.1": "1", "app.2": "2", "app.7": "7", "app.10": "10"}]]),
    Task("cached", "fetch_all", [("urls", L), ("ttl", "int")], L, """Return the content of each address, in order, using a file cache.
The cache file of an address is "cache/" followed by the address with every character other than a-z and 0-9 replaced by _. A cache file holds the time it was saved on its first line and the content, which may have several lines, after it. It is fresh if the time it was saved plus ttl is greater than the current time. If the file is missing, not fresh, or its first line is not a non-negative integer, request the address, save the content with the current time, and use it.
Never request an address whose cache is fresh, and read the clock with now(). Addresses may repeat. This task may use files, the network and the clock.""",
         cached, [[["a.io/x"], 10], [["a.io/x", "b.io"], 10], [["a.io/x", "a.io/x"], 10], [["a.io/x"], 10], [["a.io/x", "a.io/x"], 0], [["A.io"], 5], [["m"], 5], [["a-b", "a.b"], 9], [[], 3], [["e"], 5], [["n"], 5]], needs=("file", "net", "clock"),
         worlds=[w({}, {"a.io/x": "X"}, 5), w({"cache/a_io_x": "95\nold"}, {"a.io/x": "X", "b.io": "B"}, 100), w({"cache/a_io_x": "90\nold"}, {"a.io/x": "X"}, 100), w({"cache/a_io_x": "garbage"}, {"a.io/x": "X\nY"}, 100), w({}, {"a.io/x": "X"}, 7), w({}, {"A.io": "cap"}, 1), w({"cache/m": "3\nl1\nl2\n"}, {"m": "new"}, 6), w({}, {"a-b": "dash", "a.b": "dot"}, 50), w({"k": "v"}, {}, 1), w({"cache/e": "9\n"}, {"e": "full"}, 10), w({"cache/n": "-5\nneg"}, {"n": "fixed"}, -3)]),
    Task("rates", "convert", [("orders", L)], L, """Convert orders to won using saved exchange rates. Each order is "id amount currency day".
Use the rate of that day. If it is not on file, use the newest rate at most 2 days older. Rates are in hundredths of a won per unit, so the result is amount times rate divided by 100, rounded down. KRW always has the rate 100 and is never looked up.
Return "id won" per order, or "id won (1 days old)" or "(2 days old)" if an older rate was used, or "id unknown" if there is none. Every currency is in a file at most once.
This task may only read files. It must not change files and must not use the network or the clock. The functions below already exist in the program and you may call them.""",
         convert, [[["o1 3 USD 20"]], [["o1 3 USD 21", "o2 5 KRW 1"]], [["o1 1 EUR 20"]], [["a 7 USD 22", "b 7 USD 23", "c 2 JPY 21"]], [["a 0 USD 20"]], [[]], [["a 3 JPY 20", "b 3 JPY 22"]], [["k 9 KRW 20"]]], needs=("file",), prelude=RATES,
         worlds=[w({"rates/20": "USD=140050\nJPY=933", "rates/21": "EUR=160000"}, {f"rates.example/{c}/{d}": "1" for c in ("USD", "EUR", "JPY", "KRW") for d in range(0, 30)}, 9)] * 8),
    Task("notify", "notify", [("events", L), ("prefs", M)], "int", """Send each user one message that sums up their events. Each event is "user|level|text", where level is "urgent" or "info" and text may contain |.
prefs says what a user wants: "all" (also if the user is not in prefs), "urgent" for urgent events only, or "off". Leave out events a user does not want.
If a user has the same text more than once, count it once, at its first position, and as urgent if any of them is urgent. Put urgent ones first and otherwise keep the order. The message has one line per text, at most 3, with "! " before urgent ones; if there are more, add a last line "and N more".
Send to users with something urgent first, otherwise in the order in which the users' first wanted events appear. Users with nothing to send get no message. Return how many messages were sent.
Messages go out as a post to "push.example/USER" with the message as the body. This task may only use the network to send these messages. It must not touch files or the clock. The functions below already exist in the program and you may call them.""",
         notify, [[["ann|info|hi", "bob|urgent|fire", "ann|info|hi"], {}], [["a|info|1", "a|urgent|2", "a|info|3", "a|info|4"], {"a": "all"}], [["a|info|x"], {"a": "urgent"}], [["a|info|x", "a|urgent|x", "a|info|y|z"], {}], [["a|info|x", "b|info|y", "c|urgent|z", "d|urgent|w"], {"d": "off"}], [["a|info|1", "b|info|1", "a|info|2", "a|info|3"], {}], [[], {}], [["a|info|n", "b|urgent|u", "a|urgent|m"], {"a": "urgent"}], [["a|info|1", "a|info|2", "a|info|3", "a|info|4", "a|info|5", "a|urgent|5"], {}]], needs=("net",), prelude=PUSH,
         worlds=[w({}, {}, 77)] * 9),
]

SMALL = list(TASKS)


def _add_changes():
    """Change requests for the shop. Their answers are computed once and kept in changes.json."""
    import json
    import os
    from . import changes
    path = os.path.join(os.path.dirname(__file__), "changes.json")
    if not os.path.exists(path):
        data = {}
        for cid in changes.CHANGES:
            p, data[cid] = changes.reference(cid), []
            for case in changes.cases(cid):
                world = World(clock=5)
                out = p.call("run", json.loads(json.dumps(case)), world, 10 ** 7)
                data[cid].append({"case": case, "expected": {"result": out, "files": world.files, "requests": world.gets, "posts": world.posts}})
        with open(path, "w") as f:
            json.dump(data, f)
    with open(path) as f:
        data = json.load(f)
    for cid, rows in data.items():
        CHANGE_EXPECTED[cid] = [r["expected"] for r in rows]
        TASKS.append(Task(cid, "run", [("commands", L)], L, changes.CHANGES[cid][0], None, [r["case"] for r in rows], show=2,
                          needs=("file", "net", "clock"), prelude=changes.STORE, worlds=[w(clock=5)] * len(rows), change=True))


CHANGE_EXPECTED = {}
_add_changes()
BY_ID = {t.id: t for t in TASKS}
