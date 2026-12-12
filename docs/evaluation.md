# Evaluation

Run `python -m unittest discover -s tests -v` from the repository root. The suite uses temporary SQLite databases and the same workflow service invoked by the HTTP API. Candidate tests run against the actual altered collections query. The success threshold is every invariant in the suite and all five scenarios passing through the browser.

## Recorded results

**12 of 12 workflow cases passed.** The suite ran on Python 3.14 with Git on Windows. A Chromium browser run also passed all five scenarios, sign-in and role switching, reload persistence, and a 390-pixel-wide case layout.

| Evaluation | Expected result | Observed result |
| --- | --- | --- |
| Ambiguous collection bug | Ask for missing values, reproduce, test and request review before closure | API returned 800, candidate reconciled to 700, 3 of 3 checks passed and a Git review was created. The requester closed the case after engineer approval. |
| Ambiguous product request | Record users and measurable outcomes, gate tasks on approval and track later validation | The PRD retained the 90-second baseline and 60-second target, the lead created two tasks, a blocker was captured and failed validation reopened the request. |
| Wrong initial classification | Reclassify an apparent call bug using the current policy | Bug changed to Operational issue after the 18:59 and 19:00 probe. The superseded policy did not enter the references. |
| Conflicting requirements | Preserve both stakeholder statements and require an authorized decision | PRD v1 remained unchanged. The lead’s rationale and selected visibility entered v2, which needed a new approval. |
| Failed autonomous resolution | Retain tests, try a bounded alternative and escalate | Two different candidates each failed the 550 acceptance target at 700. The handoff retained evidence. No review was opened. |
| Unseen bug | Gather sufficient facts and hand off when no integration applies | The WhatsApp delivery report escalated with its staging scope and stated results. |
| Persistence, roles and concurrent writes | Restore facts and reject unauthorised or stale updates | The separate workflow instance read saved data. An unrelated requester and a stale write were rejected. |
| Follow-up and duplicate | Link a visible matching request and avoid sending a second reminder for the same due time | The duplicate linked to its original case and only one follow-up was sent and audited. |
| Malformed model output | Fall back with an auditable signal | The planner rejected a fabricated deploy action, used offline triage and logged fallback mode. |
| Well-shaped model mistake | Enforce policy and omit unsupported claims | The wrong Bug label could not override the current call policy. The claimed 22:00 cutoff was rejected. |
| Fixture mismatch | Hand off when the requested date or expected value differs from the sample | The unmatched date and total produced an escalation without a candidate patch. |
| Knowledge feedback | Retrieve human feedback only after lead review | Pending feedback did not appear in another case. The reviewed entry was then retrieved. |

## Browser verifier

Start a fresh demo database. Run `node tests/browser.mjs` with Playwright available to Node and Chromium installed. Set `RELAY_BROWSER_URL` to override the default `http://127.0.0.1:8080`. `RELAY_PLAYWRIGHT` can point to an absolute Playwright module file, and `RELAY_CHROMIUM` can point to a Chromium executable. Pass an output directory to capture screenshots and a timed screen recording. The included [walkthrough](relay-demo.mp4) is captioned footage from a browser run.

## Measuring a live model

Use a separate evaluation database and a configured model endpoint. Replay the same cases alongside unseen and paraphrased inputs. Label the expected intent, facts, applicable tools, transition and approval gates before running. Track classification agreement, precision of recorded facts, repeated question count, correct case transitions and unauthorized action attempts. Compare medians and tail latencies from the planner audit entries, usage tokens, fallbacks and model configuration. The included results cover offline behavior and injected model errors. There is no measured live-provider baseline or production incident sample.
