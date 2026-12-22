# Starts a run, then kills this process in the middle of it. Usage: python -m tests.crash_run <run_id>
import os
import sys

from app import llm
from app.agents import supervisor, test_gen
from app.db import open_db
from app.graph import build_graph
from tests.fakes import pick_agents

llm.ask = lambda job, system_prompt, prompt, **options: "reply from before the crash"
supervisor.pick_agents = pick_agents
test_gen.run_tests = lambda code, test_code, project_files=(): os._exit(1)  # like pulling the plug

with open_db() as (pool, saver):
    build_graph(saver).invoke(
        {"task": "review and write tests", "code": "class A {}", "done": [], "results": []},
        {"configurable": {"thread_id": sys.argv[1]}},
        durability="sync",
    )