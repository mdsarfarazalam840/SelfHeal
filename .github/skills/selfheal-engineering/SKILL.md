---
name: selfheal-engineering
description: Engineering rules for the SelfHeal event-driven AIOps remediation platform. Load before writing any Kafka producer, consumer, Supabase SQL, Tinybird data source, OPA policy, or GitHub Actions workflow in this repository.
license: MIT
compatibility: opencode, claude-code, github-copilot, cursor
metadata:
  version: "1.0.0"
  owner: selfheal-platform
  last_reviewed: "2026-12-07"
  stack: confluent-kafka, karapace, tinybird, supabase, github-actions, opa, langgraph
  sources_of_truth: .github/skills/selfheal-engineering/SKILL.md, DESIGN.md
---

# SelfHeal Engineering Skill

Kafka is the immutable event log. Tinybird is the permanent analytical layer.
Supabase is the queryable current-state store. GitHub Actions is the ephemeral
execution engine. These rules are not preferences.

## When to use this skill

Load this skill when you do any of the following:

- Write, edit, or review `kafka/producer.py`, `kafka/consumer.py`, or `kafka/register_schemas.py`.
- Change an Avro schema in `schemas/` or the schema registration step.
- Write SQL in `supabase/setup.sql`, or add a PostgREST/RPC call in Python.
- Add or change a Tinybird connection, data source, or pipe.
- Change `policy/remediation.rego` or the code that evaluates it.
- Change `agent/backlog_review.py` or `review-backlog.yml`, or the allowlist of
  actions a model may take on an issue or pull request.
- Add or change a workflow in `.github/workflows/`.
- Touch `agent/triage.py`, its prompt contract, or the plan it produces.
- Review a change that claims to be idempotent, exactly-once, or retry-safe.

If a change touches the remediation loop and this skill was not loaded, the change
is incomplete.

## The four non-negotiable rules

### Rule 1: Idempotency is enforced in SQL

Every Supabase write that stores an event must contain:

```sql
INSERT INTO <table> (...) VALUES (...)
ON CONFLICT (event_id) DO NOTHING;
```

Requirements:

- The table has `event_id` as `primary key` or `unique`.
- The write is wrapped in a SQL function (RPC). Application code calls the function.
  Application code never composes `INSERT` strings.
- Producers derive stable IDs with UUIDv5 over stable business keys. Never use a
  fresh random UUID for a retried event.
- Application-side dedupe is not a substitute for the SQL constraint.

### Rule 2: Manual offset commits only

Consumers must:

- Set `enable.auto.commit=False`.
- Process one message at a time.
- Call `consumer.commit(message=msg, asynchronous=False)` only **after** the
  Supabase RPC returns success.
- Never commit when the handler raises. The workflow exits non-zero and the message
  is redelivered on the next run.

Never use `while true`. Every consuming workflow polls a bounded number of messages
(10), processes them, commits, and exits.

The loop is kept alive outside the Python process: each stage's workflow re-arms the
next one with `repository_dispatch`, and `consume-remediate` re-arms`consume-triage`.
That re-arm is gated on the `SELFHEAL_LOOP` repository variable so the whole chain can
be stopped without editing a workflow. The consumer stays bounded either way; the loop
lives in the workflow step, never in the handler.

### Rule 3: SASL/SSL with CA certificate from base64

Every producer and consumer must:

1. Decode `KAFKA_CA_CERT_BASE64` and write it to `/tmp/ca.pem` **before** creating
   the Kafka client.
2. Configure `security.protocol=SASL_SSL`, `sasl.mechanism=SCRAM-SHA-256`,
   `sasl.username`, `sasl.password`, and `ssl.ca.location=/tmp/ca.pem`.
3. Fail loudly if the secret is missing. Never fall back to PLAINTEXT.

Producers must also set `enable.idempotence=True` and `acks=all`.

### Rule 4: OPA default-deny

`policy/remediation.rego` must:

- Define `default allow := false`.
- Deny `target == "production"` unless `input.approved == true`.
- Deny `action == "delete"` unconditionally.
- Deny actions outside the allowlist (`comment_on_issue`, `open_runbook_pr`).
- Return a machine-readable `reason` that the decision event persists verbatim.

Policy evaluation failure is a deny. Never treat a missing OPA binary, timeout, or
parse error as an allow.

## Avro schema evolution rules

1. Karapace Schema Registry is the only serializer path. `producer.py` uses
   `AvroSerializer`; `consumer.py` uses `AvroDeserializer`. Plain JSON is not an
   event format in this repository.
2. Subjects are exactly `incidents-value`, `plans-value`, `decisions-value`,
   `remediations-value`.
3. Evolve additively. New fields must be optional with a `default` and appended at
   the end of the field list.
4. Never rename, retype, or remove a field. Add a new field and stop writing the old
   one instead.
5. Never change a field type across the Avro type families (string to int, int to
   long is allowed only via promotion, and only for integer widening).
6. `schema_version` lives in the record so downstream consumers can branch.
7. Register schemas in every workflow before producing or consuming. Registration
   is idempotent: identical schema means no new version.
8. Backward compatibility must hold. A reader using the previous schema must still
   deserialize new events.

## Tinybird connector rules

1. The Kafka connector runs 24/7 inside Tinybird. Never run Tinybird ingestion in
   GitHub Actions.
2. Each `.datasource` declares an explicit `SCHEMA` with JSONPaths, a `MergeTree`
   engine with `ENGINE_SORTING_KEY`, and `KAFKA_CONNECTION_NAME`, `KAFKA_TOPIC`,
   a unique `KAFKA_GROUP_ID`, and `KAFKA_VALUE_FORMAT avro`.
3. The connection is `TYPE kafka` with `KAFKA_SECURITY_PROTOCOL SASL_SSL`,
   `KAFKA_SASL_MECHANISM SCRAM-SHA-256`, credentials passed through `tb_secret`,
   and the CA PEM supplied through the multiline `KAFKA_SSL_CA_PEM` setting. Never
   commit a credential or a real PEM.
4. Avro decoding needs both `KAFKA_VALUE_FORMAT avro` on the data source and
   `KAFKA_SCHEMA_REGISTRY_URL` on the connection. The registry must expose the same
   subjects the producers use.
5. ClickHouse in Tinybird rejects `Boolean`; use `Bool` or `UInt8`. The `.datasource`
   schema must use the Forward types, not the Classic engine directives.
6. Timestamps are stored as `Int64` epoch milliseconds. Convert in SQL with
   `toDateTime(intDiv(ms, 1000))`. Never rely on implicit JSON timestamp parsing.
7. Kafka data sources are append-only. Deduplicate in pipes with
   `LIMIT 1 BY event_id` before any aggregation.
8. Every analytical endpoint lives in `tinybird/endpoints/`, declares a `TOKEN`,
   ends with `TYPE endpoint`, and returns bounded rows.
9. Name pipes and data sources in `snake_case`. Keep the endpoint output stable; the
   frontend depends on the column names.

## Implementation patterns

- IDs: `stable_id("plan", incident_id, "triage-v1")` style UUIDv5. Fixed namespace
  constant in `kafka/producer.py`.
- Supabase access: `requests.post(f"{SUPABASE_URL}/rest/v1/rpc/{fn}")` with
  `apikey` and `Authorization: Bearer` set to `SUPABASE_SERVICE_ROLE_KEY`.
- GitHub Models: retired 2026-07-30. Never use it. Its host answers `200`,
  `Content-Type: text/plain`, body `OK`, and the OpenAI SDK returns that string
  instead of raising, so a `try`/status check reports success with no inference.
- Models: `agent/llm.py` is the only entry point. `SELFHEAL_LLM_BASE_URL` selects the
  endpoint and `SELFHEAL_LLM_MODEL` the model. The default is OpenRouter's free tier
  (`https://openrouter.ai/api/v1`, `nvidia/nemotron-3-ultra-550b-a55b:free`) with
  `OPENROUTER_API_KEY`. Free slugs are retired and repriced without notice, so
  `complete_json` walks a `FALLBACK_MODELS` list and logs `model_fallback_used` rather
  than failing the run. The Hugging Face router still works if the account has
  credits, but it answers 402 for a free account, so it is not the default.
- Never trust a 200 from a model endpoint. `agent/llm.py` refuses a non-
  `ChatCompletion` response, an empty completion, and a retired host by name.
- Embeddings: `sentence-transformers/all-MiniLM-L6-v2`, CPU, 384 dimensions.
- Remediation actions: comment on an issue, or open a pull request that appends to a
  runbook. No pod restarts, no cluster scaling, no cloud APIs.
- Logging: one JSON object per line on stdout. Include `event_id`, `topic`, and
  `offset` when available.

## Testing checklist

- [ ] `python -m kafka.register_schemas` exits 0 and lists four subjects.
- [ ] Produce the same incident payload twice. `select count(*) from incident_read_model where incident_id = '<id>'` returns 1.
- [ ] Produce the same event twice. Tinybird pipes return one row per `event_id`.
- [ ] `grep -R "enable.auto.commit" kafka/` returns only `False`.
- [ ] `grep -R "ON CONFLICT (event_id) DO NOTHING" supabase/setup.sql` matches every event table.
- [ ] `opa eval -d policy/remediation.rego -I 'data.selfheal.remediation.decision'` with `{"action":"open_runbook_pr","target":"production","approved":false}` returns `allowed: false` and a non-empty reason.
- [ ] Same input with `"approved": true` returns `allowed: true`.
- [ ] `"action": "delete"` is denied even with approval.
- [ ] Every Kafka client step is preceded by `/tmp/ca.pem` creation.
- [ ] `keep-alive.yml` exists with `cron: "0 */12 * * *"`.
- [ ] `consume-remediate.yml` ends with a re-arm step that dispatches
      `selfheal-triage`, and that step is gated on `vars.SELFHEAL_LOOP != 'off'`.
      The re-arm step is the last step, so a failed stage never reaches it.
- [ ] `tb build` succeeds for the connection, four data sources, and two endpoints.
- [ ] `tb --cloud deploy` promotes the branch, and the deploy creates the
      `selfheal_dashboard_read` token.
- [ ] `mttr_trend` and `policy_audit` return rows through the Tinybird API.
- [ ] Frontend loads with an empty console. No shadow, no gradient, no emoji, no icon-in-circle KPI.
- [ ] `DESIGN.md` review passes: MTTR is 48px Inter text, status dot is 8px, table numbers are right-aligned, rows use 1px hairlines.

## Scripts directory

Contributor-local scripts live in `.github/skills/selfheal-engineering/scripts/` when
present. They are never imported by runtime code and never run in CI.

- `check_invariants.sh` - greps the repository for the four rules (auto commit, missing
  `ON CONFLICT`, missing CA write, JSON serialization).
- `smoke_local.sh` - registers schemas, produces one incident, and polls one message
  from each topic to verify credentials.
- `reset_offsets.sh` - deletes the consumer groups created by the workflows so a test
  incident can replay. Destructive; asks for confirmation.

If the directory is absent, run the equivalent commands from the testing checklist by
hand. Do not add these scripts to a workflow.

## Escalation

If a requirement conflicts with these rules, these rules win. If a rule cannot be
satisfied, stop and document the conflict in the pull request. Do not ship a silent
exception.
