# DevPilot AI

AI agents that review Java code, find the cause of errors, write documentation and JUnit tests, and run the tests in a
sandbox. DevPilot also reviews GitHub pull requests. A human approves tests and pull request reviews.

**Built with** LangGraph · LangChain · LangSmith · MCP · Claude on Amazon Bedrock · FastAPI · React · Tailwind CSS ·
Postgres with pgvector · Docker · Terraform · AWS

**Contents:** [What it does](#what-it-does) · [Architecture](#architecture) · [Agents](#agents) ·
[Models](#models) · [Tools](#tools) · [RAG](#rag) · [Safety](#safety) · [Results](#results) ·
[Run it locally](#run-it-locally) · [API](#api) · [Run it on AWS](#run-it-on-aws) · [Limits](#limits)

## What it does

- **Reviews Java code:** real bugs first, then risky code, then style.
- **Finds the cause of an error** and proves the fix with a test.
- **Writes documentation:** a Markdown page, and the code with Javadoc.
- **Writes JUnit 5 tests and runs them.** Tests that don't compile are repaired, in 3 attempts at most.
- **Finds what the tests forgot.** JaCoCo measures the missed lines, and the model writes extra tests for them.
- **Reviews pull requests** file by file, and posts the comments on GitHub after approval.
- **Knows the project.** It searches an indexed project for the code that belongs to the class it works on.
- **Waits for a human.** Approve, or reject with feedback and get new tests. A waiting run survives a restart.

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
        cognito[Cognito<br/>sign-in]
        s3[(S3<br/>uploads and reports)]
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

    user -- sign in --> cognito
    user -- HTTPS + token --> gateway --> api
    api --> db
    api --> s3
    api -- compile and run tests --> sandbox
    api -- prompts, embeddings --> bedrock
    api -- read PR, post approved review --> ghapi
    actions -- push images --> ecr
    ecr --> api
    ecr --> sandbox
    ssm --> api
```

The API answers at once with a run id and works in the background. The page asks for the status every 2 seconds.
Locally, Postgres and the sandbox run in Docker, files go to a folder, and there is no sign-in.

### The agent graph

```mermaid
flowchart TD
    task[Task and code] --> supervisor[Supervisor picks the agents]
    supervisor --> retrieval[Retrieval: related code of the project]
    retrieval --> review[Review: bugs, risky code, style]
    review --> debug[Debugging: cause and proven fix]
    debug --> docs[Documentation and Javadoc]
    docs --> write[Write JUnit tests]
    write --> sandbox[Run them in the sandbox]
    sandbox -- don't compile --> write
    sandbox -- lines missed --> more[Write and run extra tests]
    more --> human{Human approves?}
    sandbox -- nothing missed --> human
    human -- no, with feedback --> write
    human -- yes --> done[Finished, report saved]

    pr[Pull request link] --> files[Review each Java file, 4 at a time]
    files --> combine[Combine into one review]
    combine --> prhuman{Human approves?}
    prhuman -- yes --> post[Post on GitHub]
    prhuman -- no --> stop[Finished, not posted]
```

This shows a task that needs every agent. The supervisor picks only the ones the task needs, and retrieval runs only when
the request names an indexed project.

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
| Debugging | Finds the cause of an error, writes a fix and proves it with a test, in 3 tries at most | [`debug.py`](backend/app/agents/debug.py) |
| Documentation | Describes classes and methods, and adds Javadoc | [`docs.py`](backend/app/agents/docs.py) |
| Test writer | Writes the tests (with Mockito if needed), repairs them, and adds tests for missed lines | [`test_gen.py`](backend/app/agents/test_gen.py) |
| Pull request reviewer | Reviews up to 10 changed Java files, 4 at the same time | [`pr_review.py`](backend/app/agents/pr_review.py) |

Agents don't talk to each other. They read and write one shared state, defined in [`state.py`](backend/app/state.py) and
connected in [`graph.py`](backend/app/graph.py).

## Models

| Model | Used for |
|---|---|
| Claude Haiku 4.5 | Every agent that writes or decides: supervisor, review, debugging, documentation, tests, pull requests |
| Amazon Titan Text Embeddings V2 | 1,024-number vectors for the code search |

Each job can have its own model (see [settings](#settings)). Claude Sonnet 4.6 was compared as test writer: both models
caught 12 of 12 planted bugs in an early, easier set, so the cheaper one stayed.

## Tools

| Area | Tool | What it does here |
|---|---|---|
| Agents | LangGraph | Runs the agent graph, saves each step, pauses for approval |
| | LangChain | Makes the Claude calls and wraps the code search |
| | LangSmith | Optional: shows each step with its prompt and answer |
| | MCP | Lets other AI tools start runs and read results, but not approve |
| Models | Amazon Bedrock, boto3 | Runs Claude and Titan |
| Backend | Python 3.12, FastAPI, Uvicorn, HTTPX | The API, the background work, calls to GitHub |
| Data | PostgreSQL 17 with pgvector | Runs, project files, embeddings |
| Code analysis | tree-sitter | Cuts Java into classes and methods |
| | JUnit 5, Mockito, JaCoCo | Run the generated tests, replace other classes, measure the missed lines |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS | The web page |
| Sign-in | Amazon Cognito | Accounts on AWS, by invitation only |
| Tests | pytest, Vitest, Testing Library | Tests of DevPilot itself |
| Containers | Docker, Docker Compose | Local sandbox, local database, images for AWS |
| Infrastructure | Terraform | Creates and deletes everything on AWS |
| CI/CD | GitHub Actions | Tests, evals and deployment |

**AWS services:** Bedrock, ECS Fargate, Lambda, RDS, API Gateway, Cloud Map, ECR, S3, Cognito, Systems Manager
Parameter Store, CloudWatch Logs, IAM and VPC. S3 keeps uploaded projects and run reports for 90 days.

## RAG

1. **Cut:** tree-sitter makes one chunk per method and one overview per class.
2. **Embed:** Titan turns each chunk into a vector. Unchanged chunks are not embedded again.
3. **Search twice:** by the names the code uses, and by meaning (cosine distance).
4. **Merge:** reciprocal rank fusion combines both lists, and the best 5 chunks go into the prompts.

## Safety

- **Untrusted code runs without network.** Locally in a Docker container, on AWS in a Lambda function without internet
  or usable AWS rights. Runs stop after 60 seconds.
- **Prompt injection:** the models have no tools and no tokens. Text from strangers is marked in the prompts, and
  hidden characters are reported.
- **Secrets** are stored encrypted in Parameter Store. No AWS keys are stored on GitHub.

## Results

All with Claude Haiku 4.5, mostly one run each, on small sets that were mostly written for this project.
The answers are in [`backend/evals/results`](backend/evals/results).

| What | Result |
|---|---|
| Planted bugs caught by the generated tests | 20 of 24 in one run, 17 of 24 in the next (one good prompt: 18) |
| Errors solved by the debugging agent | 8 of 8 |
| Tasks sent to the right agents | 32 of 32 (keyword rules: 13) |
| Expected code found in the top 5 | 95% (names only: 45%, embeddings only: 80%), 10 searches |
| Branches reached on 3 Apache Commons classes | 74% with the first tests, 90% after the extra ones |
| Prompt injection attacks resisted | 16 of 16, but also 16 of 16 without the prompt defences |

So the agents don't catch more bugs than one good prompt. They add the project search, the approval and runs that survive
a restart. Against prompt injection, rely on the design: no tools, no tokens, and a human before anything is posted.

On AWS, DevPilot was tried by hand: code runs, a pull request review, a redeploy during a run, sign-in and files in S3.

## Run it locally

You need Docker, Python 3.12, Node 24, and AWS credentials that may call Claude and Titan Text Embeddings V2 on Bedrock.
Every run makes paid model calls. In bash:

```bash
git clone https://github.com/Sathvik-76/DevPilot-AI.git && cd DevPilot-AI
docker compose up -d                                  # Postgres with pgvector, on port 5433
docker build -t devpilot-sandbox backend/sandbox      # Java, JUnit, Mockito, JaCoCo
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
| `SUPERVISOR_MODEL_ID`, `REVIEW_MODEL_ID`, `DEBUG_MODEL_ID`, `DOCS_MODEL_ID`, `TEST_GEN_MODEL_ID`, `PR_REVIEW_MODEL_ID` | Another model for one job |
| `AWS_REGION` | Where Bedrock is called. Default: `us-east-1` |
| `DATABASE_URL` | Default: the database from `docker-compose.yml` |
| `DEVPILOT_GITHUB_TOKEN` | A token that may write pull requests. Without it, reviews are shown but not posted |
| `API_KEY` | When set, calls need it in the `X-API-Key` header, or a sign-in |
| `LANGSMITH_API_KEY` | Sends each step, with the code, to LangSmith. Without it, nothing is sent |

Terraform sets the rest on AWS: the Lambda sandbox, Cognito and S3.

### Tests and evals

From `backend`:

```bash
pytest                          # free: the models are faked (for the page: npm test in frontend)
python -m evals.run             # paid: do the tests catch planted bugs?
python -m evals.debug           # paid: does the debugging agent find a right fix?
python -m evals.routing         # paid: does the supervisor pick the right agents?
python -m evals.retrieval       # paid: does the search find the right code?
python -m evals.coverage        # paid: what do the extra tests reach?
python -m evals.injection       # paid: do attacks in the code change the review?
```

## API

| Call | What it does |
|---|---|
| `PUT /projects/{name}` | Indexes the Java files of a project |
| `POST /runs` | Starts a run with a task, code and, if you like, a project and an `error_log` |
| `POST /pull-requests` | Starts the review of a pull request |
| `GET /runs/{id}` | Status, results, and what a human has to decide |
| `GET /runs/{id}/report` | The report of a finished run |
| `POST /runs/{id}/decision` | Approves, or rejects with feedback |
| `POST /runs/{id}/resume` | Continues a run that failed or was cut off |

The full description of every call is at http://localhost:8000/docs.

## Run it on AWS

[`infra/devpilot.sh`](infra/devpilot.sh) runs in AWS CloudShell. It was written for one account, so check the region at
the top first. The base needs an IAM role `devpilot-evals` that trusts this repository on GitHub; it isn't created here.

```bash
cd infra
./devpilot.sh base          # network, image store, deploy role, S3, accounts (about $0.10 a month)
./devpilot.sh user <email>  # invites somebody to sign in
./devpilot.sh github-token  # optional: lets DevPilot post its reviews
./devpilot.sh up            # the running app (about $0.04 an hour, plus the model calls)
./devpilot.sh down          # deletes the app and its database; files and accounts stay
```

Before the first `up`, run the Deploy workflow once, because it uploads the images. It needs the repository variable
`AWS_DEPLOY_ROLE_ARN`. `up` prints the address and an API key for scripts.

**From a commit to AWS:** CI tests every push to `main` and every pull request. After a green run on `main`, the Deploy
workflow uploads new images and restarts the app if it is running. Merges that change the agents also start the evals.

## Limits

- The sandbox has only the JDK, JUnit, Mockito and JaCoCo. Code that needs libraries such as Spring doesn't compile there.
- It wasn't tested with large projects, many users, or a crash in the middle of a step on AWS.
- The review raises false alarms, so a human has to check it. It reported a bug in 16 of 24 correct classes.
- Everybody who signs in sees every run. There are no roles.
