# SelfHeal

Event-driven AIOps remediation on permanent free tiers.

Kafka is the immutable event log. Tinybird is the permanent analytical layer.
Supabase is the queryable current-state store. GitHub Actions is the ephemeral
execution engine. The dashboard is a static site that reads three Tinybird pipes.

```
produce-incident.yml
        |
        v
  incidents (Kafka, Avro via Karapace) ---- Tinybird Kafka connector ---- incidents.datasource
        |                                                                        |
        v                                                                        |
  consume-triage.yml (LangGraph, GitHub Models) -> plans ------------------------+
        |                                                                        |
        v                                                                        |
  consume-policy.yml (OPA, default deny) -> decisions ---------------------------+
        |                                                                        |
        v                                                                        |
  consume-remediate.yml (issue comment / runbook PR) -> remediations ------------+
                                                                                 |
                                    Tinybird pipes: mttr_trend, policy_audit,    |
                                                    stage_counts                 |
                                                                                 |
                                                                                 v
                                                              frontend/ static dashboard
```

## Repository layout

```
.github/skills/selfheal-engineering/SKILL.md   engineering rules (source of truth)
.github/workflows/                             orchestration
kafka/                                         Avro producer, bounded consumer, registration
schemas/                                       four Avro records
agent/triage.py                                LangGraph triage agent
policy/remediation.rego                        OPA default-deny policy
supabase/setup.sql                             read model + idempotent RPC writers
tinybird/                                      connection, data sources, endpoints
tinybird.config.json                           Forward CLI project config
frontend/                                      static dashboard (config.js included)
runbooks/example_incident.md                   seeded and embedded runbook
DESIGN.md                                      UI specification (source of truth)
AGENTS.md                                      contributor and agent instructions
```

## Prerequisites

- Aiven Kafka free plan with Karapace Schema Registry enabled.
- Tinybird workspace and the Forward `tb` CLI.
- Supabase free project with the `vector` extension available.
- A GitHub repository with Actions enabled.
- Python 3.11 locally for the one-time runbook seed.

## 1. Aiven: topics, credentials, CA

Create five topics, two partitions each, replication factor 1 (the free plan):

| Topic | Purpose |
|---|---|
| `incidents` | Incident events |
| `plans` | Triage plans |
| `decisions` | OPA decisions |
| `remediations` | Remediation outcomes |
| `heartbeat` | Keep-alive traffic |

Keep the default retention. Do not enable auto-topic creation; the workflows depend
on the topics existing.

Create them in the Aiven console, or run the `create-topics` workflow once
(Actions > `create-topics` > Run workflow). It creates all five with two partitions
and replication factor 1, and is safe to re-run.

Create a service user with read/write on all five topics. Download the CA certificate
for the SASL/SCRAM-SHA-256 endpoint, then base64-encode the PEM file:

```bash
base64 -w0 ca.pem          # Linux
```

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("ca.pem"))  # Windows
```

The base64 output is the `KAFKA_CA_CERT_BASE64` secret. It must be a single line. The
decoded value is a PEM file, so do not strip the `BEGIN CERTIFICATE` / `END
CERTIFICATE` lines before encoding.

## 2. Supabase: run the SQL once

Open the Supabase SQL editor and run the contents of [`supabase/setup.sql`](supabase/setup.sql).
It creates:

- `incident_read_model`, `decision_read_model`, `remediation_read_model`, `runbooks`
- RPC writers `write_incident_read_model`, `write_decision_read_model`,
  `write_remediation_read_model`, each ending in `ON CONFLICT (event_id) DO NOTHING`
- `match_runbooks` for 384-dimension cosine search
- RLS enabled with no public policies; only the service role can write

Then seed the runbook embeddings locally:

```bash
pip install -r agent/requirements.txt
export SUPABASE_URL="https://<project>.supabase.co"
export SUPABASE_SERVICE_ROLE_KEY="<service-role-key>"
python agent/triage.py --seed-runbooks
```

`runbooks.embedding` is `vector(384)` because the model is `all-MiniLM-L6-v2`.

## 3. Tinybird: connection, data sources, endpoints

The project uses the Tinybird Forward CLI. `tinybird.config.json` sets `dev_mode`
to `branch`, so `tb build` deploys the project to a cloud branch and `tb deploy`
promotes it to main.

Authenticate once:

```bash
tb login
```

Set the connection secrets in the workspace. The `.connection` file references
them through `tb_secret`, so no credential is committed:

```bash
tb --cloud secret set AIVEN_KAFKA_BOOTSTRAP_SERVERS "<host:port,host:port>"
tb --cloud secret set AIVEN_KAFKA_USERNAME "<Kafka service user>"
tb --cloud secret set AIVEN_KAFKA_PASSWORD "<Kafka service password>"
tb --cloud secret set KARAPACE_URL "https://<user>:<password>@<registry-host>"
tb --cloud secret set --multiline AIVEN_KAFKA_CA_PEM
```

The last command opens an editor. Paste the full PEM, save, and exit. Branch
environments do not inherit main secrets, so set the same secrets on each branch
that runs `tb build`.

Build, then deploy:

```bash
git checkout -b tinybird_migration
tb build
tb --cloud deploy
```

`tb build` validates the connection, the four Avro data sources, and both
endpoints server-side. `tb --cloud deploy` promotes the branch to main.

A deploy treats the project as the full workspace state. Remove unrelated
resources first, or deploy from a dedicated workspace; otherwise the deploy stops
with `Data sources can't be deleted`.

The connector runs 24/7 inside Tinybird. It is never started from GitHub Actions.
Avro decoding uses `KAFKA_VALUE_FORMAT avro` plus `KAFKA_SCHEMA_REGISTRY_URL` on
the connection, with the same four subjects the producers register.

All three pipes declare `TOKEN selfheal_dashboard_read READ`, so the deploy creates
a static read token scoped to all three endpoints:

```bash
tb --cloud --show-tokens token ls
```

Put that value in `frontend/config.js` as `TINYBIRD_TOKEN`.

Verify the endpoints:

```bash
curl -s "$TB_HOST/v0/pipes/mttr_trend.json?token=$TB_TOKEN" | head -c 400
curl -s "$TB_HOST/v0/pipes/policy_audit.json?token=$TB_TOKEN" | head -c 400
curl -s "$TB_HOST/v0/pipes/stage_counts.json?token=$TB_TOKEN" | head -c 400
```

## 4. GitHub secrets

Add all nine under Settings > Secrets and variables > Actions:

| Secret | Value |
|---|---|
| `KAFKA_BOOTSTRAP_SERVERS` | Aiven bootstrap servers |
| `KAFKA_USERNAME` | Kafka service user |
| `KAFKA_PASSWORD` | Kafka service password |
| `KAFKA_CA_CERT_BASE64` | base64 CA certificate |
| `KARAPACE_URL` | Karapace Schema Registry URL |
| `KARAPACE_USERNAME` | Schema Registry user from the Aiven console |
| `KARAPACE_PASSWORD` | Schema Registry password from the Aiven console |
| `SUPABASE_URL` | `https://<project>.supabase.co` |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service role key |

`GITHUB_TOKEN` is provided by Actions. Give the triage workflow `models: read` (already
set in the workflow file) so GitHub Models accepts the token. No other API keys are
used.

## 5. Run the loop

Actions > `produce-incident` > Run workflow. Fill the inputs. `approved` defaults to
`false`, which means a production target will be denied by OPA.

The workflow:

1. writes `/tmp/ca.pem` from the secret,
2. registers the four Avro subjects,
3. derives `incident_id` and `event_id` deterministically from the payload,
4. produces the Avro incident,
5. dispatches `consume-triage`.

Each consumer polls at most 10 messages, writes Supabase, commits, and dispatches the
next stage. Schedules run every 5 minutes even when no dispatch arrives.

## 6. Frontend deployment (GitHub Pages)

```bash
cd frontend
python -m http.server 8000
# open http://localhost:8000
```

The page renders sample data until `TINYBIRD_TOKEN` in `frontend/config.js` is a real
token. The console stays clean in both modes.

For GitHub Pages, `.github/workflows/pages.yml` publishes `frontend/` on every
push that touches it. The workflow injects `TINYBIRD_TOKEN` from the repository
secret into `frontend/config.js` at deploy time, so no token is committed:

```bash
gh secret set TINYBIRD_TOKEN --repo <owner>/<repo>
```

Set Pages to **GitHub Actions** under Settings > Pages once. The deployed copy is
public; the token is the read-only `selfheal_dashboard_read` pipe token, so keep it
scoped to READ on those two endpoints and never replace it with an admin token.

Commit no token: `config.js` keeps `TINYBIRD_TOKEN: "__TINYBIRD_TOKEN__"` and the
workflow refuses to deploy while the placeholder is still present.

## 7. Verification

### Duplicate event

Run `produce-incident` twice with the same inputs (or the same `incident_key`).

```sql
select count(*) from incident_read_model where incident_id = '<id>';   -- 1
select count(*) from decision_read_model where incident_id = '<id>';   -- 1 per approval state
select count(*) from remediation_read_model where incident_id = '<id>'; -- 1
```

Kafka replays reuse `event_id`, so `ON CONFLICT (event_id) DO NOTHING` absorbs them.
Tinybird pipes dedupe with `LIMIT 1 BY event_id`.

### Policy denial

Run with `environment: production` and `approved: false`. Then:

```sql
select action, target, allowed, reason
from decision_read_model
order by decided_at desc
limit 1;
```

Expect `allowed = false` and a reason containing
`target_production_requires_approval`. Re-run with `approved: true` to see an allowed
decision.

### Policy locally

```bash
echo '{"action":"open_runbook_pr","target":"production","approved":false,"environment":"production"}' \
  | opa eval --format=json --stdin-input --data policy/remediation.rego \
    'data.selfheal.remediation.decision'
```

`action: "delete"` is always denied, even with approval.

### Keep-alive

`keep-alive.yml` runs at `0 */12 * * *` and produces a JSON heartbeat to the
`heartbeat` topic. The heartbeat is intentionally not an Avro domain event and is not
ingested by Tinybird. It exists only to keep the free-tier broker awake.

## 8. Troubleshooting

| Symptom | Check |
|---|---|
| `KAFKA_CA_CERT_BASE64 is not set` | Secret missing or contains newlines; base64 must be one line |
| Avro deserialization error | Schema registry URL, or a schema was edited without a new version |
| Consumer processes nothing | Topic has no messages, or the group offset is already at the end |
| Supabase RPC 404 | `supabase/setup.sql` not executed, or the function name changed |
| Decision reason is `default_deny` | OPA failed to evaluate; inspect the workflow log, never treat it as an allow |
| Tinybird endpoint empty | Connector credentials, Kafka topic name, or Avro decode failure |
| Frontend shows sample data | `TINYBIRD_TOKEN` still a placeholder, or CORS/token scope |
| Aiven broker paused | Run `keep-alive` manually, then confirm the schedule is enabled |

## 9. Design and engineering contracts

- Every Supabase event write ends in `ON CONFLICT (event_id) DO NOTHING`.
- Every consumer sets `enable.auto.commit=False` and commits after the RPC.
- Every Kafka client writes `/tmp/ca.pem` before construction.
- No Avro subject is registered as JSON.
- Every Tinybird data source references the `aiven_kafka` connection.
- `keep-alive.yml` is mandatory.
- The frontend follows `DESIGN.md`: 48px MTTR text, 8px status dot, timeline SVG,
  right-aligned numbers, 1px hairlines, no shadows, no gradients, no emoji.

## 10. Known limits

- GitHub Actions schedules are best-effort; the 5-minute cadence is not a hard SLA.
- Tinybird free plan allows 1,000 requests per day for the whole organization. One
  dashboard cycle costs three requests, so the page is budgeted: idle refresh every
  120 s, a `Watch live` mode at 5 s for at most 120 s (72 requests), and no polling
  at all while the tab is hidden. Keep one tab open; a permanent 5 s cadence would
  exhaust the day in about an hour.
- Kafka consumer groups process at most 10 messages per run. A backlog drains at 10
  events per 5 minutes per stage. Raise `--max-messages` deliberately, not by default.
- `remediate` only comments on issues and opens runbook pull requests. Destructive
  actions are out of scope by design.
