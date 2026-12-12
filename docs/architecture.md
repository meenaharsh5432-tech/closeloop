# Architecture

Relay is a single-process application with a plain web client, an HTTP API and SQLite. Python runs the case workflow and sandbox tools. The browser can interact with the same operations used by the evaluation suite.

```mermaid
flowchart LR
  A[Operations workspace] --> B[HTTP session and role checks]
  B --> C[Case workflow]
  C --> D[Planner]
  D --> E[Offline parser or configured model]
  D --> F[Versioned knowledge and reviewed feedback]
  C --> G[Policy and tool allowlist]
  G --> H[Simulated collections service]
  H --> I[Isolated candidate tests]
  I --> J[Local Git pull request]
  C --> K[(SQLite cases, sessions and audit)]
  L[Reminder loop] --> C
```

## Intake and context

The planner receives the latest message, a six-message window, the current classification, known facts and relevant reference excerpts. The model proposes a classification, cited-by-message facts, contextual questions and a small tool choice. Literal-span grounding rejects unsupported model claims. Workflow rules remove questions for facts already supplied and remember questions previously asked. The offline mode derives questions from gaps and recognized case context. Text patterns capture common phrasing and labeled facts.

A near-exact text match can link an active duplicate visible to the reporter. The detail view resolves the linked case’s current status. Historical incidents, PRDs, capability descriptions, policy and lead-reviewed feedback can enter the retrieval window. Superseded documents are filtered. The simulated calling boundary derives from the current local policy and takes priority when a report matches it. Proposed labels and classification changes remain in the audit history.

## Investigation and fix review

The sandbox provides a real SQL query over fictional payments and exposes their result through a small API function. The agent gathers the captured request, API result, ledger records and source expression. It compares the observed value to the fixture’s known Finance target. Fixture matching checks the reported date and total before testing a change.

Candidate changes come from two allowlisted source substitutions. An isolated child Python process runs the actual modified source with the fixture’s acceptance and regression cases. Each attempt preserves its diff, digest, expected and observed results, and any runner error. A passing candidate creates a draft pull request inside Relay against a real Git branch and commit in a sandbox repository. The review compares the tested source digest against the staged source. Engineers accept the candidate for requester verification or send it back to investigation. The workflow never merges a branch or changes a deployment.

When checks fail, Relay tests the bounded fallback date hypothesis and records the outstanding discrepancy. An actionable investigation task links the failed evidence with the next hypothesis. Reports without a matching authorized tool are gathered and handed off with their reported facts.

## Product and delivery ownership

The case collects the underlying problem, affected users and a measurable outcome before drafting a PRD. Baseline, constraints and scope are carried forward when present. The PRD compares alternatives, lists dependencies and unknowns, and includes verification criteria. Every revision is a snapshot. Disagreements preserve both options, each author and the source message. A lead records a decision and rationale before review can resume. Approval attaches to the current revision. Delivery tasks carry the approved revision number and can report dependencies or blockers.

The original requester verifies the outcome and can reopen an unsuccessful delivery with observed evidence. Pending actions generate timed in-app follow-ups, capped at three per stage. Follow-up records and messages persist across restarts.

## Access, state and failure behavior

- The server derives the actor from an expiring, HttpOnly session. Requesters see their own cases. Other roles can read this demo organisation’s cases. Only leads approve and resolve, only engineers review patches and update tasks, and only the requester can validate the outcome.
- A version check rejects stale writes. A SQLite transaction saves the new case revision and its audit events together. The reminder loop uses the same version check. Candidate subprocesses are bounded and have no repository credential or production integration built into the application.
- Sessions, case versions and the audit trail survive refresh and restart. Model mode, latency, reported token totals and fallback reasons appear in case audit events. Logs report request status and can include request latency. LLM spend can be estimated from provider-reported tokens and its configured rates.
- The endpoint and API token are controlled by the server operator. The model selects from a constrained data schema. Actor identity, state transitions, tool authorization and acceptance gates are enforced in Python.

## Known limitations

- The only engineering integrations are the fictional collection fixture and local Git reviews. The sample covers one metric, two fixture shapes and two candidate edits. A proper production integration would need separately scoped read credentials, a managed isolation boundary and a hosted code review provider.
- Workspace messages and task reminders are in-app. There is no email, chat, issue tracker or Git hosting sync. Reviews have a commit and exportable diff for local use. The PR artifact lives in Relay.
- Offline language and duplicate matching use words and patterns. Unfamiliar language, paraphrased conflicts and semantic duplicates can be missed. The optional model can improve extraction and classification, but valid wrong classifications remain possible. The shipped evaluations use deterministic runs and injected model failures. Live-provider quality and cost are unmeasured.
- Product documents and tasks are generated from recorded facts with a bounded template. Generic scenarios can need manual refinement before implementation. Shipment is recorded by the engineer and confirmed by the requester. Product changes are not generated or deployed by the app.
- Four seeded role identities, a single organisation, and a single SQLite process suit the assignment. Separate tenant administration, federated identity, login throttling, and a distributed queue would be required for broader hosting. Planner context can contain user-provided data, so only connect a trusted, approved endpoint.
- The refund calculation remains unresolved on purpose in the failed-resolution scenario. Finance must confirm refund attribution and payment-state rules before a replacement patch is proposed.
