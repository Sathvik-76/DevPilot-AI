from langgraph.graph import END, START, StateGraph

from app.agents import pr_review
from app.agents.debug import after_try, find_cause, report_fix, try_fix
from app.agents.docs import write_docs
from app.agents.retrieval import retrieve
from app.agents.review import review
from app.agents.supervisor import supervisor
from app.agents.test_gen import (
    after_more, after_run, approval, report_tests, run_in_sandbox, run_more_tests, write_more_tests, write_tests,
)
from app.report import save_report
from app.state import State
from app.tracing import Trace, traced

# One line about a step, for the timeline on the web page. Steps that are not listed show only their name.
DETAILS = {
    "retrieval": lambda state, update: update.get("results", [""])[0].removeprefix("retrieval: "),
    "try_fix": lambda state, update: update.get("debug", {}).get("status", ""),
    "run_in_sandbox": lambda state, update: update.get("test_status", ""),
    "run_more_tests": lambda state, update: {True: "reached_more", False: "nothing_new"}.get(update.get("gained"), ""),
    "review_file": lambda work, update: work["file"]["path"],
}

builder = StateGraph(State, context_schema=Trace)


def add_step(name: str, node):
    builder.add_node(name, traced(name, node, DETAILS.get(name, lambda state, update: "")))


add_step("supervisor", supervisor)
add_step("retrieval", retrieve)
add_step("review", review)
add_step("find_cause", find_cause)
add_step("try_fix", try_fix)
add_step("report_fix", report_fix)
add_step("write_docs", write_docs)
add_step("write_tests", write_tests)
add_step("run_in_sandbox", run_in_sandbox)
add_step("write_more_tests", write_more_tests)
add_step("run_more_tests", run_more_tests)
add_step("approval", approval)
add_step("report_tests", report_tests)

add_step("load_files", pr_review.load_files)
add_step("review_file", pr_review.review_file)
add_step("combine", pr_review.combine)
add_step("pr_approval", pr_review.pr_approval)
add_step("post_review", pr_review.post_review)

builder.add_conditional_edges(
    START,
    lambda state: "load_files" if state.get("pull_request") else "supervisor",
    ["load_files", "supervisor"],
)
builder.add_conditional_edges(
    "supervisor",
    lambda state: state["next"],
    {
        "retrieval": "retrieval", "review": "review", "debug": "find_cause", "docs": "write_docs",
        "test_gen": "write_tests", "finish": "save_report",
    },
)
builder.add_edge("retrieval", "supervisor")
builder.add_edge("review", "supervisor")
builder.add_edge("find_cause", "try_fix")
builder.add_conditional_edges("try_fix", after_try, ["find_cause", "report_fix"])
builder.add_edge("report_fix", "supervisor")
builder.add_edge("write_docs", "supervisor")
builder.add_edge("write_tests", "run_in_sandbox")
builder.add_conditional_edges("run_in_sandbox", after_run, ["write_tests", "write_more_tests", "approval", "report_tests"])
builder.add_edge("write_more_tests", "run_more_tests")
builder.add_conditional_edges("run_more_tests", after_more, ["write_more_tests", "approval"])
builder.add_edge("report_tests", "supervisor")

# Pull requests.
builder.add_conditional_edges("load_files", pr_review.one_per_file, ["review_file", "combine"])
builder.add_edge("review_file", "combine")
builder.add_conditional_edges("combine", pr_review.after_combine, {"pr_approval": "pr_approval", "finish": "save_report"})
builder.add_edge("post_review", "save_report")

# Every run ends here.
add_step("save_report", save_report)
builder.add_edge("save_report", END)


def build_graph(checkpointer):
    return builder.compile(checkpointer=checkpointer)
