from langgraph.graph import END, START, StateGraph

from app.agents import pr_review
from app.agents.retrieval import retrieve
from app.agents.review import review
from app.agents.supervisor import supervisor
from app.agents.test_gen import (
    after_more, after_run, approval, report_tests, run_in_sandbox, run_more_tests, write_more_tests, write_tests,
)
from app.state import State


builder = StateGraph(State)
builder.add_node("supervisor", supervisor)
builder.add_node("retrieval", retrieve)
builder.add_node("review", review)
builder.add_node("write_tests", write_tests)
builder.add_node("run_in_sandbox", run_in_sandbox)
builder.add_node("write_more_tests", write_more_tests)
builder.add_node("run_more_tests", run_more_tests)
builder.add_node("approval", approval)
builder.add_node("report_tests", report_tests)

builder.add_node("load_files", pr_review.load_files)
builder.add_node("review_file", pr_review.review_file)
builder.add_node("combine", pr_review.combine)
builder.add_node("pr_approval", pr_review.pr_approval)
builder.add_node("post_review", pr_review.post_review)

builder.add_conditional_edges(
    START,
    lambda state: "load_files" if state.get("pull_request") else "supervisor",
    ["load_files", "supervisor"],
)
builder.add_conditional_edges(
    "supervisor",
    lambda state: state["next"],
    {"retrieval": "retrieval", "review": "review", "test_gen": "write_tests", "finish": END},
)
builder.add_edge("retrieval", "supervisor")
builder.add_edge("review", "supervisor")
builder.add_edge("write_tests", "run_in_sandbox")
builder.add_conditional_edges("run_in_sandbox", after_run, ["write_tests", "write_more_tests", "approval", "report_tests"])
builder.add_edge("write_more_tests", "run_more_tests")
builder.add_conditional_edges("run_more_tests", after_more, ["write_more_tests", "approval"])
builder.add_edge("report_tests", "supervisor")

# Pull requests.
builder.add_conditional_edges("load_files", pr_review.one_per_file, ["review_file", "combine"])
builder.add_edge("review_file", "combine")
builder.add_conditional_edges("combine", pr_review.after_combine, {"pr_approval": "pr_approval", "finish": END})
builder.add_edge("post_review", END)


def build_graph(checkpointer):
    return builder.compile(checkpointer=checkpointer)
