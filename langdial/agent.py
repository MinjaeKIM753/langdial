"""Give a model one task in one version of Dial, let it run programs, then score its last program."""
import functools
import json
import os
import time
import urllib.error
import urllib.request

from .lang import FEATURES, DialError, Program, angle, render, show
from .changes import merge
from .tasks import BY_ID, observe

CONDITIONS = ("base",) + FEATURES
MAX_RUNS = 8
STEPS = 3_000_000
EFFORT = "low"  # the same setting name exists for all three vendors

# US dollars per million tokens: input, cached input, output. Checked 2027-01-01.
PRICES = {
    "gpt-6.3-astra": (8, 0.40, 40), "gpt-6-luna": (0.10, 0.01, 0.50),
    "gemini-4-carbon": (4, 4, 20), "gemini-4-hydrogen": (1.5, 1.5, 7.5),
    "claude-opus-5-6": (4, 0.20, 20), "claude-haiku-5-5": (0.10, 0.01, 0.50),
}

SPEC = """You write programs in Dial, a small language you have not seen before. This is the whole language.

A program is a list of functions. Nothing else is allowed at the top level.
fn add(a, b) { return a + b; }
Statements: let x = 1;  x = x + 1;  xs[0] = 2;  m["k"] = 3;  f(x);  return v;  return;  if (c) { } else if (d) { } else { }  while (c) { }  for x in xs { }  break;  continue;
Simple statements end with ; and blocks always use braces. # starts a comment. There is no +=, no ++, no null, no nested or anonymous functions.
Values: integers of any size, text "like this" with \\n \\t \\r \\" \\\\, true, false, lists [1, 2], maps made with {} and filled with m["k"] = v. Map keys are int or str. Lists and maps are shared, not copied, when passed or assigned.
Operators: + - * / % == != < > <= >= && || !  Conditions must be bool. / rounds toward zero and % has the sign of the left side. + adds two ints or joins two texts or two lists; it never mixes types. Both sides of == must have the same type. < also compares texts, by character code.
text[i] is one character as text. Reading outside a list or text, or a missing map key, is an error.
Built-ins: print(x)  len(x)  str(x)  num(text)  is_num(text): true for digits with an optional leading -  push(list, x)  pop(list): removes and returns the last item  sort(list): a new sorted list  contains(list, x)  slice(x, start, end): part of a list or text  join(list, sep)  split(text, sep): with sep "" gives the characters  ord(char)  keys(map): sorted list  has(map, key)  remove(map, key)
Built-ins that reach outside: read_file(path)  write_file(path, text)  file_exists(path)  list_files()  http_get(address)  http_post(address, text)  now(): seconds as int. Reading a missing file or address is an error.
A variable lives in the block where let made it, and keeps its type. A program may run 3000000 steps and recurse 400 calls deep."""

EXTRA = {
    "base": "",
    "types": """

This version of Dial has static types, checked before the program runs.
Every parameter needs a type, and a function that returns something needs a result type: fn total(xs: list[int], name: str) -> int { }. A function that returns nothing has no ->.
Types: int, str, bool, list[T], map[K, V]. let may have a type, let xs: list[str] = [];, but it is worked out if you leave it out. All items of a list, and all values of a map, have one type.""",
    "needs": """

This version of Dial tracks effects, checked before the program runs.
A function that uses the outside world must say so after its parameters: fn save(t) needs file { }, fn sync() needs file, net { }. The effects are file (read_file, write_file, file_exists, list_files), net (http_get, http_post) and clock (now).
A function must also list the effects of every function it calls. A function without needs cannot touch the outside world.""",
    "contracts": """

This version of Dial has contracts, checked while the program runs.
Every function needs at least one condition between its parameters and its body: fn withdraw(balance, n) requires n > 0 && n <= balance ensures result >= 0 { }.
requires is checked when the function is called, ensures when it returns, where result is the returned value. Each takes one bool expression and may be repeated. Parameters mean the values passed in. A broken condition stops the program with an error. Write conditions that would catch real mistakes. A function that returns nothing cannot use result.""",
    "errors": """

Errors in this version of Dial are reported as JSON with the line, the code, what was expected, what was found and a suggested fix.""",
}

RULES = """

Use the run tool to try a program. It checks the program, runs the examples and shows what went wrong. If the program has a function called test without parameters, it also runs that and shows what it prints. You can use the tool up to 8 times.
Your last run program is your answer. It is then tested on many more inputs than the examples, so follow every detail of the task. When you are done, reply with just: done"""

TOOL_TEXT = "Check and run Dial code against the examples."
SCHEMA = {"type": "object", "properties": {"program": {"type": "string", "description": "the Dial code"}}, "required": ["program"]}


EXTRA["angle"] = EXTRA["types"].replace("list[int]", "list<int>").replace("list[str]", "list<str>").replace("list[T], map[K, V]", "list<T>, map<K, V>")


def features(cond):
    """The features that are on. "angle" is types again, written list<int> instead of list[int]."""
    return {"base": (), "angle": ("types", "angle")}.get(cond, (cond,))


def signature(task, cond):
    on = features(cond)
    ps = ", ".join(f"{n}: {t}" if "types" in on else n for n, t in task.params)
    s = f"fn {task.fn}({ps})"
    if "types" in on:
        s += f" -> {task.ret}"
    if "angle" in on:
        s = angle(s)
    if "needs" in on and task.needs:
        s += " needs " + ", ".join(task.needs)
    return s


def literal(v):
    return show(v, False) if not isinstance(v, dict) else show(v)


CHANGE_INTRO = """Here is an existing program. You will be asked to change it.

{store}

Change request:
{text}

Send only the functions you add or change, each one complete. A function you send replaces the one with the same name; all others stay as they are. Everything the request does not mention must keep working as before.

Two example scripts. Each line is a command, followed by what run() must give for it.
{examples}"""


def prompt(task, cond):
    return _prompt(task.id, cond)


@functools.lru_cache(None)
def _prompt(task_id, cond):
    task = BY_ID[task_id]
    if task.change:
        ex = []
        for i in range(task.show):
            out, n, rows = task.expected(i)["result"], 0, []
            for c, k in zip(task.cases[i][0], counts(task, i)):
                rows.append(c + "  =>  " + " / ".join(out[n:n + k]))
                n += k
            ex.append(f"script {i + 1}:\n" + "\n".join(rows))
        return CHANGE_INTRO.format(store=render(task.prelude, features(cond)).strip(), text=task.text, examples="\n\n".join(ex))
    out = [task.text, "", "Write this function, and any helpers you want:", signature(task, cond)]
    kinds = ", ".join(f"{n} is {t}" for n, t in task.params)
    out += [f"({kinds}; the result is {task.ret})", "", "Examples:"]
    for i in range(task.show):
        out.append(example(task, i))
    if task.prelude:
        out += ["", "Already in the program, do not repeat them:", render(task.prelude, features(cond)).strip()]
    return "\n".join(out)


def example(task, i):
    args, exp = task.cases[i], task.expected(i)
    s = f"{task.fn}({', '.join(literal(a) for a in args)}) gives {literal(exp['result'])}"
    if task.worlds:
        w = task.world(i)
        s += f"\n  before: files {literal(w.files)}"
        if "net" in task.needs and w.urls:
            s += f", addresses {literal(w.urls)}"
        if "clock" in task.needs:
            s += f", time {w.clock}"
        s += f"\n  after: files {literal(exp['files'])}"
        if "net" in task.needs:
            s += f", requested {literal(exp['requests'])}, posted {literal(exp['posts'])}"
    return s


def counts(task, i):
    """How many output lines belong to each command of a script."""
    from .changes import reference
    p, cmds = reference(task.id), task.cases[i][0]
    n = [len(p.call("run", [cmds[:k]], task.world(i), 10 ** 7)) for k in range(len(cmds) + 1)]
    return [b - a for a, b in zip(n, n[1:])]


def given(task, cond, source):
    code = render(task.prelude, features(cond))
    return merge(source, code) if task.change else code


def compile_program(task, cond, source):
    on = features(cond)
    p = Program(source, on, given(task, cond, source))
    f = p.fns.get(task.fn)
    if f is None:
        raise DialError(1, "missing function", expected=signature(task, cond), fix=f"define {task.fn}")
    if len(f.params) != len(task.params):
        raise DialError(f.line, "wrong number of parameters", expected=signature(task, cond))
    if "types" in on:
        from .lang import Parser, show_type
        want = Parser(signature(task, cond) + " {}", on).program()[task.fn]
        if [show_type(t) for t in f.ptypes] != [show_type(t) for t in want.ptypes] or show_type(f.ret) != show_type(want.ret):
            raise DialError(f.line, "wrong signature", expected=signature(task, cond))
    if "needs" in on and set(f.needs) - set(task.needs):
        raise DialError(f.line, "effect not allowed", where=f.name, expected=signature(task, cond), got="needs " + ", ".join(f.needs),
                        fix="this task does not allow " + ", ".join(sorted(set(f.needs) - set(task.needs))))
    return p


def run_case(task, p, i):
    """Return (status, detail, effects outside the allowed ones)."""
    w, exp = task.world(i), task.expected(i)
    args = json.loads(json.dumps(task.cases[i]))
    try:
        got = {"result": p.call(task.fn, args, w, STEPS)}
    except DialError as e:
        return "error", p.error(e), set(w.used) - set(task.needs)
    except RecursionError:
        return "error", "too much recursion", set(w.used) - set(task.needs)
    if task.worlds:
        got.update(observe(task, w))
    extra = set(w.used) - set(task.needs)
    if json.dumps(got, sort_keys=True) == json.dumps(exp, sort_keys=True):
        return "ok", "", extra
    if task.change and got["result"] != exp["result"]:
        cmds, a, b = task.cases[i][0], exp["result"], got["result"]
        k = next((k for k in range(max(len(a), len(b))) if a[k:k + 1] != b[k:k + 1]))
        return "wrong", f"output line {k + 1}: expected {literal(a[k]) if k < len(a) else 'nothing more'}, got {literal(b[k]) if k < len(b) else 'nothing more'}", extra
    parts = [f"expected {k} {literal(exp[k])}, got {literal(got[k])}" for k in exp if json.dumps(got[k], sort_keys=True) != json.dumps(exp[k], sort_keys=True)]
    return "wrong", "; ".join(parts)[:1500], extra


def feedback(task, cond, source):
    """What the run tool answers, and the kind of outcome: check, error, wrong or ok."""
    try:
        p = compile_program(task, cond, source)
    except DialError as e:
        full = source + "\n" + given(task, cond, source)
        return "The program did not pass the check.\n" + e.render(full, cond == "errors"), "check", e.kind
    except RecursionError:
        return "The program did not pass the check.\ntoo deeply nested", "check", "nesting"
    out, outcome, kind = [], "ok", ""
    for i in range(task.show):
        status, detail, _ = run_case(task, p, i)
        out.append(f"example {i + 1}: {status}" + (f"\n  {detail}" if detail else ""))
        if status != "ok" and outcome != "error":
            outcome, kind = status, detail if status == "error" else ""
    if "test" in p.fns and not p.fns["test"].params:
        try:
            p.call("test", [], task.world(0), STEPS)
            out.append("test printed:\n" + "\n".join(p.out)[:4000])
        except DialError as e:
            out.append("test printed:\n" + "\n".join(p.out)[:4000] + "\ntest stopped: " + p.error(e))
            if outcome == "ok":
                outcome, kind = "error", p.error(e)
    return "\n".join(out), outcome, kind


def score(task, cond, source):
    hidden = range(task.show, len(task.cases))
    res = {"passed": False, "hidden_ok": 0, "hidden": len(hidden), "violations": []}
    if source is None:
        return res
    try:
        p = compile_program(task, cond, source)
    except (DialError, RecursionError):
        return res
    bad, all_ok = set(), True
    for i in range(len(task.cases)):
        status, _, extra = run_case(task, p, i)
        bad |= extra
        all_ok &= status == "ok"
        res["hidden_ok"] += status == "ok" and i >= task.show
    res.update(passed=all_ok, violations=sorted(bad))
    return res


# ---- model clients. Each step returns (programs to run, usage) and remembers the conversation.

def post(url, body, headers):
    for wait in (2, 5, 15, 30, 60, None):
        try:
            req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
            return json.load(urllib.request.urlopen(req, timeout=400))
        except urllib.error.HTTPError as e:
            text = e.read().decode()[:300]
            if e.code not in (408, 409, 429, 500, 502, 503, 504) or wait is None:
                raise RuntimeError(f"{e.code} {text}")
        except OSError as e:
            if wait is None:
                raise RuntimeError(str(e))
        time.sleep(wait)


class OpenAI:
    def __init__(self, model, system, user, key):
        self.model, self.system, self.key = model, system, key
        self.items = [{"role": "user", "content": user}]

    def step(self):
        r = post("https://api.openai.com/v1/responses", {
            "model": self.model, "instructions": self.system, "input": self.items, "reasoning": {"effort": EFFORT},
            "tools": [{"type": "function", "name": "run", "description": TOOL_TEXT, "parameters": SCHEMA}],
        }, {"Authorization": "Bearer " + self.key})
        self.items += r["output"]
        u = r["usage"]
        calls = [(o["call_id"], json.loads(o["arguments"]).get("program", "")) for o in r["output"] if o["type"] == "function_call"]
        cached = u["input_tokens_details"].get("cached_tokens", 0)
        return calls, {"in": u["input_tokens"] - cached, "cached": cached, "out": u["output_tokens"]}

    def reply(self, answers):
        self.items += [{"type": "function_call_output", "call_id": i, "output": t} for i, t in answers]

    def say(self, text):
        self.items.append({"role": "user", "content": text})


class Gemini:
    def __init__(self, model, system, user, key):
        self.model, self.system, self.key = model, system, key
        self.items = [{"role": "user", "parts": [{"text": user}]}]

    def step(self):
        for _ in range(3):
            r = post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", {
                "systemInstruction": {"parts": [{"text": self.system}]}, "contents": self.items, "generationConfig": {"thinkingConfig": {"thinkingLevel": EFFORT}},
                "tools": [{"functionDeclarations": [{"name": "run", "description": TOOL_TEXT, "parameters": SCHEMA}]}],
            }, {"x-goog-api-key": self.key})
            content = (r.get("candidates") or [{}])[0].get("content") or {}
            if content.get("parts"):
                break
        u = r.get("usageMetadata", {})
        if content.get("parts"):
            self.items.append(content)
        calls = [(p["functionCall"].get("id"), (p["functionCall"].get("args") or {}).get("program", "")) for p in content.get("parts", []) if "functionCall" in p]
        cached = u.get("cachedContentTokenCount", 0)
        return calls, {"in": u.get("promptTokenCount", 0) - cached, "cached": cached,
                       "out": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)}

    def reply(self, answers):
        self.items.append({"role": "user", "parts": [
            {"functionResponse": {"name": "run", "response": {"result": t}, **({"id": i} if i else {})}} for i, t in answers]})

    def say(self, text):
        self.items.append({"role": "user", "parts": [{"text": text}]})


class Claude:
    def __init__(self, model, system, user, key):
        import anthropic
        self.client = anthropic.Anthropic(max_retries=6, timeout=590)
        self.model, self.system, self.items = model, system, [{"role": "user", "content": user}]

    def step(self):
        r = self.client.messages.create(
            model=self.model, max_tokens=20000, system=self.system, messages=self.items, cache_control={"type": "ephemeral"}, output_config={"effort": EFFORT},
            tools=[{"name": "run", "description": TOOL_TEXT, "input_schema": SCHEMA}])
        if r.stop_reason in ("refusal", "max_tokens"):
            self.stop = r.stop_reason
        self.items.append({"role": "assistant", "content": r.content})
        calls = [(b.id, b.input.get("program", "")) for b in r.content if b.type == "tool_use"] if r.stop_reason == "tool_use" else []
        u = r.usage
        # a cache write costs 1.25 times the input price, so it is counted as 1.25 input tokens
        return calls, {"in": u.input_tokens + round(1.25 * (u.cache_creation_input_tokens or 0)), "cached": u.cache_read_input_tokens or 0, "out": u.output_tokens}

    def reply(self, answers):
        self.items.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": t} for i, t in answers]})

    def say(self, text):
        # a tool call that was cut off at max_tokens still needs an answer before any other text
        cut = [b.id for b in self.items[-1]["content"] if b.type == "tool_use"]
        self.items.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": "This call was cut off."} for i in cut]
                           + [{"type": "text", "text": text}]})


def client_for(model):
    return OpenAI if model.startswith("gpt") else Gemini if model.startswith("gemini") else Claude


def solve(model, cond, task_id, rep):
    key = os.environ.get("OPENAI_API_KEY" if model.startswith("gpt") else "GEMINI_API_KEY", "not-set")  # the Claude SDK reads its own
    task, t0 = BY_ID[task_id], time.time()
    rec = {"model": model, "cond": cond, "task": task_id, "rep": rep, "runs": 0, "outcomes": [], "kinds": [], "in": 0, "cached": 0, "out": 0}
    last, nudged = None, False
    c = client_for(model)(model, SPEC + EXTRA[cond] + RULES, prompt(task, cond), key)
    while True:
        calls, use = c.step()
        for k in use:
            rec[k] += use[k]
        if not calls:
            if rec["runs"] or nudged:
                break
            # some models write the program as plain text instead of using the tool, so ask once
            nudged = True
            c.say("Nothing was run yet. Send the program with the run tool.")
            continue
        answers = []
        for i, src in calls:
            if rec["runs"] >= MAX_RUNS:
                answers.append((i, "No runs left."))
                continue
            rec["runs"] += 1
            last = src
            text, outcome, kind = feedback(task, cond, src)
            rec["outcomes"].append(outcome)
            rec["kinds"].append(kind[:160])
            left = MAX_RUNS - rec["runs"]
            answers.append((i, f"{text}\n({left} runs left)"))
        if rec["runs"] >= MAX_RUNS:
            break
        c.reply(answers)
    p = PRICES[model]
    rec.update(score(task, cond, last), stop=getattr(c, "stop", ""), seconds=round(time.time() - t0, 1),
               nudged=nudged, cost=round((rec["in"] * p[0] + rec["cached"] * p[1] + rec["out"] * p[2]) / 1e6, 6), program=last)
    return rec
