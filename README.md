# Relay

Relay takes operational reports and product requests from intake through investigation, review, delivery and requester validation. The interactive demo ships with five fictional cases, a working SQLite collections service, and an offline planner. A compatible model can replace the offline planner’s classification, extraction and question suggestions.

## Run locally

Requires Python 3.12+ and Git 2.28+ on `PATH`. The application uses the Python standard library. Run from the repository root.

```sh
python app.py --demo
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080). Choose **Alex · requester** to create a request. The **Demo scenarios** view launches the five cases. Use **Sign out** to change identities. The case link remains in the address bar, and the new account can access it if its role permits. Demo sessions and requests live in `data/relay.db`. Local pull-request repositories live next to it in `data/reviews/`. Start with a separate database using `--db data/rehearsal.db`.

| Identity | Responsibility |
| --- | --- |
| Alex Rao, requester | Opens reports, supplies context and verifies their outcomes |
| Mira Chen, stakeholder | Adds requirements and supporting evidence |
| Dev Patel, engineer | Reviews candidate changes, updates tasks and reports blockers |
| Sam Torres, lead | Resolves requirement conflicts, approves PRDs and publishes reviewed feedback |

## Demonstrate the five cases

1. **Dashboard discrepancy.** Start as Alex. Reply `Date: 2026-06-15; Expected: Finance ledger shows 700`. Open **Evidence** to inspect the 800 response, ledger rows, query and checks. Open **Delivery** for the draft pull request. Sign in as Dev, accept it with a review note, then sign in as Alex and confirm reconciliation to 700.
2. **Agent productivity.** Reply `Problem: agents spend too long writing wrap-up notes; Users: collections agents; Baseline: median 90 seconds; Target: reduce median wrap-up time to 60 seconds; Constraint: agents must review suggestions before saving`. Review the PRD and alternatives. As Sam, approve it. As Dev, mark both tasks done. As Alex, reopen the request if the reported result misses the target.
3. **After-hours call block.** Open **Evidence** for the current policy and 18:59/19:00 boundary probe. Expand **Classification history** for the change from Bug to Operational issue. Alex can confirm the explanation from the case page.
4. **Conflicting requirements.** As Alex, reply `Problem: reconciliation is manual; Users: finance analysts; Target: cut report prep time to 10 minutes; Visibility: all agents`. Sign in as Mira and reply `Visibility: managers only`. Sign in as Sam. Under **Requirements**, choose one option, enter the rationale and review the new PRD. The original version remains visible after the decision.
5. **Failed fix recovery.** As Alex, reply `Date: 2026-06-15; Expected: Finance net ledger shows 550`. Inspect both failed candidates in **Evidence** and the engineering handoff in **Delivery**. Each date change improves the result to 700, which still misses the refund-adjusted target. The case remains open for Engineering.

Demo text is editable. Free-form messages are accepted. In offline mode, explicit labels such as `Expected: …` give the parser a reliable way to capture exact values. A collection report outside the sample date and ledger total is handed off to Engineering.

## Configure a model

Set `RELAY_MODEL_URL` to a trusted endpoint that accepts a Chat Completions-style JSON payload, `RELAY_MODEL` to its model ID, and `RELAY_MODEL_KEY` if the provider requires a bearer token. Restart Relay. One model call is attempted per intake message, with an 8-second socket timeout, an 850-token output limit and an offline fallback. Recent messages, recorded facts and relevant references are sent to that endpoint. Leave the URL unset to run locally without a model provider.

## Container deployment

Set `RELAY_PASSWORD_ALEX`, `RELAY_PASSWORD_MIRA`, `RELAY_PASSWORD_DEV`, and `RELAY_PASSWORD_SAM` in a local `.env` file. Each value must be unique and at least 12 characters. Real sign-in uses the usernames `alex`, `mira`, `dev`, and `sam`.

```sh
docker build -t relay .
docker run --rm --name relay --env-file .env \
  -p 127.0.0.1:8080:8080 -v relay-data:/var/lib/relay relay
```

Check `/health` for SQLite connectivity. For access beyond the host, serve the application through an HTTPS reverse proxy and set `RELAY_SECURE_COOKIE=1`. The demo server binds to loopback and uses fictional identities. After deployment, type the demonstration example as a new request to exercise its applicable sandbox route. Tune `RELAY_REMINDER_SECONDS` for a shorter live rehearsal or `RELAY_LOG_LEVEL=DEBUG` for request timing.

## Evaluate and inspect

```sh
python -m unittest discover -s tests -v
git log --oneline
```

- [Architecture and known limitations](docs/architecture.md)
- [Engineering decision log](docs/decision-log.md)
- [Evaluation method and results](docs/evaluation.md)
- [Short demonstration video](docs/relay-demo.mp4)
