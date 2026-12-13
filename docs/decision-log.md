# Engineering decision log

| Decision | Considered | Implemented and why | Rejected because / trade-off |
| --- | --- | --- | --- |
| Shape of the agent | Free-running agent, static questionnaire, bounded tool loop inside a workflow | A loop where the model picks tools, inside a state machine that owns transitions and approvals | A free agent cannot be audited or safely gated. A questionnaire is what the brief rules out. The bounded loop handles fewer problem types. |
| Framework | LangChain or LangGraph, plain Python | Plain Python, standard library only | The loop is about 40 lines. A framework would hide the control flow that has to be explained and changed live. We write retries and state ourselves. |
| Model access | Paid hosted model, offline only, optional free model | Optional free providers (Ollama, Gemini, Groq) over one Chat Completions adapter, with an offline path | The project must run with no paid key and demo reliably. Two modes need separate measurement. |
| Who judges a fix | Ask the model, run tests | Tests in a harness the model cannot edit | A model grading itself is not evidence. |
| Running model code | `exec` in the app, container per attempt, validator plus subprocess | AST allow-list, then an isolated process with read-only SQLite | Plain `exec` is unsafe. Containers add a Docker dependency to the demo. The allow-list rejects some valid fixes. |
| Weak model behaviour | Trust the model's failure, escalate at once, fall back to playbook | Playbook takes over when the model cannot produce a passing fix | Testing with a 3B local model showed it often could not, which made AI mode worse than offline. Found by running it, not by design. |
| Rules and model disagree | Model always wins, rules always win, rules when they match and model for the rest | Rules when they match | With the model winning, a 3B model mislabelled most requests as operational (core accuracy 40%). Rules missed only by saying "Unclear". A stronger model may deserve more authority; re-measure per provider. |
| Model-extracted facts | Treat like user statements, discard, keep as replaceable guesses | Replaceable until a person states otherwise or a PRD relies on it | Treating guesses as agreements created false stakeholder conflicts in evaluation. |
| Scripted playbook | Delete it once a model exists, keep it | Keep it for reproducible demos, tests and outages | It only covers known services; it is not intelligence and is labelled as `playbook` in the trace. |
| Storage | JSON files, Postgres plus queue, SQLite | SQLite with a version column and an event table | Atomic case plus audit writes with no server. Single node. |
| Conflicting requirements | Last write wins, model picks, keep both | Keep both with authors; a lead decides and reapproves | The model has no authority to choose between people. A human delays delivery. |
| Wrong AI decision | Edit the database, retrain, human correction action | A "Correct the AI" action that reroutes and becomes a reviewed lesson | Retraining is not possible or explainable here. Lessons match by shared words. |
| Held-out failures | Add rules until they pass, report them | Report them | Tuning rules to held-out sentences would fake the measurement. |
| Follow-ups | Email or chat, browser timers, persisted in-app reminders | A server loop writing auditable reminders | No external accounts needed. People must open Closeloop to see them. |
| Knowledge | Train on every reply, unreviewed retrieval, curated retrieval | Versioned entries and lead-reviewed lessons; superseded excluded | Stops one wrong reply from poisoning later decisions. Review takes time. |
| Front end | React build, plain modules | Plain HTML, CSS and JavaScript under a strict Content Security Policy | No build step and nothing to install. Larger UI would want components. |
