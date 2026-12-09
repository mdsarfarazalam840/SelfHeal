# SelfHeal

Event-driven AIOps remediation on permanent free tiers.

Kafka is the immutable event log. Tinybird is the permanent analytical layer.
Supabase is the queryable current-state store. GitHub Actions is the ephemeral
execution engine. OPA decides what may run, and a static dashboard reads three
Tinybird pipes with a read-only token, plus the public GitHub REST API for the
Pipelines panel.

Tinybird holds domain events, not workflow runs, so the dashboard alone could never
show "what is running right now". The Pipelines panel fills that gap by reading
`/repos/{owner}/{repo}/actions/runs` directly. The repository is public, that endpoint
sends `Access-Control-Allow-Origin: *`, and it needs no token, so no credential is
shipped to the browser. The unauthenticated budget is 60 requests per hour per IP,
which is why this panel polls every 90s and ignores the `Watch live` window.

Every event carries a deterministic UUIDv5 `event_id`, so a retry, a redelivery
or a duplicate `workflow_dispatch` is absorbed at every layer instead of
creating a second record.

![SelfHeal platform architecture](docs/diagrams/selfheal-architecture.svg)

All of this is published on GitHub Pages: **[SelfHeal diagrams](https://mdsaifedu.eu.cc/SelfHeal/diagrams/)**.
The same two views exist as editorial figures (light and dark), as interactive
viewers with per-node source passports, and as the static SVGs above.

## Data flow

One log, two projections. Supabase answers "what is true now", one row per
`event_id`. Tinybird answers "what happened over time", deduplicated per pipe.
Neither projection is ever written back into the log.

![SelfHeal event data flow](docs/diagrams/selfheal-dataflow.svg)

## What each piece does

| Component | Runtime | Role |
|---|---|---|
| `produce-incident.yml` | GitHub Actions | Derives `incident_id` and `event_id` (UUIDv5), registers schemas, produces one Avro incident |
| Aiven Kafka | managed, free plan | Append-only log: `incidents`, `plans`, `decisions`, `remediations`, plus a `heartbeat` keep-alive topic |
| Karapace | managed | Avro Schema Registry for the four `*-value` subjects; the only serializer path |
| `consume-triage.yml` + `agent/triage.py` | GitHub Actions | LangGraph: recall runbooks, draft a plan with an open-weight model, clamp it to the allowlist, write the incident read model, produce a plan |
| `consume-policy.yml` + `policy/remediation.rego` | GitHub Actions + OPA | Default-deny evaluation with a machine-readable reason, written before the offset commits |
| `consume-remediate.yml` | GitHub Actions | Executes allowed allowlisted actions only: one issue comment or one runbook pull request |
| Supabase Postgres | managed, free plan | Three read models plus `runbooks` with `vector(384)` embeddings, written through RPC functions only |
| Tinybird | managed, free plan | Kafka connector (24/7) → four Avro datasources → `mttr_trend`, `policy_audit`, `stage_counts` |
| `frontend/` | GitHub Pages | Dependency-free static dashboard on a request budget |

## Event contract

Four domain topics, four Avro subjects, one record each:

| Topic | Subject | Record | Written by |
|---|---|---|---|
| `incidents` | `incidents-value` | `Incident` | `produce-incident.yml` |
| `plans` | `plans-value` | `Plan` | triage agent |
| `decisions` | `decisions-value` | `Decision` | policy stage |
| `remediations` | `remediations-value` | `Remediation` | remediation stage |

Rules that hold for every schema:

- Subjects are exactly the four names above. Plain JSON is not an event format.
- Evolution is additive: new fields are optional, carry a `default`, and are
  appended at the end. Fields are never renamed, retyped or removed.
- `schema_version` travels in the record so consumers can branch.
- Registration is idempotent and runs in every workflow before producing or
  consuming.

`heartbeat` is deliberately outside this contract: it is plain JSON, has no Avro
subject, and Tinybird does not ingest it. Its only job is to keep the free-tier
broker and registry awake every twelve hours.

## Guarantees

The idempotency contract is the highest-priority rule in this repository.

1. `event_id` is a deterministic UUIDv5 over stable business keys. Retries reuse it.
2. Supabase writes go through RPC functions in [`supabase/setup.sql`](supabase/setup.sql).
3. Every RPC `INSERT` ends with `ON CONFLICT (event_id) DO NOTHING`.
4. Consumers run with `enable.auto.commit=False` and process one message at a time.
5. `consumer.commit()` runs only after the handler's Supabase RPC returns.
6. A handler exception exits the job without committing, so the message replays.
7. GitHub side effects use decision markers and existing-PR lookups before creating anything.
8. Tinybird dedupes with `LIMIT 1 BY event_id` in pipes, because Kafka data sources are append-only.

Policy is default-deny and fails closed:

- `default allow := false`; every allow is the absence of a deny rule.
- A production target requires an explicit `approved: true` on the plan.
- `delete`, and any action outside `comment_on_issue` / `open_runbook_pr`, is denied unconditionally.
- A missing OPA binary, a timeout or a parse error is a deny, never an allow.
- The deny reason is persisted verbatim in `decision_read_model` and in the decision event.

Nothing in this system restarts pods, scales clusters or calls a cloud API. The
blast radius is one issue comment or one pull request against a runbook.

## Repository layout

```
.github/skills/selfheal-engineering/SKILL.md   engineering rules (source of truth)
.github/workflows/                             orchestration
kafka/                                         Avro producer, bounded consumer, registration, topics
schemas/                                       four Avro records
agent/triage.py                                LangGraph triage agent
agent/supabase_client.py                       PostgREST auth that handles both key shapes
policy/remediation.rego                        OPA default-deny policy
supabase/setup.sql                             read model, idempotent RPC writers, pgvector recall
tinybird/                                      connection, four data sources, three endpoints
tinybird.config.json                           Forward CLI project config
frontend/                                      static dashboard (config.js included)
runbooks/example_incident.md                   seeded and embedded runbook
docs/diagrams/                                 architecture and data-flow figures used above
DESIGN.md                                      UI specification (source of truth)
AGENTS.md                                      contributor and agent instructions
```

## Prerequisites

- An Aiven Kafka free plan with Karapace Schema Registry enabled.
- A Tinybird workspace and the Forward `tb` CLI.
- A Supabase free project with the `vector` extension available.
- A GitHub repository with Actions enabled.
- Python 3.11 locally for the one-time runbook seed.

## Setup

### 1. Aiven: topics, credentials, CA

Create five topics, two partitions each, replication factor 1 (the free plan):

| Topic | Purpose |
|---|---|
| `incidents` | Incident events |
| `plans` | Triage plans |
| `decisions` | Policy decisions |
| `remediations` | Remediation outcomes |
| `heartbeat` | Keep-alive traffic |

Run the `create-topics` workflow once (Actions → `create-topics` → Run workflow)
or create them in the console. It is safe to re-run: existing topics are reported
and left unchanged. Do not enable auto-topic creation; the workflows depend on the
topics existing.

Create a service user with read/write on all five topics. Download the CA
certificate for the SASL/SCRAM-SHA-256 endpoint and base64-encode the PEM file:

```bash
base64 -w0 ca.pem          # Linux
```

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("ca.pem"))  # Windows
```

That single line is `KAFKA_CA_CERT_BASE64`. Keep the `BEGIN CERTIFICATE` /
`END CERTIFICATE` lines inside the encoded value. Every producer and consumer
decodes it to `/tmp/ca.pem` before the client exists and refuses to fall back to
PLAINTEXT.

### 2. Supabase: run the SQL once

Open the SQL editor and run [`supabase/setup.sql`](supabase/setup.sql). It creates:

- `incident_read_model`, `decision_read_model`, `remediation_read_model`, `runbooks`
- RPC writers `write_incident_read_model`, `write_decision_read_model`,
  `write_remediation_read_model`, each ending in `ON CONFLICT (event_id) DO NOTHING`
- `match_runbooks` for 384-dimension cosine search (HNSW index)
- RLS enabled with no public policies; only the service role can write

Then seed the runbook embeddings locally:

```bash
pip install -r agent/requirements.txt
export SUPABASE_URL="https://<project>.supabase.co"
export SUPABASE_SERVICE_ROLE_KEY="<service-role-key>"
python agent/triage.py --seed-runbooks
```

Or run the `seed-runbooks` workflow. `runbooks.embedding` is `vector(384)` because
the model is `all-MiniLM-L6-v2` running on CPU. Both key shapes are supported: a
legacy `eyJ...` service-role JWT sends `apikey` plus `Authorization`, while an
`sb_secret_...` key sends `apikey` only.

### 3. Tinybird: connection, data sources, endpoints

The project uses the Tinybird Forward CLI. `tinybird.config.json` sets
`dev_mode` to `branch`, so `tb build` validates on a cloud branch and `tb deploy`
promotes it to main.

This workspace is a **Forward** workspace, and that changes two things.

First, the Classic management API is closed. Adding or modifying resources is
refused with `Adding or modifying pipes to this workspace can only be done via
deployments`, the git-release flow is unavailable (`No release on Workspace
'None'`, `No access to git`), and `GET /v0/workspaces/{id}` answers *only available
for Tinybird Classic workspaces*. Nothing can be pushed with a `POST /v0/pipes`.

Second, deployment uses one token, not two. `tb --cloud deploy` authenticates with
the **workspace token** alone and resolves the workspace from it:

```
Running against Tinybird Cloud: Workspace md_sarfarazalam840_workspaceSelfHeal
Authentication method: token from TB_TOKEN environment variable
```

So one secret is enough:

| Secret | CLI variable | Requirement |
|---|---|---|
| `TINYBIRD_TOKEN` | `TB_TOKEN` | workspace token with scope `WORKSPACE:DEPLOY` |
| `TINYBIRD_HOST` | `TB_HOST` | e.g. `https://api.eu-central-1.aws.tinybird.co` |

Not every workspace token has `WORKSPACE:DEPLOY`. The scope is not visible in the
`/v0/tokens` listing, so the only reliable test is to run the deployment check. A
token without it authenticates, resolves the workspace correctly, and then fails at
the last step with:

```
Running against Tinybird Cloud: Workspace md_sarfarazalam840_workspaceSelfHeal
Authentication method: token from TB_TOKEN environment variable
» Validating deployment...
Error: token needs scope WORKSPACE:DEPLOY
```

`tb --cloud token ls` names the candidates, and `tb --cloud token scopes <name>`
prints their scopes. The three tokens that ship with this workspace do **not** carry
`WORKSPACE:DEPLOY`:

| Token | Scope |
|---|---|
| `admin md.sarfarazalam840@gmail.com` | `ADMIN_USER` |
| `workspace admin token` | `ADMIN` |
| `selfheal_dashboard_read` | `PIPES:READ` |

Neither `ADMIN` nor `ADMIN_USER` satisfies the Forward deployment check, so a
dedicated token is required:

```bash
# needs a token with ADMIN or TOKENS to create tokens
tb --cloud token create static selfheal_deploy --scope WORKSPACE:DEPLOY
tb --cloud token scopes selfheal_deploy      # confirms WORKSPACE:DEPLOY
```

Put that value in `TINYBIRD_TOKEN`. `tb --cloud --show-tokens token ls` prints it,
as does the Tokens page in Tinybird Cloud. Deleting it later is
`tb --cloud token rm selfheal_deploy`.

The symptom of a token that is merely *insufficient* is easy to misread, because it
authenticates and lists deployments fine and only fails at the write:

```
Authentication method: token from TB_TOKEN environment variable
Error: workspace requires scope WORKSPACE:DEPLOY for this operation
```

Two operational details follow from this and are easy to get wrong:

- **Install the Forward CLI, not the pip package.** `pip install tinybird-cli`
  installs the *Classic* CLI, whose `tb deploy` speaks the git-release protocol and
  therefore fails against this workspace. The official installer
  (`curl https://tinybird.co | sh`, which runs `uv tool install tinybird`) installs
  the Forward CLI, whose help text reads `Tinybird Forward CLI.`
- **`tinybird/.tinyenv` must exist**, holding `VERSION=0.0.0`. Without it the CLI
  does not treat the folder as a deployment project and falls back to the Classic
  release path.

Deployment is a manual workflow rather than a push side effect:

```bash
# GitHub -> Actions -> tinybird-deploy -> Run workflow
#   apply = false  -> tb --cloud deploy --check   (validates, changes nothing)
#   apply = true   -> tb --cloud deploy           (promotes to live)
```

Locally the same thing is one command:

```bash
cd tinybird
export TB_TOKEN=<workspace token>
export TB_HOST=https://api.eu-central-1.aws.tinybird.co
tb --cloud deploy --check && tb --cloud deploy
```

Dynamic queries in Forward start with a `%` character. `mttr_trend` needs one, and
without it validation fails with *In order to make a query dynamic, it is necessary
to start the query with a % character*.

`mttr_trend` takes two optional parameters, so no caller breaks when they are
omitted:

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `start_ms` | `Int64` | `0` | Lower bound on `incident.detected_at`, epoch ms. `0` means no lower bound |
| `limit` | `Int32` | `2160` | Hourly buckets, newest first. 2160 = 90 days |

The default `limit` of 2160 is what lets the dashboard offer its `30d` and `90d`
ranges. Both parameters are live and verified against the deployed endpoint:

| Request | Rows returned |
|---|---|
| no parameters (default 2160) | 3 |
| `limit=2` | 2 |
| `start_ms=9999999999999` (future, so nothing qualifies) | 0 |

Earlier this pipe returned a hard-coded 168 buckets, which made `30d` and `90d`
behave like `7d`; the range line still reports `history begins <date>` whenever a
window reaches past the oldest bucket, so it never implies it observed more history
than exists.

Authenticate once, then set the connection secrets. The `.connection` file
references them through `tb_secret`, so no credential is committed:

```bash
tb login
tb --cloud secret set AIVEN_KAFKA_BOOTSTRAP_SERVERS "<host:port,host:port>"
tb --cloud secret set AIVEN_KAFKA_USERNAME "<Kafka service user>"
tb --cloud secret set AIVEN_KAFKA_PASSWORD "<Kafka service password>"
tb --cloud secret set KARAPACE_URL "https://<user>:<password>@<registry-host>"
tb --cloud secret set --multiline AIVEN_KAFKA_CA_PEM
```

The last command opens an editor: paste the full PEM, save, exit. Branch
environments do not inherit main secrets, so set the same secrets on each branch
that runs `tb build`.

```bash
git checkout -b tinybird_migration
tb build
tb --cloud deploy
```

`tb build` validates the connection, the four Avro data sources and the three
endpoints server-side. `tb --cloud deploy` promotes the branch to main.

A deploy treats the project as the full workspace state. Remove unrelated
resources first, or deploy from a dedicated workspace; otherwise the deploy stops
with `Data sources can't be deleted`.

The connector runs 24/7 inside Tinybird and is never started from GitHub Actions.
Avro decoding uses `KAFKA_VALUE_FORMAT avro` plus `KAFKA_SCHEMA_REGISTRY_URL` on
the connection, with the same subjects the producers register.

All three pipes declare `TOKEN selfheal_dashboard_read READ`, so the deploy creates
a static read token scoped to those endpoints:

```bash
tb --cloud --show-tokens token ls
```

Put that value in `frontend/config.js` as `TINYBIRD_TOKEN`, or as the
`TINYBIRD_TOKEN` repository secret for Pages (see below). Verify the endpoints:

```bash
curl -s "$TB_HOST/v0/pipes/mttr_trend.json?token=$TB_TOKEN" | head -c 400
curl -s "$TB_HOST/v0/pipes/policy_audit.json?token=$TB_TOKEN" | head -c 400
curl -s "$TB_HOST/v0/pipes/stage_counts.json?token=$TB_TOKEN" | head -c 400
```

### 4. GitHub secrets

Add all nine under Settings → Secrets and variables → Actions:

| Secret | Value |
|---|---|
| `KAFKA_BOOTSTRAP_SERVERS` | Aiven bootstrap servers |
| `KAFKA_USERNAME` | Kafka service user |
| `KAFKA_PASSWORD` | Kafka service password |
| `KAFKA_CA_CERT_BASE64` | base64 CA certificate, one line |
| `KARAPACE_URL` | Karapace Schema Registry URL |
| `KARAPACE_USERNAME` | Schema Registry user |
| `KARAPACE_PASSWORD` | Schema Registry password |
| `SUPABASE_URL` | `https://<project>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service role key |

`GITHUB_TOKEN` is provided by Actions and authenticates the `gh` CLI. Model calls use
`OPENROUTER_API_KEY` through `agent/llm.py`, which is the only model entry point. The
endpoint and model are `SELFHEAL_LLM_BASE_URL` and `SELFHEAL_LLM_MODEL`; the default is
OpenRouter's free tier. GitHub Models was retired on 2026-07-30 and the Hugging Face
router now bills for inference (HTTP 402 on a free account), so neither is the default.

### 5. Frontend (GitHub Pages)

```bash
cd frontend
python -m http.server 8000
# open http://localhost:8000
```

The page renders sample data until `TINYBIRD_TOKEN` in `frontend/config.js` is a
real token; the console stays clean in both modes.

`.github/workflows/pages.yml` publishes `frontend/` on every push that touches it,
injects `TINYBIRD_TOKEN` from the repository secret at deploy time, fails the
deploy if the placeholder `__TINYBIRD_TOKEN__` survives, and versions `app.js` /
`app.css` with the commit id so a CDN edge copy can never win. Set Pages to
**GitHub Actions** under Settings → Pages once:

```bash
gh secret set TINYBIRD_TOKEN --repo <owner>/<repo>
```

The deployed page is public and the token is visible to anyone who loads it, which
is why it must stay a `READ`-only pipe token and never an admin token.

## Run the loop

Actions → `produce-incident` → Run workflow. Fill the inputs. `approved` defaults
to `false`, which means a production target is denied by OPA.

The stage does the following, in order:

1. writes `/tmp/ca.pem` from the secret,
2. registers the four Avro subjects,
3. derives `incident_id` and `event_id` deterministically from the payload,
4. produces the Avro incident,
5. dispatches `consume-triage`.

Each consumer polls at most 10 messages, writes Supabase, commits and exits.
`consume-triage` and `consume-policy` dispatch the next stage, and
`consume-remediate` re-arms `consume-triage`, so the chain is a closed loop that keeps
polling until you stop it. The re-arm step is skipped when the repository variable
`SELFHEAL_LOOP` is `off`; that is the kill switch. A stage that fails exits before its
re-arm step, so a broken stage parks the loop instead of spinning on it.

The `*/5` schedules are a backstop only. GitHub treats schedules as best-effort and on
this repository they have fired hours apart, not every 5 minutes, so nothing depends on
them. They exist to restart a parked loop, and one manual `workflow_dispatch` does the
same thing immediately.

| Workflow | Trigger | Polls | Produces |
|---|---|---|---|
| `produce-incident.yml` | manual | – | `incidents` |
| `create-topics.yml` | manual | – | five topics |
| `consume-triage.yml` | every 5 min, dispatch | `incidents` (10) | `plans` |
| `consume-policy.yml` | every 5 min, dispatch | `plans` (10) | `decisions` |
| `consume-remediate.yml` | every 5 min, dispatch | `decisions` (10) | `remediations`, re-arms triage |
| `keep-alive.yml` | every 12 h | – | `heartbeat` |
| `seed-runbooks.yml` | manual | – | runbook embeddings |
| `check-registry.yml` | manual | – | sanitized registry diagnostics |
| `pages.yml` | push to `frontend/` | – | Pages deploy |

## Verification

### Duplicate event

Run `produce-incident` twice with the same inputs (or the same `incident_key`).

```sql
select count(*) from incident_read_model where incident_id = '<id>';    -- 1
select count(*) from decision_read_model where incident_id = '<id>';    -- 1 per approval state
select count(*) from remediation_read_model where incident_id = '<id>'; -- 1
```

Kafka replays reuse `event_id`, so `ON CONFLICT (event_id) DO NOTHING` absorbs them.
Tinybird pipes dedupe with `LIMIT 1 BY event_id`.

### Policy denial

Run with `environment: production` and `approved: false`, then:

```sql
select action, target, allowed, reason
from decision_read_model
order by decided_at desc
limit 1;
```

Expect `allowed = false` and a reason containing
`target_production_requires_approval`. Re-run with `approved: true` to see an
allowed decision.

### Policy locally

```bash
echo '{"action":"open_runbook_pr","target":"production","approved":false,"environment":"production"}' \
  | opa eval --format=json --stdin-input --data policy/remediation.rego \
    'data.selfheal.remediation.decision'
```

`action: "delete"` is always denied, even with approval.

### Invariants

```bash
grep -R "enable.auto.commit" kafka/                     # only False
grep -R "ON CONFLICT (event_id) DO NOTHING" supabase/setup.sql
grep -R "ssl.ca.location" kafka/ .github/workflows/
python -m kafka.register_schemas                        # exits 0, lists four subjects
```

The full checklist lives in
[`.github/skills/selfheal-engineering/SKILL.md`](.github/skills/selfheal-engineering/SKILL.md)
under "Testing checklist". Run it before any pull request that touches the loop.

## Operations

### Troubleshooting

| Symptom | Check |
|---|---|
| `KAFKA_CA_CERT_BASE64 is not set` | Secret missing or contains newlines; base64 must be one line |
| Avro deserialization error | `KARAPACE_URL`, or a schema was edited without a new version |
| Consumer processes nothing | Topic is empty, or the group offset is already at the end |
| Supabase RPC 404 | `supabase/setup.sql` not applied, or `notify pgrst, 'reload schema'` never ran |
| Supabase 401 with an `sb_secret_` key | The key shape rejects a `Bearer` header; `agent/supabase_client.py` already sends `apikey` only |
| Decision reason is `default_deny` | OPA failed to evaluate; read the job log, never treat it as an allow |
| Tinybird endpoint empty | Connector credentials, topic name, or Avro decode failure |
| Frontend shows sample data | `TINYBIRD_TOKEN` still a placeholder, or token scope/CORS |
| Aiven broker paused | Run `keep-alive` manually, then confirm the schedule is enabled |

### Resetting a stage

Consumer offsets are the replay control. Deleting a group makes the next run
re-read from `earliest`; every write is idempotent, so a re-read cannot duplicate
rows. Do this deliberately, never to make a test pass:

```bash
# client.properties holds the same SASL_SSL settings as the workflows
kafka-consumer-groups.sh --bootstrap-server "$KAFKA_BOOTSTRAP_SERVERS" \
  --command-config client.properties --describe --group selfheal-triage
kafka-consumer-groups.sh --bootstrap-server "$KAFKA_BOOTSTRAP_SERVERS" \
  --command-config client.properties --delete --group selfheal-triage
```

## Known limits

- The loop is kept alive by its own dispatch chain, not by the schedule. A cycle
  takes as long as the three stages take, roughly 3-5 minutes, and a backlog drains
  at 10 events per stage per cycle. Raise `--max-messages` deliberately, not by
  default.
- GitHub Actions schedules are best-effort; here they are effectively unusable, so
  the schedule is never the mechanism that keeps the loop alive. Set the repository
  variable `SELFHEAL_LOOP=off` to stop the loop; dispatch a stage manually to resume.
- The Tinybird free plan allows 1,000 requests per day for the whole
  organization. One dashboard cycle costs three requests, so the page is
  budgeted: idle refresh every 120 s, a `Watch live` mode at 5 s for at most
  120 s (72 requests), and no polling at all while the tab is hidden. A permanent
  5 s cadence would exhaust the day in about an hour.
- Kafka retention on the free plan is finite, so Tinybird is the durable history
  and Supabase is the durable state. Re-derive either projection from the log
  while retention still covers the window you need.
- `remediate` only comments on issues and opens runbook pull requests.
  Destructive actions are out of scope by design, and no code path can add them
  without a policy change.
- Free-tier services may pause. `keep-alive.yml` exists for that reason and is
  mandatory.

## Security model

- Every Kafka client uses `SASL_SSL` + `SCRAM-SHA-256` + `ssl.ca.location`, with
  producers also at `enable.idempotence=True` and `acks=all`.
- Secrets live only in GitHub Actions secrets and Tinybird workspace secrets. The
  connection file references them through `tb_secret`; no credential is committed.
- Supabase has RLS enabled with no public policies and revokes execute from
  `anon`/`authenticated`, so the read models are not publicly readable.
- The dashboard token is a static `READ`-only pipe token, injected at deploy time
  and never committed.
- `kafka/check_registry.py` prints scheme, host, port and status only, never the
  URL userinfo or the secret.
- `.tinyb`, `.env*`, `*.pem` and `__pycache__` are gitignored.

## Contributing

- Engineering rules: [`.github/skills/selfheal-engineering/SKILL.md`](.github/skills/selfheal-engineering/SKILL.md).
  Load it before writing a producer, consumer, SQL, Tinybird asset or workflow.
- Design rules: [`DESIGN.md`](DESIGN.md). Load it before touching `frontend/`.
- Agent instructions: [`AGENTS.md`](AGENTS.md).

If a change conflicts with either document, the document wins: update it first,
then the code. Never relax any of the eight idempotency rules to make a test pass;
fix the `event_id` derivation instead.

## Diagrams

Every figure is verified against the committed revision, so each box and arrow is
traceable to a file in this repository. Three forms are published:

| Form | Location | Use |
|---|---|---|
| Editorial figure | [`diagrams/selfheal-loop.html`](diagrams/selfheal-loop.html), [`diagrams/selfheal-events.html`](diagrams/selfheal-events.html) (+ `-dark`) | reading, print, screenshots; summary cards |
| Interactive viewer | [`diagrams/`](diagrams/) → <https://mdsaifedu.eu.cc/SelfHeal/diagrams/> | passports with source lines, Live/Still, SVG export |
| Static SVG | `docs/diagrams/*.svg` | what the README embeds, readable without JavaScript |

Two toolchains produce them. Archify renders the interactive viewers and the
SVGs; the editorial pair is built to the Diagram Design system
(`paper`/`ink`/`accent` roles, Instrument Serif + Geist, orthogonal connectors,
1px hairlines, no shadows). Both are held to the same rules: orthogonal routes
only, masked labels, one accent per figure.

The editorial skin is pinned by [`.diagram-design`](.diagram-design), which names
the `selfheal` profile in `~/.diagram-design/profiles/`. `docs/diagrams/build/`
reads that profile's role table and derives every fill as `role @ opacity`, so a
token change in the profile changes all four figures on the next build.

The editable candidates live outside the repository history in `.archify/`
(gitignored). Regenerate the Archify figures with its CLI:

```bash
node ~/.agents/skills/archify/bin/archify.mjs finalize architecture <candidate.json> <out.html> --repo-root .
node ~/.agents/skills/archify/bin/archify.mjs export-svg architecture <candidate.json> docs/diagrams/selfheal-architecture.svg --theme dark
```

Re-run the same two commands with `dataflow` for the second figure. The editorial
pair is regenerated by `python docs/diagrams/build/build_diagrams.py`, which emits
all four files from the pinned profile, and is checked with the Diagram Design
`self_check.py` and `verify_geometry.py` scripts before delivery.

Update the candidates when the topology changes; the diagrams are documentation,
not an artifact to be trusted blindly.
