# AGENTS.md

Operating instructions for contributors and coding agents working in this
repository.

## Sources of truth

- Engineering rules: [`.github/skills/selfheal-engineering/SKILL.md`](.github/skills/selfheal-engineering/SKILL.md).
  Load it before writing any producer, consumer, SQL, Tinybird asset, or workflow.
- Design rules: [`DESIGN.md`](DESIGN.md). Load it before writing or reviewing anything
  under `frontend/`.

If a change conflicts with either file, the file wins. Update the document first,
then the code.

## Setup

```bash
python -m venv .venv
. .venv/Scripts/activate        # Windows
# . .venv/bin/activate          # macOS / Linux
pip install "confluent-kafka[avro]>=2.4.0,<3.0.0" requests
pip install -r agent/requirements.txt
```

Required environment variables (mirror the GitHub secrets):

```
KAFKA_BOOTSTRAP_SERVERS
KAFKA_USERNAME
KAFKA_PASSWORD
KAFKA_CA_CERT_BASE64
KARAPACE_URL
KARAPACE_USERNAME
KARAPACE_PASSWORD
SUPABASE_URL
SUPABASE_SERVICE_ROLE_KEY
GITHUB_TOKEN          # gh CLI
OPENROUTER_API_KEY    # model calls (free tier); see agent/llm.py
```

Local runs may use `KAFKA_CA_CERT_FILE` instead of the base64 secret. Both producer
and consumer still materialise `/tmp/ca.pem` before creating a client.

## Commands

```bash
python -m kafka.register_schemas                     # register the four Avro subjects
python -m kafka.producer --topic incidents --payload-file incident.json
python -m kafka.consumer --topic incidents --group-id selfheal-triage \
  --handler agent.triage:handle --max-messages 10
python agent/triage.py --seed-runbooks               # embed runbooks into Supabase
opa eval --format=json --stdin-input --data policy/remediation.rego \
  'data.selfheal.remediation.decision'
```

## Test commands

```bash
# Schema registration is idempotent
python -m kafka.register_schemas && python -m kafka.register_schemas

# Policy: denial and approval paths
echo '{"action":"open_runbook_pr","target":"production","approved":false}' | \
  opa eval --format=json --stdin-input --data policy/remediation.rego \
  'data.selfheal.remediation.decision'
echo '{"action":"open_runbook_pr","target":"production","approved":true}' | \
  opa eval --format=json --stdin-input --data policy/remediation.rego \
  'data.selfheal.remediation.decision'

# Invariants
grep -R "enable.auto.commit" kafka/                # only False
grep -R "ON CONFLICT (event_id) DO NOTHING" supabase/setup.sql
grep -R "ssl.ca.location" kafka/ .github/workflows/
```

The full checklist lives in `SKILL.md` under "Testing checklist". Run it before any
pull request that touches the remediation loop.

## Code conventions

- Python 3.11, standard library plus the dependencies listed in `agent/requirements.txt`.
- Type hints on public functions. `from __future__ import annotations` at the top.
- Log one JSON object per line on stdout. Keys: `level`, `msg`, plus context.
- No `while true`. Consumers are bounded and exit.
- No business logic inside YAML. Workflows write a thin handler file and call
  `kafka.consumer`; logic lives in `agent/` or in the handler snippet.
- Rego uses `import rego.v1` and explicit deny rules with named reasons.
- Frontend is dependency-free vanilla JS. No framework, no build step.
- Comments explain why, not what. Keep existing comments intact.

## The idempotency contract

This is the highest-priority rule in the repository.

1. `event_id` is a deterministic UUIDv5 over stable business keys. Retries reuse it.
2. Supabase writes go through RPC functions in `supabase/setup.sql`.
3. Every RPC `INSERT` ends with `ON CONFLICT (event_id) DO NOTHING`.
4. Kafka consumers use `enable.auto.commit=False`.
5. `consumer.commit()` runs only after the handler's Supabase RPC returns.
6. A handler exception exits the workflow without committing. The message replays.
7. GitHub side effects (issue comments, pull requests) use decision markers and
   existing-PR lookups before creating anything.
8. Tinybird dedupes with `LIMIT 1 BY event_id` in pipes, because Kafka data sources
   are append-only.

Never relax 1-6 to make a test pass. Fix the event ID derivation instead.

## Workflow map

| Workflow | Trigger | Polls | Produces |
|---|---|---|---|
| `produce-incident.yml` | manual | - | `incidents` |
| `create-topics.yml` | manual | - | five topics |
| `consume-triage.yml` | every 5 min, dispatch | `incidents` (10) | `plans` |
| `consume-policy.yml` | every 5 min, dispatch | `plans` (10) | `decisions` |
| `consume-remediate.yml` | every 5 min, dispatch | `decisions` (10) | `remediations` |
| `keep-alive.yml` | every 12 h | - | `heartbeat` |
| `review-backlog.yml` | hourly, dispatch | open issues + PRs | `selfheal-review` comments |
| `tinybird-deploy.yml` | manual | - | Tinybird project deploy |

Workflows chain with `gh api repos/${GITHUB_REPOSITORY}/dispatches`.

## Do not

- Do not run Tinybird ingestion in GitHub Actions. The Kafka connector runs in Tinybird.
- Do not call GitHub Models. It was retired on 2026-07-30 and its host answers
  `200 text/plain OK`, which looks like success and is not. Every model call goes
  through `agent/llm.py`, which refuses that stub.
- Do not add a second model provider. `agent/llm.py` is the only entry point and
  `SELFHEAL_LLM_BASE_URL` picks the endpoint.
- Do not let a model merge, close, delete, or push. Backlog review may only post a
  marker-delimited comment; every other proposed action is logged and refused.
- Do not add destructive remediation actions.
- Do not commit secrets, tokens, or a real `/tmp/ca.pem`.
- Do not add shadows, gradients, emoji, or icons to the dashboard. See `DESIGN.md`.
