from langgraph.graph import END, START, StateGraph

from app.agents.retrieval import retrieve
from app.agents.review import review
from app.agents.supervisor import supervisor
from app.agents.test_gen import after_run, approval, report_tests, run_in_sandbox, write_tests
from app.state import State


builder = StateGraph(State)
builder.add_node("supervisor", supervisor)
builder.add_node("retrieval", retrieve)
builder.add_node("review", review)
builder.add_node("write_tests", write_tests)
builder.add_node("run_in_sandbox", run_in_sandbox)
builder.add_node("approval", approval)
builder.add_node("report_tests", report_tests)

builder.add_edge(START, "supervisor")
builder.add_conditional_edges(
    "supervisor",
    lambda state: state["next"],
    {"retrieval": "retrieval", "review": "review", "test_gen": "write_tests", "finish": END},
)
builder.add_edge("retrieval", "supervisor")
builder.add_edge("review", "supervisor")
builder.add_edge("write_tests", "run_in_sandbox")
builder.add_conditional_edges("run_in_sandbox", after_run, ["write_tests", "approval", "report_tests"])
builder.add_edge("report_tests", "supervisor")

def build_graph(checkpointer):
    return builder.compile(checkpointer=checkpointer)
