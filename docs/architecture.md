# Architecture

Closeloop is a single Python process with a plain web client, a JSON HTTP API and SQLite. It has no third-party
dependencies.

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

## The one rule that shapes the design

**The model proposes. Code decides.** A model may suggest a label, extract facts, word questions, choose which
tool to call and write a candidate fix. It cannot change state, approve anything, grant access, declare a fix
successful or skip a test. Every one of those is enforced in Python, so a wrong or manipulated model reply can
waste a step but cannot cause an unreviewed change.

## Request lifecycle

`Needs details` -> then one of:

- Bug: investigate -> `Fix ready for review` -> engineer accepts -> `Awaiting validation`, or `Escalated`
- Product: PRD -> `Awaiting approval` -> lead approves -> `In delivery` -> `Awaiting validation`
- Policy or configuration: explain or hand to operations
- Conflicting facts: `Needs decision` until a lead picks a value and records why

`Awaiting validation` ends in `Closed` or `Reopened`, and only the original requester decides which.

## Intake and context

The planner receives the latest message, the last six messages, the recorded facts and up to four relevant
knowledge entries. Facts are stored per field with the author and source message, so they survive across sessions
and are not asked for again. A plain sentence that matches no pattern is taken as the answer to the open question.

On a new request Closeloop lists the assumptions in the wording (a named technology as the solution, an unmeasured
"slow", "incorrect" without a source of truth) before it asks for details.

**Who wins when rules and model disagree.** A matching rule wins and the disagreement is logged. The model's label
is used only when the rules say "Unclear", and a model-only "Operational issue" asks for details before anyone is
pulled in. This came from measurement: a 3B local model allowed to override the rules scored 40% on the designed
cases against 100% for the rules alone. The cost is that a strong model cannot fix a wrong rule match; a human can.

A model claim is kept only if its text appears literally in the user's message. It is marked as inferred, so a
later statement from a person replaces it (logged as `fact.refined`) and does not raise a false conflict.

## Investigation agent

`closeloop/agent.py` runs a loop of at most eight steps and three fix attempts. With a model, the model picks the
tool each turn and writes the replacement function. Without one, a playbook calls the same tools in a fixed order.
If the model fails, requests an unknown tool or cannot produce a passing fix, the playbook takes over, so
configuring a weak model never makes the platform worse than offline mode.

Three sample services (`sandbox_apps/`) give the agent real targets: a wrong date column, missing phone country
codes and an N+1 query.

### Running model-written code safely

1. `validate_patch` parses the reply. It must redefine exactly one named function with the same signature, with
   no imports, `while`, lambdas, nested functions, unknown names or attributes outside a short allow-list.
2. The candidate runs in a separate `python -I` process in a temporary directory with an 8-second limit and a
   reduced set of built-ins.
3. SQLite is put in read-only mode, which also blocks `ATTACH`.
4. The expected results live in the harness, not in the file being changed.
5. A passing candidate is committed to a throwaway local repository. Nothing is merged or deployed.

This is defence in depth for a demo, not a hardened sandbox. Production use needs a container or VM without
network or credentials.

## Product ownership

A PRD is drafted only when the problem, affected users and success measure are known. It records business impact
(or states that none was given), alternatives, dependencies, acceptance criteria, edge cases, open questions and
out-of-scope items. Each revision is a new snapshot. A lead can approve it or send it back. Approval creates
tickets tied to that revision, and a later change supersedes them.

## Learning

- A lead or engineer can correct a classification. The case is rerouted, and once the lesson is reviewed by a
  lead, similar new requests use the corrected label and cite it.
- Free-text feedback enters retrieval only after lead review.
- Closed requests the user may see are offered as resolved references.
- Superseded knowledge stays visible for audit and is excluded from decisions.

No model is trained. "Learning" here means curated retrieval, which is reversible and explainable.

## State, access and failure

- Sessions are random tokens stored as SHA-256 digests, sent as HttpOnly, SameSite=Strict cookies.
- Requesters see their own cases. Leads approve, resolve and publish lessons. Engineers review patches and update
  tickets. Only the owner validates an outcome.
- Every write carries the case version. A stale write returns 409. The case and its audit events are saved in one
  transaction.
- Model timeout, bad JSON, invalid schema or outage is logged as `fallback` and handled by the rules planner.
- A sandbox or Git failure escalates the case with the evidence collected.
- Follow-ups are persisted, capped at three per stage and include task blockers.

## Observability, latency and cost

Each planner call stores mode, latency and tokens; each investigation stores its driver, tool trace, latency and
tokens. **Insights** aggregates these with outcomes, corrections, fallbacks and conflicts.

Offline mode costs nothing and answers in milliseconds. A local model also costs nothing but took tens of seconds
per call on the development laptop. Hosted free tiers are faster and rate limited. Model calls run inside the
HTTP request, so a slow model makes the user wait; a job queue is the fix and is not built.

## Known limitations and unresolved problems

- Integrations are fictional. There are no connectors to real logs, APIs, issue trackers, chat, email or Git hosting.
- Investigation covers three small services. Other bugs are gathered and handed to an engineer.
- Reproduction only works for the sample date 2026-06-15; other reports are escalated, not guessed.
- The rules planner misreads unfamiliar phrasing: 47% classification accuracy on held-out wording
  ([results](eval-results-offline.md)). It then asks for more detail instead of acting.
- A model's free-text classification reason is not grounded and can invent details. Only recorded facts are checked.
- Implicit answers assume a plain reply answers the first open question. A reply to the second question can be
  filed under the first.
- Duplicate detection matches near-identical wording, not meaning.
- Retrieval ranks by shared words and can surface an unrelated entry.
- PRD text comes from a template filled with recorded facts and often needs editing.
- Demo identities, one organisation, one SQLite process. No SSO, tenancy, login throttling or background queue.
- The partial-refund calculation is left unresolved on purpose: Finance must confirm the rule first.
