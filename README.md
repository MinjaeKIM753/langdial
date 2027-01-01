![langdial: which language features help an AI write correct code?](header.png)

# langdial

New programming languages for AI agents promise that types, effects, contracts or better error messages make the agent write better code. langdial tests that claim one feature at a time. It has one small language, Dial, and every feature is a switch. The tasks, the hidden tests and the prompt stay the same, and only the switch moves.

Six current models from OpenAI, Google and Anthropic were measured on 2027-01-01, in 5,097 runs.

## What came out

![Change in pass rate per feature for gpt-6-luna and claude-haiku-5-5](chart.svg)

1. **No feature made any model solve clearly more tasks.** The four larger models already solve 92 to 100% of the change requests without any feature, so there was little left to gain.
2. **Types made the smallest model worse.** gpt-6-luna went from 50% to 18% of the change requests solved. Almost half of its final answers with types were shorter than 400 characters, often a stub such as `return [];`, against about a quarter without types.
3. **How a feature is written matters too.** With `list[int]`, gpt-6-luna kept closing the bracket wrongly (`list[str>`) and had 141 syntax errors in 200 runs. With `list<int>` there were 9. The loss went from 33 to 17 points. This mistake is in no final program of the other five models.
4. **Types cost more without solving more on three other models:** 11% more on gpt-6.3-astra, 18% on gemini-4-hydrogen and 19% on claude-haiku-5-5.
5. **Detailed errors saved money where a model often fails the check.** On the small programs, claude-haiku-5-5 went from 1.6 to 0.7 failed checks per run and cost 26% less, with the same pass rate.
6. **No run used files or the network where the task did not ask for it**, with or without the effect switch. The tasks did not tempt the models to do so, so this says little about safety.

## The switches

![What each switch does: with no feature a wrong call just runs, types and effects stop it before it runs, contracts stop it while it runs, detailed errors say how to fix it](images/switches.png)

<details>
<summary>The same as text</summary>

| Switch | What it adds | Example |
|---|---|---|
| base | nothing | `fn pay(id, amount) { ... }` |
| types | static types, checked before running | `fn pay(id: str, amount: int) -> str { ... }` |
| needs | a function must declare files, network or clock | `fn mail(name, text) needs net { ... }` |
| contracts | conditions checked while running | `fn pay(id, amount) requires amount > 0 { ... }` |
| errors | errors as JSON with line, code, cause and a fix | `{"line": 3, "error": "syntax error", "expected": "]", "fix": "put ']' before this"}` |

</details>

Without the errors switch the model sees one short line, such as `line 3: syntax error`.

## Results on the change requests

Ten requests such as "add undo", "merge two customers" or "add bundles" on a shop program of about 50 functions. The model sees two example scripts and is then graded on 16 hidden ones. Each box is the share of runs that passed all of them.

![Tasks solved by six models with each feature. Only types on gpt-6-luna, 50% to 18%, is clearly worse](images/solved.png)

![Cost per run with each feature. Types cost clearly more on gpt-6.3-astra, gemini-4-hydrogen and claude-haiku-5-5](images/cost.png)

A colored box means the 95% interval does not cross 0. With this many comparisons one or two of those can still be chance.

<details>
<summary>All numbers as text</summary>

| Model | runs per switch | base | types | needs | contracts | errors |
|---|---|---|---|---|---|---|
| gpt-6.3-astra | 50 | 100% | 100% [0, 0] | 100% [0, 0] | 100% [0, 0] | 100% [0, 0] |
| claude-opus-5-6 | 50 | 100% | 100% [0, 0] | 100% [0, 0] | 100% [0, 0] | 100% [0, 0] |
| gemini-4-carbon | 30 | 100% | 97% [-13, 0] | 100% [0, 0] | 97% [-13, 0] | 100% [0, 0] |
| gemini-4-hydrogen | 50 | 92% | 92% [-6, +6] | 90% [-10, +4] | 92% [-8, +10] | 96% [0, +14] |
| claude-haiku-5-5 | 200 | 88% | 83% [-14, +4] | 88% [-6, +6] | 88% [-7, +9] | 86% [-10, +6] |
| gpt-6-luna | 199 | 50% | **18% [-52, -13]** | 53% [-10, +15] | 43% [-23, +7] | 54% [-8, +15] |

Cost against base, with every input token at full price:

| Model | base, per run | types | needs | contracts | errors |
|---|---|---|---|---|---|
| gpt-6.3-astra | $0.1508 | **+11% [+4, +21]** | +1% [-3, +5] | **+5% [0, +9]** | -1% [-6, +5] |
| claude-opus-5-6 | $0.1698 | 0% [-12, +12] | -12% [-25, +1] | +17% [-4, +39] | -7% [-20, +6] |
| gemini-4-carbon | $0.3388 | +6% [-12, +29] | +6% [-12, +27] | +11% [-7, +37] | -12% [-26, +2] |
| gemini-4-hydrogen | $0.0746 | **+18% [0, +38]** | -1% [-14, +13] | +7% [-9, +24] | +6% [-5, +19] |
| claude-haiku-5-5 | $0.0085 | **+19% [+3, +35]** | **+24% [+3, +44]** | +13% [-3, +27] | +4% [-8, +16] |
| gpt-6-luna | $0.0038 | +6% [-8, +20] | +12% [0, +26] | +9% [-5, +25] | +3% [-7, +15] |

Brackets are the 95% interval of the difference from base (in points for solved tasks, in percent for cost), from resampling tasks and runs. Bold means the interval does not cross 0. With this many comparisons one or two of those can still be chance.

</details>

### The 20 small programs

CSV and JSON parsing, a spreadsheet, a template engine, a small virtual machine and similar. In a short trial without features, gpt-6.3-astra and gemini-4-hydrogen solved all 20 and gemini-4-carbon 16 of 17, so only the two cheapest models were run in full.

![Small programs solved by claude-haiku-5-5 and gpt-6-luna. No clear difference](images/small-solved.png)

![Cost on small programs. Detailed errors made claude-haiku-5-5 26% cheaper](images/small-cost.png)

<details>
<summary>All numbers as text</summary>

| Model | runs per switch | base | types | needs | contracts | errors |
|---|---|---|---|---|---|---|
| claude-haiku-5-5 | 100 | 92% | 87% [-14, +3] | 87% [-15, +5] | 89% [-12, +5] | 92% [-6, +6] |
| gpt-6-luna | 200 | 67% | 65% [-12, +7] | 72% [-4, +15] | 62% [-17, +5] | 70% [-7, +12] |

| Model | base, per run | types | needs | contracts | errors |
|---|---|---|---|---|---|
| claude-haiku-5-5 | $0.0062 | +14% [-2, +36] | 0% [-13, +17] | 0% [-18, +24] | **-26% [-35, -11]** |
| gpt-6-luna | $0.0017 | **+22% [+5, +40]** | +4% [-6, +16] | **+23% [+6, +40]** | +4% [-8, +17] |

</details>

## Method

- **A language no model has seen.** Dial was written for this test, so a model cannot lean on memory. The prompt explains it in about 350 words.
- **Same program, same behaviour.** The shop program is generated from one source for all switches, and a test checks that every version gives identical output.
- **A run.** The model gets one tool that checks and runs its code against the two examples, up to 8 times. Its last program is graded.
- **Files, network and clock are fakes** inside the interpreter. Model code never touches the real machine.
- **Settings.** Low reasoning effort for all models. Each task was repeated 20 times per switch for the two small models, 5 times for gpt-6.3-astra, claude-opus-5-6 and gemini-4-hydrogen, and 3 times for gemini-4-carbon.

### A trap worth knowing

Small models sometimes write the program as plain chat text and never call the tool. In the first pass that counted as a failure, and claude-haiku-5-5 seemed to lose 17 points with types. After asking once to use the tool, the gap was 4 points, which may be chance. Types did not make its code clearly worse. They made it forget the tool more often (46 of 200 runs against 13). Both small models were run again this way. The first pass is kept in `results/first-luna` and `results/first-haiku`.

### Limits

- Programs are at most about 325 lines. Types may pay off in larger code bases, where a model cannot read everything.
- One language with one syntax for most features. Finding 3 shows that syntax alone can move the result.
- Ten change tasks give wide intervals. Effects under about 10 points would not show on the small models.
- Two scripts of the bundle task change the weight of a part after the bundle was made. gemini-4-hydrogen nearly always misses this, with every switch.
- A few requests to gpt-6-luna were refused by OpenAI's prompt filter and are missing (3 of 2,400).

## How it differs from earlier work

![What earlier studies looked at and what the AI had to do in each](images/related.png)

Sources: [Type-Error Ablation and AI Coding Agents](https://arxiv.org/abs/2606.01522), [Evil Martians on type errors](https://evilmartians.com/chronicles/type-errors-cost-our-coding-agents-under-one-percent-of-their-time), [ETAS](https://arxiv.org/abs/2607.17780).

<details>
<summary>The same as text</summary>

| Work | What it compares |
|---|---|
| [Type-Error Ablation and AI Coding Agents](https://arxiv.org/abs/2606.01522) | four levels of type error detail, repairing programs with one planted error |
| [Evil Martians on type errors](https://evilmartians.com/chronicles/type-errors-cost-our-coding-agents-under-one-percent-of-their-time) | JavaScript and TypeScript, and Ruby with and without type tools, on real repositories |
| [ETAS](https://arxiv.org/abs/2607.17780) | a language with effect types for agent systems, without a coding comparison |
| langdial | four features, one at a time, in the same unseen language, with six models |

</details>

The Evil Martians study also found no gain in solved tasks from types in Ruby, on real code.

## Run it

Python 3.10 or newer, no packages needed for OpenAI and Gemini. Claude needs `pip install anthropic`.

```bash
python analyze.py                 # the tables, from the stored runs
python chart.py                   # chart.svg
python images.py                  # images/, needs Node with Playwright
python -m pytest -q tests         # needs pytest
OPENAI_API_KEY=... python bench.py --models gpt-6-luna --tasks undo merge --reps 2 --out my.jsonl --budget 1
```

`bench.py` stops starting new runs at the budget, and a stopped run continues where it was. The Claude runs were made by `.github/workflows/claude.yml` with a repository secret.

### Files

- `langdial/lang.py`: the Dial language with its switches
- `langdial/tasks.py`, `changes.py`, `store.dial`: the 30 tasks, hidden tests and the shop program
- `langdial/agent.py`: prompts, model clients, grading
- `results/*.jsonl`: every run with its program, tokens and cost
