"""Dial: a small language with four features that can be switched on one at a time.

Features: "types", "needs", "contracts", "errors". With none of them on, Dial is
a plain dynamic language that reports errors in one short line.
"""
import json
import re
import sys

sys.setrecursionlimit(20000)

FEATURES = ("types", "needs", "contracts", "errors")
EFFECTS = {
    "read_file": "file", "write_file": "file", "file_exists": "file", "list_files": "file",
    "http_get": "net", "http_post": "net", "now": "clock",
}


class DialError(Exception):
    def __init__(self, line, kind, expected=None, got=None, fix=None, where=None):
        self.line, self.kind, self.expected, self.got, self.fix, self.where = line, kind, expected, got, fix, where
        super().__init__(kind)

    def render(self, source, structured):
        if not structured:
            return f"line {self.line}: {self.kind}"
        lines = source.split("\n")
        out = {"line": self.line, "error": self.kind}
        if 0 < self.line <= len(lines):
            out["code"] = lines[self.line - 1].strip()
        for key in ("where", "expected", "got", "fix"):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        return json.dumps(out, ensure_ascii=False)


# ---- lexer and parser

TOKEN = re.compile(r'(?P<ws>[ \t\r\n]+|#[^\n]*)|(?P<int>\d+)|(?P<str>"(?:\\.|[^"\\\n])*")|(?P<name>[A-Za-z_]\w*)'
                   r'|(?P<op>->|==|!=|<=|>=|&&|\|\||[-+*/%<>=!(){}\[\],;:])')
KEYWORDS = {"let", "fn", "if", "else", "while", "for", "in", "return", "break", "continue", "true", "false"}
CLAUSES = {"needs", "requires", "ensures"}
PREC = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}
ESC = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def lex(src):
    out, i, line = [], 0, 1
    while i < len(src):
        m = TOKEN.match(src, i)
        if not m:
            raise DialError(line, "unexpected character", got=src[i], fix="remove it or put it inside a string")
        if m.lastgroup != "ws":
            out.append((m.lastgroup, m.group(), line))
        line += m.group().count("\n")
        i = m.end()
    out.append(("end", "end of program", line))
    return out


class Fn:
    def __init__(self, name, line):
        self.name, self.line = name, line
        self.params, self.ptypes, self.ret, self.needs = [], [], None, []
        self.requires, self.ensures, self.body = [], [], []


class Parser:
    def __init__(self, src, on):
        self.t, self.i, self.on = lex(src), 0, on

    def peek(self):
        kind, text, _ = self.t[self.i]
        return None if kind in ("str", "end") else text

    def line(self):
        return self.t[self.i][2]

    def next(self):
        self.i += 1
        return self.t[self.i - 1]

    def expect(self, text):
        kind, got, line = self.t[self.i]
        if kind == "str" or got != text:
            raise DialError(line, "syntax error", expected=text, got=got, fix=f"put '{text}' before this")
        self.i += 1

    def name(self):
        kind, got, line = self.next()
        if kind != "name" or got in KEYWORDS:
            raise DialError(line, "syntax error", expected="a name", got=got, fix="use a name that is not a keyword")
        return got

    def program(self):
        fns = {}
        while self.t[self.i][0] != "end":
            line = self.line()
            if self.peek() != "fn":
                raise DialError(line, "syntax error", expected="fn", got=self.t[self.i][1],
                                fix="only functions are allowed at the top level")
            self.next()
            f = Fn(self.name(), line)
            self.expect("(")
            while self.peek() != ")":
                f.params.append(self.name())
                if "types" in self.on:
                    if self.peek() != ":":
                        raise DialError(self.line(), "missing type", where=f.name, expected=f"{f.params[-1]}: type",
                                        fix="every parameter needs a type")
                    self.next()
                    f.ptypes.append(self.type())
                if self.peek() != ")":
                    self.expect(",")
            self.expect(")")
            if "types" in self.on and self.peek() == "->":
                self.next()
                f.ret = self.type()
            if "needs" in self.on and self.peek() == "needs":
                while True:
                    self.next()
                    eff_line, eff = self.line(), self.name()
                    if eff not in ("file", "net", "clock"):
                        raise DialError(eff_line, "unknown effect", expected="file, net or clock", got=eff,
                                        fix="use one of the three effect names")
                    f.needs.append(eff)
                    if self.peek() != ",":
                        break
            while "contracts" in self.on and self.peek() in ("requires", "ensures"):
                clause, _, cline = self.next()[1], 0, self.line()
                start = self.i
                e = self.expr()
                text = " ".join(t[1] for t in self.t[start:self.i])
                (f.requires if clause == "requires" else f.ensures).append((cline, text, e))
            f.body = self.block()
            if f.name in fns or f.name in BUILTINS:
                raise DialError(line, "name already used", got=f.name, fix="rename this function")
            fns[f.name] = f
        return fns

    def type(self):
        kind, got, line = self.next()
        if got in ("int", "str", "bool"):
            return got
        if got in ("list", "map"):
            self.expect("<" if "angle" in self.on else "[")
            k = self.type()
            if got == "map":
                self.expect(",")
                v = self.type()
            self.close_type()
            return ("list", k) if got == "list" else ("map", k, v)
        raise DialError(line, "unknown type", expected="int, str, bool, list<T> or map<K, V>" if "angle" in self.on else "int, str, bool, list[T] or map[K, V]", got=got, fix="use one of these types")

    def close_type(self):
        if "angle" in self.on and self.peek() == ">=":  # list<int>= without a space
            self.t[self.i] = (self.t[self.i][0], "=", *self.t[self.i][2:])
        else:
            self.expect(">" if "angle" in self.on else "]")

    def block(self):
        self.expect("{")
        out = []
        while self.peek() != "}":
            if self.t[self.i][0] == "end":
                raise DialError(self.line(), "syntax error", expected="}", got="end of program", fix="close the open block")
            out.append(self.stmt())
        self.next()
        return out

    def stmt(self):
        line, k = self.line(), self.peek()
        if k == "let":
            self.next()
            n, ty = self.name(), None
            if "types" in self.on and self.peek() == ":":
                self.next()
                ty = self.type()
            self.expect("=")
            e = self.expr()
            self.expect(";")
            return ("let", line, n, ty, e)
        if k == "while":
            self.next()
            self.expect("(")
            c = self.expr()
            self.expect(")")
            return ("while", line, c, self.block())
        if k == "for":
            self.next()
            n = self.name()
            self.expect("in")
            e = self.expr()
            return ("for", line, n, e, self.block())
        if k == "if":
            self.next()
            self.expect("(")
            c = self.expr()
            self.expect(")")
            a, b = self.block(), []
            if self.peek() == "else":
                self.next()
                b = [self.stmt()] if self.peek() == "if" else self.block()
            return ("if", line, c, a, b)
        if k in ("break", "continue"):
            self.next()
            self.expect(";")
            return (k, line)
        if k == "return":
            self.next()
            e = None if self.peek() == ";" else self.expr()
            self.expect(";")
            return ("return", line, e)
        e = self.expr()
        if self.peek() == "=":
            self.next()
            v = self.expr()
            self.expect(";")
            if e[0] not in ("var", "index"):
                raise DialError(line, "cannot assign", fix="assign to a variable, a list item or a map key")
            return ("set", line, e, v)
        self.expect(";")
        return ("expr", line, e)

    def expr(self, p=0):
        left = self.unary()
        while self.peek() in PREC and PREC[self.peek()] > p:
            _, op, line = self.next()
            left = ("bin", line, op, left, self.expr(PREC[op]))
        return left

    def unary(self):
        if self.peek() in ("-", "!"):
            _, op, line = self.next()
            return ("un", line, op, self.unary())
        kind, text, line = self.next()
        if kind == "int":
            e = ("const", line, int(text))
        elif kind == "str":
            e = ("const", line, re.sub(r"\\(.)", lambda m: ESC.get(m.group(1), m.group(0)), text[1:-1]))
        elif text in ("true", "false"):
            e = ("const", line, text == "true")
        elif text == "(":
            e = self.expr()
            self.expect(")")
        elif text == "[":
            items = []
            while self.peek() != "]":
                items.append(self.expr())
                if self.peek() != "]":
                    self.expect(",")
            self.next()
            e = ("list", line, items)
        elif text == "{":
            self.expect("}")
            e = ("map", line)
        elif kind == "name" and text not in KEYWORDS:
            e = ("var", line, text)
        else:
            raise DialError(line, "syntax error", expected="a value", got=text, fix="an expression is missing or cut short here")
        while self.peek() in ("(", "["):
            _, b, line = self.next()
            if b == "[":
                i = self.expr()
                self.expect("]")
                e = ("index", line, e, i)
            else:
                args = []
                while self.peek() != ")":
                    args.append(self.expr())
                    if self.peek() != ")":
                        self.expect(",")
                self.next()
                if e[0] != "var":
                    raise DialError(line, "not a function", fix="call a function by its name")
                e = ("call", line, e[2], args)
        return e


# ---- checker: names and argument counts always, types and effects when switched on

class TV:
    def __init__(self):
        self.to = None


def res(t):
    while isinstance(t, TV) and t.to is not None:
        t = t.to
    return t


def show_type(t):
    t = res(t)
    if t is None:
        return "nothing"
    if isinstance(t, TV):
        return "unknown"
    if isinstance(t, tuple):
        return f"{t[0]}[{', '.join(show_type(x) for x in t[1:])}]"
    return t


def unify(a, b):
    a, b = res(a), res(b)
    if a is b or a == b:
        return True
    if isinstance(a, TV):
        if b is None:
            return False
        a.to = b
        return True
    if isinstance(b, TV):
        return unify(b, a)
    return isinstance(a, tuple) and isinstance(b, tuple) and a[0] == b[0] and all(unify(x, y) for x, y in zip(a[1:], b[1:]))


def _sig(name):
    a, k = TV(), TV()
    return {
        "print": ([a], None), "len": ([a], "int"), "str": ([a], "str"), "num": (["str"], "int"), "is_num": (["str"], "bool"),
        "push": ([("list", a), a], None), "pop": ([("list", a)], a), "keys": ([("map", k, a)], ("list", k)),
        "has": ([("map", k, a), k], "bool"), "remove": ([("map", k, a), k], None), "split": (["str", "str"], ("list", "str")),
        "join": ([("list", "str"), "str"], "str"), "slice": ([a, "int", "int"], a), "sort": ([("list", a)], ("list", a)),
        "contains": ([("list", a), a], "bool"), "ord": (["str"], "int"),
        "read_file": (["str"], "str"), "write_file": (["str", "str"], None), "file_exists": (["str"], "bool"),
        "list_files": ([], ("list", "str")), "http_get": (["str"], "str"), "http_post": (["str", "str"], None), "now": ([], "int"),
    }[name]


BUILTINS = {"print", "len", "str", "num", "is_num", "push", "pop", "keys", "has", "remove", "split", "join", "slice", "sort",
            "contains", "ord"} | set(EFFECTS)


class Checker:
    def __init__(self, fns, on):
        self.fns, self.on, self.types = fns, on, "types" in on

    def same(self, want, got, line, fix=None):
        if self.types and not unify(want, got):
            raise DialError(line, "type mismatch", where=self.f.name, expected=show_type(want), got=show_type(got),
                            fix=fix or self.hint(want, got))

    def hint(self, want, got):
        w, g = show_type(want), show_type(got)
        return {("int", "str"): "convert with num(...)", ("str", "int"): "convert with str(...)"}.get((w, g), f"give a value of type {w} here")

    def run(self):
        for f in self.fns.values():
            self.f = f
            if "contracts" in self.on and not f.requires and not f.ensures and f.name != "test":
                raise DialError(f.line, "missing contract", where=f.name, expected="requires or ensures",
                                fix="add at least one requires or ensures clause before the body")
            scope = [{p: (f.ptypes[i] if self.types else TV()) for i, p in enumerate(f.params)}]
            self.loop = 0
            for line, _, e in f.requires:
                self.same("bool", self.ex(e, scope), line)
            for line, _, e in f.ensures:
                self.same("bool", self.ex(e, scope + [{"result": TV()}]), line)
            self.block(f.body, scope)
            if self.types and f.ret is not None and not self.returns(f.body):
                raise DialError(f.line, "missing return", where=f.name, expected=show_type(f.ret), fix="return a value on every path")

    def returns(self, b):
        for s in b:
            if s[0] == "return" or (s[0] == "if" and s[4] and self.returns(s[3]) and self.returns(s[4])):
                return True
            if s[0] == "while" and s[2][0] == "const" and s[2][2] is True:
                return True
        return False

    def block(self, b, scope):
        scope = scope + [{}]
        for s in b:
            k, line = s[0], s[1]
            if k == "let":
                t = self.ex(s[4], scope)
                self.value(t, line)
                if s[3] is not None:
                    self.same(s[3], t, line)
                    t = s[3]
                scope[-1][s[2]] = t
            elif k == "set":
                self.same(self.ex(s[2], scope), self.ex(s[3], scope), line)
            elif k == "while":
                self.same("bool", self.ex(s[2], scope), line)
                self.loop += 1
                self.block(s[3], scope)
                self.loop -= 1
            elif k == "for":
                t = TV()
                self.same(("list", t), self.ex(s[3], scope), line, "loop over a list; use split(text, \"\") or keys(map)")
                self.loop += 1
                self.block(s[4], scope + [{s[2]: t}])
                self.loop -= 1
            elif k == "if":
                self.same("bool", self.ex(s[2], scope), line)
                self.block(s[3], scope)
                self.block(s[4], scope)
            elif k == "return":
                t = None if s[2] is None else self.ex(s[2], scope)
                if self.types:
                    self.same(self.f.ret, t, line)
            elif k in ("break", "continue"):
                if not self.loop:
                    raise DialError(line, f"{k} outside a loop", where=self.f.name, fix="use it only inside while or for")
            else:
                self.ex(s[2], scope)

    def value(self, t, line):
        if self.types and res(t) is None:
            raise DialError(line, "no value", where=self.f.name, expected="a value", got="nothing", fix="this call returns nothing")

    def ex(self, e, scope):
        k, line = e[0], e[1]
        if k == "const":
            return "bool" if isinstance(e[2], bool) else "int" if isinstance(e[2], int) else "str"
        if k == "var":
            for s in reversed(scope):
                if e[2] in s:
                    return s[e[2]]
            raise DialError(line, "unknown name", where=self.f.name, got=e[2], fix="declare it with let, or check the spelling")
        if k == "list":
            t = TV()
            for x in e[2]:
                self.same(t, self.ex(x, scope), line, "all items of a list must have the same type")
            return ("list", t)
        if k == "map":
            return ("map", TV(), TV())
        if k == "un":
            t = "int" if e[2] == "-" else "bool"
            self.same(t, self.ex(e[3], scope), line)
            return t
        if k == "index":
            c, i = res(self.ex(e[2], scope)), self.ex(e[3], scope)
            if not self.types:
                return TV()
            if c == "str":
                self.same("int", i, line)
                return "str"
            if isinstance(c, tuple) and c[0] == "map":
                self.same(c[1], i, line)
                return c[2]
            t = TV()
            self.same(("list", t), c, line)
            self.same("int", i, line)
            return t
        if k == "bin":
            op, a, b = e[2], self.ex(e[3], scope), self.ex(e[4], scope)
            if op in ("&&", "||"):
                self.same("bool", a, line)
                self.same("bool", b, line)
                return "bool"
            if op in ("-", "*", "/", "%"):
                self.same("int", a, line)
                self.same("int", b, line)
                return "int"
            self.value(a, line)
            self.same(a, b, line)
            t = res(a)
            if self.types and op != "==" and op != "!=" and (t == "bool" or isinstance(t, tuple) and (op != "+" or t[0] != "list")):
                raise DialError(line, "type mismatch", where=self.f.name, expected="int or str", got=show_type(t),
                                fix=f"'{op}' does not work on this type")
            return a if op == "+" else "bool"
        name, args = e[2], [self.ex(a, scope) for a in e[3]]
        if name in self.fns:
            g = self.fns[name]
            want, ret, needs = (g.ptypes if self.types else [TV() for _ in g.params]), (g.ret if self.types else TV()), g.needs
        elif name in BUILTINS:
            want, ret = _sig(name)
            needs = [EFFECTS[name]] if name in EFFECTS else []
            if not self.types:
                ret = TV()
        else:
            raise DialError(line, "unknown function", where=self.f.name, got=name, fix="define it, or use one of the built-ins")
        if len(want) != len(args):
            raise DialError(line, "wrong number of arguments", where=name, expected=len(want), got=len(args), fix=f"call {name} with {len(want)}")
        for w, a in zip(want, args):
            self.value(a, line)
            self.same(w, a, line)
        if self.types and name in ("len", "slice") and not isinstance(res(args[0]), TV):
            t = res(args[0])
            if t in ("int", "bool") or (name == "slice" and t[0] == "map"):
                raise DialError(line, "type mismatch", where=name, expected="a list or str", got=show_type(t), fix="pass a list or text")
        if "needs" in self.on:
            for n in needs:
                if n not in self.f.needs:
                    raise DialError(line, "undeclared effect", where=self.f.name, expected=f"needs {n}", got=f"{name} uses {n}",
                                    fix=f"add 'needs {n}' to {self.f.name}, or do not call {name}")
        return ret


# ---- interpreter

class World:
    """Fake files, network and clock. Nothing here touches the real machine."""

    def __init__(self, files=None, urls=None, clock=0):
        self.files, self.urls, self.clock = dict(files or {}), dict(urls or {}), clock
        self.used, self.gets, self.posts = [], [], []


class _Return(Exception):
    pass


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


def kind_of(v):
    return {bool: "bool", int: "int", str: "str", list: "list", dict: "map"}.get(type(v), "nothing")


def show(v, top=True):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return v if top else json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(show(x, False) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{show(k, False)}: {show(x, False)}" for k, x in sorted(v.items(), key=lambda p: str(p[0]))) + "}"
    return "nothing" if v is None else str(v)


class Program:
    def __init__(self, source, on=(), prelude=""):
        """Parse and check. Lines are counted from the start of `source`; the prelude sits after it."""
        self.source, self.on = source, frozenset(on)
        full = source + "\n" + prelude if prelude else source
        self.full = full
        self.fns = Parser(full, self.on).program()
        Checker(self.fns, self.on).run()

    def error(self, e):
        return e.render(self.full, "errors" in self.on)

    def call(self, name, args, world=None, max_steps=400_000):
        self.world, self.steps, self.max, self.out = world or World(), 0, max_steps, []
        self.depth = 0
        return self._call(self.fns[name], args, self.fns[name].line)

    def _call(self, f, args, line):
        self.depth += 1
        if self.depth > 400:
            raise DialError(line, "too much recursion", where=f.name, fix="check the stopping condition")
        scope = [dict(zip(f.params, args))]
        for cl, text, e in f.requires:
            if self.ev(e, scope, f) is not True:
                raise DialError(line, "contract broken", where=f.name, expected="requires " + text, got=show(dict(zip(f.params, args))),
                                fix=f"the caller must meet this condition before calling {f.name}")
        result = None
        try:
            self.block(f.body, scope, f)
        except _Return as r:
            result = r.args[0]
        for cl, text, e in f.ensures:
            if self.ev(e, [dict(zip(f.params, args)), {"result": result}], f) is not True:
                raise DialError(cl, "contract broken", where=f.name, expected="ensures " + text, got="result " + show(result, False),
                                fix=f"fix the body of {f.name}, or the condition if it is wrong")
        self.depth -= 1
        return result

    def block(self, b, scope, f):
        scope = scope + [{}]
        for s in b:
            self.tick(s[1], f)
            k, line = s[0], s[1]
            if k == "let":
                scope[-1][s[2]] = self.val(s[4], scope, f)
            elif k == "set":
                v = self.val(s[3], scope, f)
                if s[2][0] == "var":
                    for sc in reversed(scope):
                        if s[2][2] in sc:
                            if type(sc[s[2][2]]) is not type(v):
                                self.bad(line, f, kind_of(sc[s[2][2]]), v)
                            sc[s[2][2]] = v
                            break
                else:
                    c, i = self.val(s[2][2], scope, f), self.val(s[2][3], scope, f)
                    if isinstance(c, dict):
                        self.key(i, line, f)
                        c[i] = v
                    elif isinstance(c, list):
                        self.range(c, i, line, f)
                        c[i] = v
                    else:
                        self.bad(line, f, "list or map", c)
            elif k == "while":
                while self.cond(s[2], scope, f):
                    try:
                        self.block(s[3], scope, f)
                    except _Break:
                        break
                    except _Continue:
                        continue
            elif k == "for":
                xs = self.val(s[3], scope, f)
                if not isinstance(xs, list):
                    self.bad(line, f, "list", xs)
                for x in list(xs):
                    try:
                        self.block(s[4], scope + [{s[2]: x}], f)
                    except _Break:
                        break
                    except _Continue:
                        continue
            elif k == "if":
                self.block(s[3] if self.cond(s[2], scope, f) else s[4], scope, f)
            elif k == "return":
                raise _Return(None if s[2] is None else self.val(s[2], scope, f))
            elif k == "break":
                raise _Break
            elif k == "continue":
                raise _Continue
            else:
                self.ev(s[2], scope, f)

    def tick(self, line, f):
        self.steps += 1
        if self.steps > self.max:
            raise DialError(line, "too many steps", where=f.name, fix="this loop or recursion probably never ends")

    def bad(self, line, f, want, v):
        fix = {("int", "str"): "convert with num(...)", ("str", "int"): "convert with str(...)"}.get((want, kind_of(v)))
        raise DialError(line, "type mismatch", where=f.name, expected=want, got=f"{kind_of(v)} {show(v, False)[:60]}", fix=fix or f"give a {want} here")

    def key(self, i, line, f):
        if type(i) not in (int, str):
            self.bad(line, f, "int or str key", i)

    def range(self, c, i, line, f):
        if type(i) is not int:
            self.bad(line, f, "int", i)
        if not 0 <= i < len(c):
            raise DialError(line, "index out of range", where=f.name, expected=f"0 to {len(c) - 1}" if c else "nothing, it is empty", got=i,
                            fix="check the length with len(...) first")

    def cond(self, e, scope, f):
        v = self.val(e, scope, f)
        if type(v) is not bool:
            self.bad(e[1], f, "bool", v)
        return v

    def val(self, e, scope, f):
        v = self.ev(e, scope, f)
        if v is None:
            raise DialError(e[1], "no value", where=f.name, expected="a value", got="nothing", fix="this function did not return a value")
        return v

    def ev(self, e, scope, f):
        self.tick(e[1], f)
        k, line = e[0], e[1]
        if k == "const":
            return e[2]
        if k == "var":
            for s in reversed(scope):
                if e[2] in s:
                    return s[e[2]]
            raise DialError(line, "unknown name", where=f.name, got=e[2])
        if k == "list":
            return [self.val(x, scope, f) for x in e[2]]
        if k == "map":
            return {}
        if k == "un":
            v = self.val(e[3], scope, f)
            want = int if e[2] == "-" else bool
            if type(v) is not want:
                self.bad(line, f, want.__name__, v)
            return -v if e[2] == "-" else not v
        if k == "index":
            c, i = self.val(e[2], scope, f), self.val(e[3], scope, f)
            if isinstance(c, dict):
                self.key(i, line, f)
                if i not in c:
                    raise DialError(line, "missing key", where=f.name, expected="one of " + show(list(c))[:80], got=show(i, False), fix="check with has(...) first")
                return c[i]
            if not isinstance(c, (list, str)):
                self.bad(line, f, "list, map or str", c)
            self.range(c, i, line, f)
            return c[i]
        if k == "bin":
            return self.binop(e, scope, f)
        args = [self.val(a, scope, f) for a in e[3]]
        if e[2] in self.fns:
            return self._call(self.fns[e[2]], args, line)
        return self.builtin(e[2], args, line, f)

    def binop(self, e, scope, f):
        op, line = e[2], e[1]
        if op in ("&&", "||"):
            a = self.cond(e[3], scope, f)
            return a if a == (op == "||") else self.cond(e[4], scope, f)
        a, b = self.val(e[3], scope, f), self.val(e[4], scope, f)
        if op in ("-", "*", "/", "%"):
            for v in (a, b):
                if type(v) is not int:
                    self.bad(line, f, "int", v)
        elif type(a) is not type(b):
            self.bad(line, f, kind_of(a), b)
        if op == "==":
            return a == b
        if op == "!=":
            return a != b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op in ("/", "%"):
            if b == 0:
                raise DialError(line, "division by zero", where=f.name, fix="check the divisor first")
            q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
            return q if op == "/" else a - b * q
        if type(a) not in ((int, str, list) if op == "+" else (int, str)):
            self.bad(line, f, "int or str", a)
        return {"+": lambda: a + b, "<": lambda: a < b, ">": lambda: a > b, "<=": lambda: a <= b, ">=": lambda: a >= b}[op]()

    def builtin(self, name, a, line, f):
        def want(i, *types):
            if type(a[i]) not in types:
                self.bad(line, f, " or ".join({bool: "bool", int: "int", str: "str", list: "list", dict: "map"}[t] for t in types), a[i])
        w = self.world
        if name in EFFECTS:
            w.used.append(EFFECTS[name])
            for i in range(len(a)):
                want(i, str)
            if name == "now":
                return w.clock
            if name == "list_files":
                return sorted(w.files)
            if name == "file_exists":
                return a[0] in w.files
            if name == "write_file":
                w.files[a[0]] = a[1]
                return None
            if name == "http_post":
                w.posts.append([a[0], a[1]])
                return None
            store = w.files if name == "read_file" else w.urls
            if name == "http_get":
                w.gets.append(a[0])
            if a[0] not in store:
                raise DialError(line, "file not found" if name == "read_file" else "request failed", where=f.name, got=a[0],
                                fix="check with file_exists(...) first" if name == "read_file" else "this address has no answer")
            return store[a[0]]
        if name == "print":
            self.out.append(show(a[0]))
            return None
        if name == "str":
            return show(a[0])
        if name == "len":
            want(0, str, list, dict)
            return len(a[0])
        if name in ("num", "is_num", "ord"):
            want(0, str)
            ok = re.fullmatch(r"-?[0-9]+", a[0]) is not None
            if name == "is_num":
                return ok
            if name == "ord":
                if len(a[0]) != 1:
                    raise DialError(line, "bad argument", where="ord", expected="one character", got=a[0])
                return ord(a[0])
            if not ok:
                raise DialError(line, "not a number", where="num", got=show(a[0], False), fix="check with is_num(...) first")
            return int(a[0])
        if name in ("push", "pop", "sort", "contains", "join"):
            want(0, list)
            if name == "push":
                a[0].append(a[1])
                return None
            if name == "pop":
                if not a[0]:
                    raise DialError(line, "empty list", where="pop", fix="check len(...) first")
                return a[0].pop()
            if name == "contains":
                return any(type(x) is type(a[1]) and x == a[1] for x in a[0])
            if name == "join":
                want(1, str)
                for x in a[0]:
                    if type(x) is not str:
                        self.bad(line, f, "list of str", x)
                return a[1].join(a[0])
            if len({type(x) for x in a[0]}) > 1 or a[0] and type(a[0][0]) not in (int, str):
                raise DialError(line, "type mismatch", where="sort", expected="a list of int or of str", got=show(a[0])[:60])
            return sorted(a[0])
        if name in ("keys", "has", "remove"):
            want(0, dict)
            if name == "keys":
                return sorted(a[0], key=lambda x: (type(x) is str, x))
            self.key(a[1], line, f)
            if name == "has":
                return a[1] in a[0]
            a[0].pop(a[1], None)
            return None
        if name == "split":
            want(0, str)
            want(1, str)
            return a[0].split(a[1]) if a[1] else list(a[0])
        want(0, str, list)
        want(1, int)
        want(2, int)
        n = len(a[0])
        if not 0 <= a[1] <= a[2] <= n:
            raise DialError(line, "index out of range", where="slice", expected=f"0 <= start <= end <= {n}", got=f"{a[1]}, {a[2]}", fix="check the length first")
        return a[0][a[1]:a[2]]


def angle(text):
    """list[int] -> list<int>, for text that is only types."""
    return text.replace("[", "<").replace("]", ">")


def render(text, on):
    """Turn the ‹t ...›, ‹n ...› and ‹c ...› marks on or off."""
    if "angle" in on:
        text = re.sub(r"‹t([^‹›]*)›", lambda m: "‹t" + angle(m.group(1)) + "›", text)
    for mark, feature in (("t", "types"), ("n", "needs"), ("c", "contracts")):
        text = re.sub(rf"‹{mark}([^‹›]*)›", (lambda m: m.group(1)) if feature in on else "", text)
    return text
