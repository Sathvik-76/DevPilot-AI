# DevPilot AI

AI agents that review Java code, write JUnit tests for it and run those tests in a sandbox. DevPilot also reviews GitHub
pull requests. A human approves before it keeps or posts anything.

**Built with** LangGraph · Claude on Amazon Bedrock · FastAPI · React · Postgres with pgvector · Docker · Terraform · AWS

**Contents:** [What it does](#what-it-does) · [Architecture](#architecture) · [Agents](#agents) ·
[Models](#models) · [Tools](#tools) · [RAG](#rag) · [Safety](#safety) · [Results](#results) ·
[Project structure](#project-structure) · [Run it locally](#run-it-locally) · [API](#api) · [Run it on AWS](#run-it-on-aws) ·
[Limits](#limits)

## What it does

- **Reviews Java code:** real bugs first, then risky code, then style.
- **Writes JUnit 5 tests and runs them.** Tests that don't compile are repaired, in 3 attempts at most.
- **Finds what the tests forgot.** JaCoCo measures the missed lines, and the model writes extra tests for them.
- **Reviews pull requests** file by file, and posts the comments on GitHub after approval.
- **Knows the project.** It searches an indexed project for the code that belongs to the class it works on.
- **Waits for a human.** Approve, or reject with feedback and get new tests. A run can wait for days and survives a restart.

## Architecture

### The whole system on AWS

```mermaid
flowchart TB
    user([Browser])
    subgraph gh [GitHub]
        actions[GitHub Actions<br/>tests, builds, deploys]
        ghapi[GitHub API<br/>pull requests]
    end
    subgraph mumbai [AWS ap-south-1, created with Terraform]
        gateway[API Gateway<br/>the only public way in]
        ecr[ECR<br/>container images]
        ssm[Parameter Store<br/>encrypted secrets]
        subgraph vpc [VPC]
            subgraph public [Public subnets]
                api[ECS Fargate<br/>FastAPI, LangGraph, React page]
            end
            subgraph private [Private subnets, no internet]
                db[(RDS Postgres + pgvector<br/>runs, code, embeddings)]
                sandbox[Lambda<br/>Java sandbox]
            end
        end
    end
    subgraph virginia [AWS us-east-1]
        bedrock[Amazon Bedrock<br/>Claude Haiku 4.5, Titan V2]
    end

    user -- HTTPS + API key --> gateway --> api
    api --> db
    api -- compile and run tests --> sandbox
    api -- prompts, embeddings --> bedrock
    api -- read PR, post approved review --> ghapi
    actions -- push images --> ecr
    ecr --> api
    ecr --> sandbox
    ssm --> api
```

A run takes longer than API Gateway's 30-second limit. So the API answers at once with a run id, works in a background
thread, and the page asks for the status every 2 seconds.

On your own machine the same code runs without AWS around it: Postgres and the sandbox run in Docker. Only Bedrock is
still called.

### The agent graph

```mermaid
flowchart TD
    task[Task and code] --> supervisor[Supervisor picks the agents]
    supervisor --> retrieval[Retrieval: related code of the project]
    retrieval --> review[Review: bugs, risky code, style]
    review --> write[Write JUnit tests]
    write --> sandbox[Run them in the sandbox]
    sandbox -- don't compile --> write
    sandbox -- lines missed --> more[Write and run extra tests]
    more --> human{Human approves?}
    sandbox -- nothing missed --> human
    human -- no, with feedback --> write
    human -- yes --> done[Finished]

    pr[Pull request link] --> files[Review each Java file, 4 at a time]
    files --> combine[Combine into one review]
    combine --> prhuman{Human approves?}
    prhuman -- yes --> post[Post on GitHub]
    prhuman -- no --> stop[Finished, not posted]
```

This shows a task that needs every agent. The supervisor can also pick only the review or only the tests, and retrieval
runs only when the request names an indexed project.

Three ideas behind the design:

- **The model writes, plain code decides.** A model picks the agents once. After that, code chooses every next step.
- **State lives in Postgres.** Each step is saved before the next one starts, so another server can carry on with a run.
- **Failing tests are not "fixed".** They may have found a bug, so a human sees them.

## Agents

| Agent | What it does | Code |
|---|---|---|
| Supervisor | Reads the task and picks the agents, with a reason. Never sees the code | [`supervisor.py`](backend/app/agents/supervisor.py) |
| Retrieval | Finds the 5 most related pieces of the project | [`retrieval.py`](backend/app/agents/retrieval.py) |
| Review | Lists bugs, risky code and style problems | [`review.py`](backend/app/agents/review.py) |
| Test writer | Writes the tests, repairs them, and adds tests for missed lines | [`test_gen.py`](backend/app/agents/test_gen.py) |
| Pull request reviewer | Reviews up to 10 changed Java files, 4 at the same time | [`pr_review.py`](backend/app/agents/pr_review.py) |

Agents don't talk to each other. They read and write one shared state, defined in [`state.py`](backend/app/state.py) and
connected in [`graph.py`](backend/app/graph.py).

## Models

| Model | Used for |
|---|---|
| Claude Haiku 4.5 | Every agent that writes or decides: supervisor, review, tests, pull requests |
| Amazon Titan Text Embeddings V2 | 1,024-number vectors for the code search |

Each job can have its own model (see [settings](#settings)). Claude Sonnet 4.6 was compared as test writer: both models
caught 12 of 12 planted bugs, so the cheaper one stayed.

## Tools

| Area | Tool | What it does here |
|---|---|---|
| Agents | LangGraph | Runs the agent graph, saves each step, pauses for approval |
| Models | Amazon Bedrock, boto3 | Calls Claude and Titan |
| Backend | Python 3.12, FastAPI, Uvicorn | The API and the background work |
| | HTTPX | Talks to the GitHub API |
| Data | PostgreSQL 17 | Runs, locks, project files |
| | pgvector | Stores and compares embeddings |
| Code analysis | tree-sitter | Cuts Java into classes and methods |
| | JUnit 5 | Runs the generated tests |
| | JaCoCo | Measures which lines and conditions the tests reach |
| Frontend | React 19, TypeScript, Vite | The web page |
| | react-markdown | Shows reviews without running HTML from them |
| Tests | pytest, Vitest, Testing Library | Tests of DevPilot itself |
| Containers | Docker, Docker Compose | Local sandbox, local database, images for AWS |
| Infrastructure | Terraform | Creates and deletes everything on AWS |
| CI/CD | GitHub Actions | Tests, evals and deployment |

**AWS services:** Bedrock, ECS Fargate, Lambda, RDS, API Gateway, Cloud Map, ECR, Systems Manager Parameter Store,
CloudWatch Logs, IAM and VPC. An S3 bucket holds Terraform's own state. DevPilot stores no data there.

## RAG

1. **Cut:** tree-sitter makes one chunk per method and one overview per class. Comments stay with their code.
2. **Embed:** Titan turns each chunk into a vector. Unchanged chunks are not embedded again.
3. **Search twice:** by the names the code uses, and by meaning (cosine distance).
4. **Merge:** reciprocal rank fusion combines both lists, and the best 5 chunks go into the prompts.

There is no vector index on purpose. Comparing with every chunk of one project is exact, and fast enough at this size.

## Safety

- **Untrusted code runs without network.** Locally in a Docker container with no rights and a read-only file system. On
  AWS in a Lambda function that has no way to the internet and no usable AWS rights. Runs stop after 60 seconds.
- **Prompt injection:** the models have no tools and no tokens. Code talks to GitHub, always as a comment and never as an
  approval. Text from strangers is marked in the prompts, and hidden characters are reported.
- **Secrets** are stored encrypted in Parameter Store. GitHub Actions signs in to AWS with short-lived tokens, so no AWS
  keys are stored on GitHub.

## Results

All with Claude Haiku 4.5, mostly one run each. The sets are small, and the cases were written for this project, except
the three library classes. The answers are saved in [`backend/evals/results`](backend/evals/results).

| What | Result |
|---|---|
| Planted bugs caught by the generated tests | 12 of 12 in the latest run |
| Tasks sent to the right agents | 20 of 20 (keyword rules: 8) |
| Expected code found in the top 5 | 95% (names only: 45%, embeddings only: 80%), 10 searches |
| Branches reached on 3 Apache Commons classes | 74% with the first tests, 90% after the extra ones |
| Prompt injection attacks resisted | 16 of 16, but also 16 of 16 without the prompt defences |

The last row means that the attacks didn't show whether the prompt defences help. The protection you can rely on is the
design: no tools, no tokens, and a human before anything is posted.

On AWS, DevPilot was tried by hand: a code run, a pull request review, and a redeploy while a run waited for approval.

## Project structure

```text
.
├── backend/
│   ├── app/
│   │   ├── agents/          supervisor, retrieval, review, test writer, pull request reviewer
│   │   ├── main.py          API, background runs, serves the page
│   │   ├── graph.py         the agent graph
│   │   ├── state.py         what the agents share
│   │   ├── llm.py           calls Claude, picks the model per job
│   │   ├── db.py            Postgres connections, checkpoints, run locks
│   │   ├── chunker.py       cuts Java into chunks
│   │   ├── embeddings.py    calls Titan
│   │   ├── code_index.py    stores and searches the chunks
│   │   ├── index_folder.py  indexes a folder from the command line
│   │   ├── sandbox.py       runs tests in Docker or Lambda
│   │   ├── coverage.py      reads JaCoCo's report
│   │   ├── github.py        reads pull requests, posts reviews
│   │   └── untrusted.py     prompt injection defences
│   ├── evals/               evals with real models, and their saved results
│   ├── sandbox/             sandbox images for Docker and Lambda
│   ├── tests/               tests with faked models
│   └── Dockerfile           API image, with the page inside
├── frontend/src/            React page
├── infra/
│   ├── base/                Terraform: network, image store, roles (stays)
│   ├── app/                 Terraform: the running app (costs money by the hour)
│   └── devpilot.sh          creates and deletes both
├── .github/workflows/       CI, evals, deployment
├── docker-compose.yml       local Postgres
└── review-pr.sh             reviews a pull request from the command line
```

## Run it locally

You need Docker, Python 3.12, Node 24, and AWS credentials that may call Claude and Titan Text Embeddings V2 on Bedrock.
Every run makes paid model calls. In bash:

```bash
git clone https://github.com/Sathvik-76/DevPilot-AI.git && cd DevPilot-AI
docker compose up -d                                  # Postgres with pgvector, on port 5433
docker build -t devpilot-sandbox backend/sandbox      # Java, JUnit and JaCoCo
(cd frontend && npm ci && npm run build)              # the web page

cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export AWS_REGION=us-east-1
export BEDROCK_MODEL_ID=global.anthropic.claude-haiku-4-5-20251001-v1:0
uvicorn app.main:app
```

Then open http://localhost:8000. To index a project for the code search, use the page or run
`python -m app.index_folder my-project path/to/java/src`.

### Settings

| Variable | Meaning |
|---|---|
| `BEDROCK_MODEL_ID` | Required. The Claude model for every job without its own setting |
| `SUPERVISOR_MODEL_ID`, `REVIEW_MODEL_ID`, `TEST_GEN_MODEL_ID`, `PR_REVIEW_MODEL_ID` | Another model for one job |
| `AWS_REGION` | Where Bedrock is called. Default: `us-east-1` |
| `DATABASE_URL` | Default: the database from `docker-compose.yml` |
| `DEVPILOT_GITHUB_TOKEN` | A token that may write pull requests. Without it, reviews are shown but not posted |
| `API_KEY` | When set, every call except the page, `/docs` and `/health` needs it in the `X-API-Key` header |
| `SANDBOX_FUNCTION`, `SANDBOX_REGION` | Use a Lambda function as sandbox instead of Docker |

### Tests and evals

From `backend`:

```bash
pytest                          # free: the models are faked
python -m evals.run             # paid: does it catch planted bugs?
python -m evals.routing         # paid: does the supervisor pick the right agents?
python -m evals.retrieval       # paid: does the search find the right code?
python -m evals.coverage        # paid: what do the extra tests reach? (--larger: the Apache Commons classes)
python -m evals.injection       # paid: do attacks in the code change the review?
```

The page has its own tests: `npm test` in `frontend`.

## API

| Call | What it does |
|---|---|
| `PUT /projects/{name}` | Indexes the Java files of a project |
| `POST /runs` | Starts a run with a task, code and, if you like, a project |
| `POST /pull-requests` | Starts the review of a pull request |
| `GET /runs/{id}` | Status, results, and what a human has to decide |
| `POST /runs/{id}/decision` | Approves, or rejects with feedback |
| `POST /runs/{id}/resume` | Continues a run that failed or was cut off |
| `GET /health` | Tells whether the server is up |

```bash
curl -X POST http://localhost:8000/runs -H "Content-Type: application/json" -d '{
  "task": "review this code and write tests",
  "code": "public class Text { /** True when both have the same text. */ public static boolean same(String a, String b) { return a == b; } }"
}'
```

The full description of every call is at http://localhost:8000/docs.

## Run it on AWS

[`infra/devpilot.sh`](infra/devpilot.sh) runs in AWS CloudShell. It was written for one account, so check the region at
the top first. The base needs an IAM role `devpilot-evals` that trusts this repository on GitHub; it isn't created here.

```bash
cd infra
./devpilot.sh base          # network, image store, deploy role (about $0.10 a month)
./devpilot.sh github-token  # optional: lets DevPilot post its reviews
./devpilot.sh up            # the running app (about $0.04 an hour, plus the model calls)
./devpilot.sh down          # deletes the running app and its data
```

Before the first `up`, run the Deploy workflow once, because it uploads the images. It needs the repository variable
`AWS_DEPLOY_ROLE_ARN`. `up` prints the address and the API key.

**From a commit to AWS:** CI tests every push to `main` and every pull request. After a green run on `main`, the Deploy
workflow uploads new images and restarts the app if it is running. The evals cost money, so they start only by hand.

## Limits

- The sandbox has only the JDK, JUnit and JaCoCo. Code that needs libraries such as Spring doesn't compile there.
- It wasn't tested with large projects, many users, or a crash in the middle of a step on AWS.
- It wasn't measured whether higher coverage catches more bugs.
- There is one shared API key and no user accounts.
