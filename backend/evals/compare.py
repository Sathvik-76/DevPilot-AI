# Do DevPilot's agents beat one well-written prompt? Makes real, paid Bedrock calls: about 120 to 200, for about $1.
# Usage: python -m evals.compare [--only NAME] [--missing]
#
# Every case has Java code with one planted bug, and the same code without it.
# - Code with the bug: both sides review it and write tests. Good tests fail here and pass on the correct code.
# - Correct code: both sides review it. Everything they call a real bug is a false alarm.
# Each side also counts as it was before its extra steps. That costs nothing more and shows what those steps are worth.
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from pathlib import Path
from threading import Semaphore
from unittest.mock import patch

from langgraph.checkpoint.memory import InMemorySaver

from app import llm
from app.agents import test_gen
from app.agents.review import review
from app.graph import build_graph
from app.sandbox import SandboxResult, run_tests
from evals import one_prompt
from evals.cases import CASES, Case
from evals.hard_cases import HARD_CASES
from evals.reviews import real_bugs, right_lines
from evals.run import score

FILE = Path(__file__).parent / "results" / "compare.json"
ALL_CASES = CASES + HARD_CASES
HARD = {case.name for case in HARD_CASES}
TASK = "review this code and write tests"
WAYS = ["one prompt", "one prompt, fixed if it doesn't compile", "agents, before extra tests", "agents"]
PRICES = {"claude-haiku-4-5": (1, 5), "claude-sonnet-4-6": (3, 15)}  # dollars per million tokens in and out

real_send = llm.send
calls: ContextVar[list] = ContextVar("calls")  # the model calls of the side that is running now, one list per thread
two_at_a_time = Semaphore(2)                   # more Java at once could make a small machine hit the time limit


def counted_send(job: str, request: dict) -> dict:
    start = time.perf_counter()
    response = real_send(job, request)
    used = response["usage"]
    calls.get().append({
        "model": request["modelId"], "seconds": time.perf_counter() - start,
        "tokens_in": used["inputTokens"], "tokens_out": used["outputTokens"],
    })
    return response


def sandbox(code: str, test_code: str, project_files=()) -> SandboxResult:
    with two_at_a_time:
        return run_tests(code, test_code, project_files)


def dollars(made: list[dict]) -> float:
    total = 0
    for call in made:
        price_in, price_out = next((p for model, p in PRICES.items() if model in call["model"]), (0, 0))
        total += call["tokens_in"] * price_in + call["tokens_out"] * price_out
    return total / 1_000_000


def version(test_code: str, status: str) -> dict:
    """What one side has at this moment, and what it paid for it so far."""
    made = calls.get()
    return {
        "test_code": test_code, "on_buggy": status, "calls": len(made),
        "tokens_in": sum(call["tokens_in"] for call in made), "tokens_out": sum(call["tokens_out"] for call in made),
        "model_seconds": round(sum(call["seconds"] for call in made), 1), "dollars": round(dollars(made), 6),
    }


def ask_one_prompt(code: str) -> tuple[str, list[dict]]:
    calls.set([])
    text, test_code = one_prompt.ask(TASK, code)
    result = sandbox(code, test_code)
    first = version(test_code, result.status)
    for _ in range(test_gen.MAX_ATTEMPTS - 1):
        if result.status != "test_compile_error":
            break
        test_code = one_prompt.repair(code, test_code, result.output)
        result = sandbox(code, test_code)
    return text, [first, version(test_code, result.status)]


def ask_agents(code: str) -> tuple[str, list[dict]]:
    calls.set([])
    graph, config = build_graph(InMemorySaver()), {"configurable": {"thread_id": "compare"}}
    # With a fixed plan the supervisor picks nothing. Its call is tiny, and evals.routing measures it.
    start = {"task": TASK, "code": code, "plan": ["review", "test_gen"], "plan_reason": "", "done": [], "results": []}
    first = None
    for step in graph.stream(start, config, stream_mode="updates"):
        if "run_in_sandbox" in step:  # the last one is the first version that compiles
            first = version(graph.get_state(config).values["test_code"], step["run_in_sandbox"]["test_status"])
    state = graph.get_state(config).values
    return state["results"][0].removeprefix("review: "), [first, version(state["test_code"], state["test_status"])]


def run_case(case: Case) -> dict:
    ways, reviews = {}, {}
    for side, ask in (("one prompt", ask_one_prompt), ("agents", ask_agents)):
        text, versions = ask(case.code)
        ways |= dict(zip([way for way in WAYS if way.startswith(side)], versions))
        reviews[side] = {"buggy": text}
    for way in ways.values():
        ran = way["on_buggy"] in ("passed", "test_failure")
        on_fixed = sandbox(case.fixed, way["test_code"]) if ran else SandboxResult("not_run", "")
        way["on_fixed"] = on_fixed.status
        way["outcome"] = score(way["on_buggy"], on_fixed.status)
        way["wrong_tests"] = len(on_fixed.failed)

    # Correct code. One prompt can't leave its tests out without becoming another prompt, so it writes them for nothing.
    # These calls are not part of the cost and speed above.
    calls.set([])
    reviews["one prompt"]["correct"] = one_prompt.ask(TASK, case.fixed)[0]
    reviews["agents"]["correct"] = review({"task": TASK, "code": case.fixed})["results"][0].removeprefix("review: ")
    for found in reviews.values():
        found["said_on_buggy"], found["said_on_correct"] = real_bugs(found["buggy"]), real_bugs(found["correct"])
        found["found_bug"] = bool(right_lines(case) & set(found["said_on_buggy"] or []))
    return {"case": case.name, "hard": case.name in HARD, "ways": ways, "reviews": reviews,
            "dollars_for_correct_code": round(dollars(calls.get()), 6)}


def summary(rows: list[dict]) -> dict:
    result = {}
    for way in WAYS:
        made = [row["ways"][way] for row in rows]
        result[way] = {
            "caught": sum(m["outcome"] == "caught" for m in made),
            "compiled": sum(m["on_buggy"] in ("passed", "test_failure") for m in made),
            "pass_on_correct_code": sum(m["on_fixed"] == "passed" for m in made),
            "wrong_tests": sum(m["wrong_tests"] for m in made),
            "calls": sum(m["calls"] for m in made),
            "dollars_per_case": round(sum(m["dollars"] for m in made) / len(made), 4),
            "model_seconds_per_case": round(sum(m["model_seconds"] for m in made) / len(made), 1),
        }
    for side in ("one prompt", "agents"):
        said = [row["reviews"][side] for row in rows]
        result[f"review of {side}"] = {
            "found_bug": sum(r["found_bug"] for r in said),
            "false_alarms": sum(len(r["said_on_correct"] or []) for r in said),
            "files_with_false_alarm": sum(bool(r["said_on_correct"]) for r in said),
            "unreadable": sum(r[key] is None for r in said for key in ("said_on_buggy", "said_on_correct")),
        }
    return result


def show(title: str, rows: list[dict]):
    if not rows:
        return
    result, total = summary(rows), len(rows)
    print(f"\n{title}, {total} cases")
    print(f"{'tests':42} caught  compiled  pass on correct  wrong tests  $ per case  model seconds")
    for way in WAYS:
        r = result[way]
        print(f"{way:42} {r['caught']:6}  {r['compiled']:8}  {r['pass_on_correct_code']:15}  {r['wrong_tests']:11}  "
              f"{r['dollars_per_case']:10.4f}  {r['model_seconds_per_case']:13}")
    print(f"{'review':42} found the bug  false alarms on correct code  unreadable")
    for side in ("one prompt", "agents"):
        r = result[f"review of {side}"]
        alarms = f"{r['false_alarms']} in {r['files_with_false_alarm']} files"
        print(f"{side:42} {r['found_bug']:13}  {alarms:>28}  {r['unreadable']:10}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=[case.name for case in ALL_CASES], help="run one case, without saving it")
    parser.add_argument("--missing", action="store_true", help="only run the cases that the saved file doesn't have yet")
    args = parser.parse_args()

    saved = json.loads(FILE.read_text(encoding="utf-8"))["cases"] if args.missing and FILE.exists() else []
    have = {row["case"]: row for row in saved}
    cases = [case for case in ALL_CASES if args.only in (None, case.name) and case.name not in have]
    run_tests(CASES[0].fixed, "class WarmUp {}")  # Docker can be slow to start its first container

    def attempt(case: Case) -> dict | None:
        try:
            row = run_case(case)
        except Exception as error:  # one failed call must not throw away the cases that are already paid for
            print(f"{case.name:25} ERROR {error}", flush=True)
            return None
        outcomes = [row["ways"][way]["outcome"] for way in (WAYS[1], WAYS[3])]
        print(f"{case.name:25} one prompt: {outcomes[0]:14} agents: {outcomes[1]}", flush=True)
        return row

    with patch.object(llm, "send", counted_send), patch.object(test_gen, "run_tests", sandbox), \
            ThreadPoolExecutor(4) as pool:
        have |= {row["case"]: row for row in pool.map(attempt, cases) if row}
    rows = [have[case.name] for case in ALL_CASES if case.name in have]
    if not rows:
        sys.exit("FAILED: no case finished")

    show("Small cases", [row for row in rows if not row["hard"]])
    show("Harder cases", [row for row in rows if row["hard"]])
    show("All", rows)
    differ = [
        row["case"] for row in rows
        if (row["ways"][WAYS[1]]["outcome"] == "caught") != (row["ways"][WAYS[3]]["outcome"] == "caught")
    ]
    print(f"\nOnly one side caught the bug in: {', '.join(differ) or 'no case'}. One or two cases can be chance.")
    spent = sum(row["ways"][way]["dollars"] for row in rows for way in (WAYS[1], WAYS[3]))
    spent += sum(row["dollars_for_correct_code"] for row in rows)
    print(f"paid for these cases: about ${spent:.2f}")

    if not args.only:
        FILE.parent.mkdir(exist_ok=True)
        models = {job: llm.model_for(job) for job in ("review", "test_gen")}
        result = {"models": models, "summary": summary(rows), "cases": rows}
        FILE.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"saved to {FILE}")
        if len(rows) < len(ALL_CASES):
            sys.exit("NOT COMPLETE: run it again with --missing. Finished cases are not paid for twice.")


if __name__ == "__main__":
    main()
