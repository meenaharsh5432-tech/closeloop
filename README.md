# Closeloop: an AI product and engineering agent

A business user describes a problem in plain words. Closeloop asks what is missing, challenges assumptions,
classifies the request, investigates bugs with real tools, drafts and versions requirements, follows up, and
closes only when the requester confirms the outcome.

- Runs with **no API key** and no installed packages. An optional **free** model adds AI mode.
- Every change is gated: tests decide whether a fix works, people decide whether it ships.

[Watch the walkthrough](docs/closeloop-demo.mp4) (about 5 minutes, real time, captions, no voice).

## Run

Needs Python 3.12+ and Git 2.28+.

```sh
python app.py --demo
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) and pick an identity.

| Identity | Can do |
| --- | --- |
| Alex Rao, requester | Report, answer questions, verify or reopen |
| Mira Chen, stakeholder | Add requirements |
| Dev Patel, engineer | Review patches, update tickets, correct the AI |
| Sam Torres, lead | Approve PRDs, resolve conflicts, correct the AI, publish lessons |

Data is stored in `data/`. Use `--db data/other.db` for a clean run.

## Turn on AI mode (optional, free)

Copy `.env.example` to `.env`, choose one block and restart.

| Provider | Cost and key | Note |
| --- | --- | --- |
| Ollama | Free, no key, runs locally | `ollama pull <model>` first. Larger models do far better. |
| Google Gemini | Free tier, key from Google AI Studio | Free-tier prompts may be used to improve Google's products. |
| Groq | Free tier, key from the Groq console | Fast; tight per-minute token limits. |

Free limits and model names change; check the provider and set `CLOSELOOP_MODEL` if a default stops working. Send
only fictional data to hosted providers. If a call fails, Closeloop falls back to offline mode and records it.

## The demonstration scenarios

Open **Demo scenarios**. Reply with the text shown.

| Scenario | Reply | What to look at |
| --- | --- | --- |
| 1. Dashboard discrepancy | `Date: 2026-06-15; Expected: Finance ledger shows 700` | **Evidence**: trace and checks. **Delivery**: pull request. Accept as Dev, confirm as Alex. |
| 2. Agent productivity | `Problem: agents spend too long writing wrap-up notes; Users: collections agents; Baseline: 90 seconds median; Target: reduce median wrap-up time to 60 seconds; Constraint: agents must review all suggestions before saving` | **Requirements**: PRD. Approve as Sam, finish tickets as Dev. |
| 3. After-hours call block | none | **Classification history**: Bug becomes Operational issue after the policy check. |
| 4. Conflicting requirements | As Alex `Problem: reconciliation is manual; Users: finance analysts; Target: cut report prep time to 10 minutes; Visibility: all agents`, then as Mira `Visibility: managers only` | Sam chooses under **Requirements**; PRD v1 stays. |
| 5. Failed fix recovery | `Date: 2026-06-15; Expected: Finance net ledger shows 550` | Both fixes fail a check; the case escalates with evidence. |
| Extra: WhatsApp | `Date: 2026-06-15; Actual: customers receive nothing` | First fix fails, the revised one passes. |
| Extra: Slow dialer | `Date: 2026-06-15; Actual: the call queue takes four seconds to load` | 201 database queries become 1. |

Sentences without labels work too. Exact labels make offline mode more reliable.

## Architecture

One Python process: a plain web client, a JSON HTTP API and SQLite, with no third-party packages.

```mermaid
flowchart TD
  U[Browser: requester, stakeholder, engineer, lead] --> H[HTTP API: session, role checks]
  H --> W[Workflow: state machine, approvals, audit]
  W --> P[Intake planner]
  P --> M{Model configured?}
  M -- yes --> L[Free provider: Ollama, Gemini or Groq]
  M -- no / fails --> R[Rules planner]
  P --> K[Knowledge, reviewed lessons, resolved requests]
  W --> G[Policy check]
  W --> A[Investigation agent]
  A --> T[Tools: logs, data, source, test a fix]
  T --> V[AST patch validator]
  V --> S[Isolated test process]
  S --> PR[Local Git branch for human review]
  W --> DB[(SQLite: cases, events, sessions)]
  F[Follow-up loop] --> W
```

**The model proposes. Code decides.** A model may suggest a label, word questions, pick tools and write a candidate
fix. State changes, approvals, access and whether a fix passed are all enforced in Python.

| Code | Responsibility |
| --- | --- |
| [app.py](app.py) | HTTP server, sessions, role checks, reminder thread |
| [workflow.py](closeloop/workflow.py) | Case ownership, artifact revisions, authorization and recovery |
| [reasoning.py](closeloop/reasoning.py) | Intake, assumption checks, context retrieval, optional model planner |
| [llm.py](closeloop/llm.py) | Optional model access |
| [agent.py](closeloop/agent.py) | Bug investigation as a bounded tool loop |
| [tools.py](closeloop/tools.py) | Knowledge, policy, sandbox access, patch validation, local Git reviews |
| [sandbox.py](closeloop/sandbox.py) | Test harness for the sample services |
| [store.py](closeloop/store.py) | SQLite persistence for requests, audit entries and sessions |
| [metrics.py](closeloop/metrics.py) | Operational and AI-quality measures |
| [web/](web/) | Browser client |

Request lifecycle, sandbox safety and known limitations are in [docs/architecture.md](docs/architecture.md).

## Test and evaluate

```sh
python -m unittest discover -s tests -v
python evals/run.py            # add --model to evaluate AI mode
```

## Deploy

Set unique `CLOSELOOP_PASSWORD_ALEX`, `_MIRA`, `_DEV`, `_SAM` (12+ characters) in `.env`, then:

```sh
docker build -t closeloop .
docker run --rm --env-file .env -p 127.0.0.1:8080:8080 -v closeloop-data:/var/lib/closeloop closeloop
```

`/health` checks the database. Behind an HTTPS proxy set `CLOSELOOP_SECURE_COOKIE=1`. Inside a container, Ollama on
the host needs `CLOSELOOP_MODEL_URL=http://host.docker.internal:11434/v1/chat/completions`.

## Documentation

- [Architecture and known limitations](docs/architecture.md)
- [Decision log](docs/decision-log.md)
- [Evaluation method](docs/evaluation.md) and [offline results](docs/eval-results-offline.md) and [local-model results](docs/eval-results-model.md)
- [Sample applications](sandbox_apps/README.md)
