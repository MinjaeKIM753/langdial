import pytest

from langdial.lang import DialError, Program, World


def run(src, on=(), fn="f", args=(), world=None):
    return Program(src, on).call(fn, list(args), world or World(), 100000)


def kind(src, on=(), args=()):
    with pytest.raises(DialError) as e:
        run(src, on, args=args)
    return e.value.kind


def test_plain():
    assert run('fn f(n) { let out = []; for x in [3, 1, 2] { if (x < n) { push(out, x * 2); } } return sort(out); }', args=[3]) == [2, 4]
    assert run('fn f() { return 0 - 7 / 2; }') == -3


def test_types():
    good = "fn f(xs: list[int]) -> int { let m: map[str, list[int]] = {}; return len(xs); }"
    assert run(good, ("types",), args=[[1]]) == 1
    assert run(good.replace("[", "<").replace("]", ">"), ("types", "angle"), args=[[1]]) == 1
    assert kind('fn f() -> int { return "a"; }', ("types",)) == "type mismatch"
    assert kind("fn f(xs: list[int>) -> int { return 1; }", ("types",)) == "syntax error"


def test_effects():
    src = 'fn f() { return read_file("a"); }'
    assert run(src, world=World(files={"a": "hi"})) == "hi"
    with pytest.raises(DialError):
        run(src, ("needs",))
    assert run(src.replace("()", "() needs file", 1), ("needs",), world=World(files={"a": "hi"})) == "hi"


def test_contracts():
    src = "fn f(n) requires n > 0 ensures result > n { return n * 2; }"
    assert run(src, ("contracts",), args=[2]) == 4
    with pytest.raises(DialError):
        run(src, ("contracts",), args=[0])


def test_error_styles():
    with pytest.raises(DialError) as e:
        run("fn f() { return g(); }")
    assert e.value.render("fn f() { return g(); }", False) == "line 1: unknown function"
    assert '"fix"' in e.value.render("fn f() { return g(); }", True)
