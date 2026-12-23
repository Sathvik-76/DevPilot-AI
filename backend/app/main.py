import logging
import os
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated

import httpx
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field, model_validator

from app import auth, code_index, github, history, storage
from app.agents.retrieval import find_related
from app.db import locked_runs, open_db, run_lock
from app.graph import build_graph
from app.sandbox import class_name
from app.tracing import Trace

# Shows which model did which job, and how many tokens it used.
logging.basicConfig()
log = logging.getLogger("devpilot")
log.setLevel(logging.INFO)

MAX_RUNS = 4  # at the same time. More would wait for database connections, and cost more at once.
slots = BoundedSemaphore(MAX_RUNS)
STEP_FAILED = "A step failed. The details are in the server log. Resume the run to try that step again."


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Leaving the inner "with" waits for running work. If the server is killed first, those runs can be resumed.
    with open_db() as (pool, saver), ThreadPoolExecutor(MAX_RUNS) as workers:
        code_index.setup()
        history.setup(pool)
        app.state.workers = workers
        app.state.pool = pool
        app.state.graph = build_graph(saver)
        yield


app = FastAPI(title="DevPilot AI", lifespan=lifespan)
ACCESS = [Depends(auth.check_access)]
ProjectName = Annotated[str, Field(min_length=1, max_length=60)]  # it becomes part of a file name


class RunRequest(BaseModel):
    task: str
    code: str
    project: ProjectName | None = None  # an indexed project this code belongs to
    error_log: str = Field("", max_length=20_000)  # the error you saw, e.g. a stack trace


class PullRequest(BaseModel):
    url: str                    # https://github.com/owner/repo/pull/1
    project: ProjectName | None = None  # an indexed project the pull request belongs to


class Project(BaseModel):
    files: dict[str, str] = Field(min_length=1, max_length=500)  # path -> Java code. The limit caps the cost.


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=20_000)  # Java code, or a question in plain words


class SearchResult(BaseModel):
    code: str  # the best matching methods and classes, each under a comment with its path and line


class Decision(BaseModel):
    approved: bool
    feedback: str = ""

    @model_validator(mode="after")
    def rejection_needs_feedback(self):
        if not self.approved and not self.feedback.strip():
            raise ValueError("feedback is required when approved is false")
        return self


class Usage(BaseModel):
    seconds: float     # how long DevPilot worked, without the time a human needed
    tokens_in: int
    tokens_out: int
    cost: float        # dollars, an estimate from list prices
    cost_known: bool   # False when a model has no price in tracing.py, so the real cost is higher


class Step(Usage):
    name: str
    status: str        # running, done, failed, stopped, waiting or answered
    detail: str
    models: list[str]
    at: float          # when it started, in seconds of work since the run began


class RunSummary(Usage):
    run_id: str
    kind: str          # code or pull_request
    title: str
    status: str
    test_status: str   # what the sandbox said last, empty when no tests were written
    created_at: datetime


class StepTotal(BaseModel):
    name: str
    times: int
    tokens_in: int
    tokens_out: int
    cost: float
    cost_known: bool


class Totals(BaseModel):
    runs: int
    cost: float
    cost_known: bool
    by_step: list[StepTotal]  # only steps that call a model


class RunList(BaseModel):
    runs: list[RunSummary]    # the newest ones
    totals: Totals            # of all runs


class RunResponse(BaseModel):
    run_id: str
    title: str
    code: str                     # the submitted Java code, empty for a pull request
    project: str | None = None    # the indexed project it belongs to
    status: str                   # running, waiting_for_approval, unfinished or finished
    plan: list[str]               # the agents the supervisor picked
    plan_reason: str              # why, in its own words
    agents_run: list[str]
    results: list[str]
    tests: dict | None = None     # the newest generated tests, see describe()
    debug: dict | None = None     # the cause of an error, a fix, and whether the fix was proven
    docs: dict | None = None      # the documentation, and the code with Javadoc
    pr_review: dict | None = None # the review of a pull request, as data
    approval: dict | None = None  # what the human has to decide on
    error: str | None = None      # set when a step failed
    steps: list[Step] = []        # what ran, in order. Empty for runs from before steps were noted
    usage: Usage


def config(run_id: str) -> dict:
    # Reviews at most 4 files of a pull request at once, so Bedrock doesn't refuse us for too many calls.
    # LangSmith shows the run name, and puts the parts before and after an approval together by thread_id.
    return {"configurable": {"thread_id": run_id}, "max_concurrency": 4, "run_name": "devpilot run"}


def status_of(saved) -> str:
    if saved.interrupts:
        return "waiting_for_approval"
    return "unfinished" if saved.next else "finished"


def describe(run_id: str) -> RunResponse:
    # Look at the lock first. The other way round, a run that ends in between would look unfinished.
    locked = locked_runs(app.state.pool, [run_id])
    running = bool(locked)
    saved = app.state.graph.get_state(config(run_id))
    if not saved.values and not running:
        raise HTTPException(404, "No run with this id")
    status = "running" if running else status_of(saved)
    failed = status == "unfinished" and any(task.error for task in saved.tasks)
    tests = {
        "status": saved.values.get("test_status", ""),  # of the last test run, so it can be older than the code
        "code": saved.values.get("test_code"),
        "file_name": f"{class_name(saved.values.get('test_code', ''))}.java",
        "output": saved.values.get("test_output", ""),
        "failed": saved.values.get("failed_tests", []),  # their names
        "attempts": saved.values.get("attempts", 0),
        "coverage": saved.values.get("coverage"),  # None until the test agent measures it
        "first_coverage": saved.values.get("first_coverage"),
        "set_aside": saved.values.get("set_aside", []),  # extra tests that failed, shown apart
    }
    steps = history.load_steps(app.state.pool, [run_id], locked)[run_id]
    return RunResponse(
        run_id=run_id,
        title=saved.values.get("task", ""),
        code=saved.values.get("code", ""),
        project=saved.values.get("project"),
        status=status,
        plan=saved.values.get("plan", []),
        plan_reason=saved.values.get("plan_reason", ""),
        agents_run=saved.values.get("done", []),
        results=saved.values.get("results", []),
        tests=tests if tests["code"] else None,
        debug=saved.values.get("debug"),
        docs=saved.values.get("docs"),
        pr_review=saved.values.get("review"),
        approval=saved.interrupts[0].value if status == "waiting_for_approval" else None,
        error=STEP_FAILED if failed else None,
        usage=history.summary(steps),  # also gives every step its place in time
        steps=steps,
    )


def work(run_id: str, graph_input, expected: str | None, new: dict | None, started: Future):
    """Runs in its own thread. `started` tells the waiting request that the run began, or why it can't."""
    try:
        with run_lock(app.state.pool, run_id) as locked:
            if not locked:
                raise HTTPException(409, "This run is already in progress")
            if expected:
                saved = app.state.graph.get_state(config(run_id))
                if not saved.values:
                    raise HTTPException(404, "No run with this id")
                if status_of(saved) != expected:
                    raise HTTPException(409, f"This run is {status_of(saved)}, not {expected}")
            if new:
                history.add_run(app.state.pool, run_id, **new)
            else:
                history.set_status(app.state.pool, run_id, "running")
            started.set_result(None)
            try:
                # "sync" saves each step before the next one starts.
                trace = Trace(app.state.pool, run_id)
                app.state.graph.invoke(graph_input, config(run_id), context=trace, durability="sync")
            finally:
                history.set_status(app.state.pool, run_id, status_of(app.state.graph.get_state(config(run_id))))
    except Exception as error:
        if not started.done():
            started.set_exception(error)
        else:
            # LangGraph saved that this step failed, so GET /runs/{id} shows it. The details stay in our log.
            log.exception("Run %s stopped", run_id)
    finally:
        slots.release()


def launch(run_id: str, graph_input, expected: str | None = None, new: dict | None = None) -> RunResponse:
    # A run takes minutes, but API Gateway gives up after 30 seconds. So we answer now and work in the background.
    if not slots.acquire(blocking=False):
        raise HTTPException(429, f"{MAX_RUNS} runs are already in progress, try again in a minute")
    started = Future()
    try:
        app.state.workers.submit(work, run_id, graph_input, expected, new, started)
    except RuntimeError:  # the server is shutting down
        slots.release()
        raise HTTPException(503, "The server is restarting, try again in a minute")
    started.result()
    return describe(run_id)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/config")
def page_config() -> dict:
    # Open to everyone: the web page needs it before anybody can sign in.
    return {"sign_in": auth.sign_in_settings()}


@app.put("/projects/{name}", dependencies=ACCESS)
def index_project(name: ProjectName, project: Project) -> dict:
    try:
        # The upload first: the index is made from it, and can be made from it again.
        storage.save_project(name, project.files)
        return code_index.index_project(name, project.files)
    except (BotoCoreError, ClientError):
        log.exception("Indexing %s failed", name)
        raise HTTPException(502, "Nothing was indexed, because S3 or the embedding model could not be used")


def check_project(name: str):
    if code_index.exists(name):
        return
    # "devpilot.sh down" deletes the database but not the uploads, so index the project again from there.
    try:
        files = storage.load_project(name)
        if files:
            code_index.index_project(name, files)
            return
    except (BotoCoreError, ClientError):
        log.exception("Indexing %s again failed", name)
        raise HTTPException(502, "The project could not be indexed again. The details are in the server log")
    raise HTTPException(404, "No project with this name. Index it first with PUT /projects/{name}")


@app.post("/projects/{name}/search", dependencies=ACCESS)
def search_project(name: ProjectName, search: Search) -> SearchResult:
    check_project(name)
    try:
        code, _ = find_related(name, search.query)
    except (BotoCoreError, ClientError):
        log.exception("Searching %s failed", name)
        raise HTTPException(502, "Nothing was searched, because the embedding model could not be reached")
    return SearchResult(code=code)


@app.post("/runs", status_code=202, dependencies=ACCESS)
def start_run(request: RunRequest) -> RunResponse:
    graph_input = {
        "task": request.task, "code": request.code, "error_log": request.error_log, "done": [], "results": [],
    }
    if request.project:
        check_project(request.project)
        graph_input["project"] = request.project
    return launch(str(uuid.uuid4()), graph_input, new={"kind": "code", "title": request.task})


@app.post("/pull-requests", status_code=202, dependencies=ACCESS)
def review_pull_request(request: PullRequest) -> RunResponse:
    address = github.parse_url(request.url)
    if not address:
        raise HTTPException(422, "Send a link like https://github.com/owner/repo/pull/1")
    if request.project:
        check_project(request.project)
    try:
        pull = github.get_pull_request(*address)
    except httpx.HTTPError as error:
        log.exception("Reading the pull request failed")
        status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
        if status == 404:
            raise HTTPException(404, "GitHub shows no pull request at this address")
        if status == 401:
            raise HTTPException(502, f"GitHub doesn't accept the token in {github.TOKEN}")
        raise HTTPException(502, f"GitHub could not be used (status {status}). The details are in the server log")
    title = f"{address[0]}#{address[1]}: {pull['title']}"
    graph_input = {
        "task": title, "code": "", "pull_request": pull,
        "plan": ["pr_review"], "plan_reason": "Pull requests always go through the same steps.",
        "done": [], "results": [],
    }
    if request.project:
        graph_input["project"] = request.project
    return launch(str(uuid.uuid4()), graph_input, new={"kind": "pull_request", "title": title})


@app.get("/runs", dependencies=ACCESS)
def list_runs(limit: int = Query(20, ge=1, le=100)) -> RunList:
    return RunList(runs=history.newest_runs(app.state.pool, limit), totals=history.totals(app.state.pool))


@app.get("/runs/{run_id}", dependencies=ACCESS)
def get_run(run_id: str) -> RunResponse:
    return describe(run_id)


@app.get("/runs/{run_id}/report", dependencies=ACCESS)
def get_report(run_id: uuid.UUID) -> PlainTextResponse:
    # Read from storage, not from the run: reports outlive the database.
    text = storage.read(storage.report_key(str(run_id)))
    if text is None:
        raise HTTPException(404, "No report with this id. It's written when the run finishes")
    return PlainTextResponse(text, media_type="text/markdown")


@app.post("/runs/{run_id}/decision", status_code=202, dependencies=ACCESS)
def decide(run_id: str, decision: Decision) -> RunResponse:
    return launch(run_id, Command(resume=decision.model_dump()), expected="waiting_for_approval")


@app.post("/runs/{run_id}/resume", status_code=202, dependencies=ACCESS)
def resume(run_id: str) -> RunResponse:
    # No new input: LangGraph carries on from the last saved step.
    return launch(run_id, None, expected="unfinished")


# The web page, once "npm run build" has made it. The same server means the same address, so the browser needs no CORS
# rules. It needs no key: the files hold no secrets. This must stay the last route, because it matches every address.
UI = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if UI.is_dir():
    app.mount("/", StaticFiles(directory=UI, html=True))
