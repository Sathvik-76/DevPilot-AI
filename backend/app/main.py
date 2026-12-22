import logging
import uuid
from contextlib import asynccontextmanager

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field, model_validator

from app import code_index, llm
from app.db import open_db, run_lock
from app.graph import build_graph

# Shows which model did which job, and how many tokens it used.
logging.basicConfig()
logging.getLogger("devpilot").setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with open_db() as (pool, saver):
        code_index.setup()
        app.state.pool = pool
        app.state.graph = build_graph(saver)
        yield


app = FastAPI(title="DevPilot AI", lifespan=lifespan)


class RunRequest(BaseModel):
    task: str
    code: str
    project: str | None = None  # an indexed project this code belongs to


class Project(BaseModel):
    files: dict[str, str] = Field(min_length=1, max_length=500)  # path -> Java code. The limit caps the cost.


class Decision(BaseModel):
    approved: bool
    feedback: str = ""

    @model_validator(mode="after")
    def rejection_needs_feedback(self):
        if not self.approved and not self.feedback.strip():
            raise ValueError("feedback is required when approved is false")
        return self


class RunResponse(BaseModel):
    run_id: str
    status: str                   # waiting_for_approval, unfinished or finished
    plan: list[str]               # the agents the supervisor picked
    plan_reason: str              # why, in its own words
    agents_run: list[str]
    results: list[str]
    approval: dict | None = None  # what the human has to decide on


def config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def describe(run_id: str) -> RunResponse:
    saved = app.state.graph.get_state(config(run_id))
    if not saved.values:
        raise HTTPException(404, "No run with this id")
    if saved.interrupts:
        status = "waiting_for_approval"
    elif saved.next:
        status = "unfinished"  # still running, or it crashed
    else:
        status = "finished"
    return RunResponse(
        run_id=run_id,
        status=status,
        plan=saved.values.get("plan", []),
        plan_reason=saved.values.get("plan_reason", ""),
        agents_run=saved.values["done"],
        results=saved.values["results"],
        approval=saved.interrupts[0].value if saved.interrupts else None,
    )


def advance(run_id: str, graph_input, expected: str | None = None) -> RunResponse:
    with run_lock(app.state.pool, run_id) as locked:
        if not locked:
            raise HTTPException(409, "This run is already in progress")
        if expected:
            status = describe(run_id).status
            if status != expected:
                raise HTTPException(409, f"This run is {status}, not {expected}")
        try:
            # "sync" saves each step before the next one starts.
            app.state.graph.invoke(graph_input, config(run_id), durability="sync")
        except (BotoCoreError, ClientError) as error:
            raise HTTPException(502, f"Run {run_id} stopped, resume it later. Bedrock said: {error}")
        except llm.BadReply as error:
            raise HTTPException(502, f"Run {run_id} stopped, resume it later. {error}")
        return describe(run_id)


@app.put("/projects/{name}")
def index_project(name: str, project: Project) -> dict:
    try:
        return code_index.index_project(name, project.files)
    except (BotoCoreError, ClientError) as error:
        raise HTTPException(502, f"Nothing was indexed. Bedrock said: {error}")


@app.post("/runs")
def start_run(request: RunRequest) -> RunResponse:
    graph_input = {"task": request.task, "code": request.code, "done": [], "results": []}
    if request.project:
        if not code_index.exists(request.project):
            raise HTTPException(404, "No project with this name. Index it first with PUT /projects/{name}")
        graph_input["project"] = request.project
    return advance(str(uuid.uuid4()), graph_input)


@app.get("/runs/{run_id}")
def get_run(run_id: str) -> RunResponse:
    return describe(run_id)


@app.post("/runs/{run_id}/decision")
def decide(run_id: str, decision: Decision) -> RunResponse:
    return advance(run_id, Command(resume=decision.model_dump()), expected="waiting_for_approval")


@app.post("/runs/{run_id}/resume")
def resume(run_id: str) -> RunResponse:
    # No new input: LangGraph carries on from the last saved step.
    return advance(run_id, None, expected="unfinished")
