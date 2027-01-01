import pytest

from langdial import agent
from langdial.changes import CHANGES, STORE, script
from langdial.lang import Program, World, render
from langdial.tasks import SMALL, TASKS

CONDS = list(agent.CONDITIONS) + ["angle"]


def test_store_is_the_same_program_in_every_version():
    for seed in range(3):
        cmds = [c.replace("ALL", "300") for c in script("undo", seed, 40) if c != "undo"]
        results = []
        for c in CONDS:
            on = agent.features(c)
            results.append(Program(render(STORE, on), on).call("run", [cmds], World(clock=5), 10 ** 7))
        assert all(r == results[0] for r in results)


@pytest.mark.parametrize("cid", list(CHANGES))
def test_reference_change_passes_and_old_program_fails(cid):
    task = agent.BY_ID[cid]
    assert agent.score(task, "base", CHANGES[cid][1])["passed"]
    assert not agent.score(task, "base", "fn unused() { }")["passed"]


def test_counts():
    assert len(TASKS) == 30 and len(SMALL) == 20


class Fake:
    """Answers in plain text first, then uses the tool."""
    def __init__(self, *a):
        self.n, self.said = 0, []

    def step(self):
        self.n += 1
        return ([("1", "fn unused() { }")] if self.n == 2 else []), {"in": 1, "cached": 0, "out": 1}

    def reply(self, answers):
        pass

    def say(self, text):
        self.said.append(text)


def test_asks_once_for_the_tool(monkeypatch):
    monkeypatch.setattr(agent, "client_for", lambda m: Fake)
    r = agent.solve("gpt-6-luna", "base", "merge", 0)
    assert r["nudged"] and r["runs"] == 1 and not r["passed"]


def test_cut_off_tool_call_gets_an_answer():
    from types import SimpleNamespace as N
    c = agent.Claude.__new__(agent.Claude)
    c.items = [{"role": "assistant", "content": [N(type="thinking"), N(type="tool_use", id="a")]}]
    c.say("again")
    assert [b["type"] for b in c.items[-1]["content"]] == ["tool_result", "text"]
