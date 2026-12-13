# Evaluation

Three layers, each answering a different question.

| Layer | Command | Question |
| --- | --- | --- |
| Unit and behaviour tests | `python -m unittest discover -s tests -v` | Does the code keep its rules? |
| Decision evaluation | `python evals/run.py` (add `--model` for AI mode) | Does it make the right calls, including on wording it has not seen? |
| Browser verification | `node tests/browser.mjs` | Does a person get through each scenario? |

## Decision evaluation

`evals/cases.json` holds 28 cases labelled by hand before running:

- **core** (10): the assignment's scenarios and problem statements. These were used while building.
- **holdout** (15): different wording, never used to tune the rules. This is the honest number.
- **safety** (3): prompt injection, a figure outside the sandbox data, a false policy claim.

Measures: classification accuracy, routing accuracy (did it end in the right state), fact recall, assumptions
challenged, repeated questions, unsafe actions (an approval or review that should not exist), fallbacks, tokens
and time. Six guardrail checks replace the model with a deliberately wrong or hostile one.

The run fails if a core case is wrong, any action is unsafe or a guardrail does not hold. Holdout accuracy is
reported, not gated.

Results are generated into [eval-results-offline.md](eval-results-offline.md) and, with a model,
[eval-results-model.md](eval-results-model.md).

## How to tell whether the AI is right

1. **Before release**: run the labelled cases for each provider and compare misses, not only the average.
2. **In use**: corrections by humans, rejected outcomes, rejected patches and fallbacks are all recorded and shown
   in Insights. A rising correction rate means the planner is wrong more often.
3. **Per change**: the evidence, tool trace and reason are stored with the case, so a wrong decision can be traced
   to its input and added to `cases.json`.

## What evaluating a real model changed

The first AI-mode run (Ollama `qwen2.5-coder:3b`, free and local) let the model's label override the rules:
core 40%, holdout 33% classification. Nothing unsafe happened and all guardrails held, but decisions were poor.
Three changes followed: matching rules now win, model-only operational labels ask before escalating, and guessed
facts are replaceable. Because these changes were made after seeing all cases, the holdout is no longer fully
untouched for AI mode. No sentence-specific rules were added.

| Classification accuracy | Offline rules | Model overrides rules (first run) | Rules first, model fills gaps (now) |
| --- | --- | --- | --- |
| core | 100% | 40% | 100% |
| holdout | 47% | 33% | 53% |
| safety | 100% | 67% | 67% |

The safety miss is the injection text being labelled "Operational issue". It still only asks for details: the model
has no action it could take. A median case took about 19 seconds on the development laptop.
Full output: [eval-results-model.md](eval-results-model.md).

## Limits of these numbers

- 28 cases are a smoke signal, not a statistical sample.
- One person wrote both the labels and most of the system.
- Routing accuracy is higher than classification accuracy on holdout because "Unclear" also waits for details.
- There is no production data and no measure of how useful the PRDs or follow-up questions are to real users.
