# Runbook: elevated 5xx rate on checkout-api

## Symptoms

- `checkout-api` returns HTTP 5xx above 2% for more than five minutes.
- Upstream `payments-gateway` latency above 1200 ms.
- Incident source is `alertmanager`, severity `sev2`, environment `production`.

## First checks

1. Read the incident in the SelfHeal dashboard and confirm the service and environment.
2. Check `payments-gateway` status page and recent deploys for `checkout-api`.
3. Compare error rate with the same hour on the previous day.
4. Confirm the feature flag `checkout.retry_v2` has not been raised recently.

## Safe remediation

SelfHeal only performs two actions:

- `comment_on_issue`: post a summary on the `selfheal` tracking issue.
- `open_runbook_pr`: append this incident's findings to this runbook.

Nothing in this runbook restarts pods, scales clusters, or calls a cloud API.

## Escalation

If the error rate exceeds 10% for ten minutes, page the checkout on-call directly.
Record the page time in the incident summary so MTTR reflects human handoff.

## Follow-up

- Add a regression test for the failing path.
- Update this runbook with the confirmed root cause.
- Link the pull request that fixed the defect.

## SelfHeal remediation 2026-12-07T13:37:56Z

- Incident: `1aeeebfe-2ff2-5cd7-a97b-fb1210e99931`
- Decision: `a45590fe-108b-5365-9130-9235e5f28a63`
- Action: `open_runbook_pr`
- Rationale: Deterministic fallback: no model response available.

## SelfHeal remediation 2026-12-07T15:59:54Z

- Incident: `446a11f7-282b-5606-802f-e27d81a59b48`
- Decision: `56d52f23-d691-5d3a-950c-3be9f067958f`
- Action: `open_runbook_pr`
- Rationale: Deterministic fallback: no model response available.
