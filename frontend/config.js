/* SelfHeal frontend configuration.
 *
 * Replace TINYBIRD_TOKEN with a Tinybird token that has read access to the
 * mttr_trend, policy_audit and stage_counts endpoints. The token is visible to
 * anyone who can load this page, so create a scoped read-only token, never an
 * admin token.
 *
 * Refresh budget: the Tinybird free plan allows 1,000 requests per day for the
 * whole organization and one cycle costs three, so the idle cadence is 120s and
 * the 5s cadence only runs inside an opt-in two-minute window.
 */
window.SELFHEAL_CONFIG = {
  TINYBIRD_HOST: "https://api.eu-central-1.aws.tinybird.co",
  TINYBIRD_TOKEN: "__TINYBIRD_TOKEN__",
  MTTR_ENDPOINT: "/v0/pipes/mttr_trend.json",
  POLICY_AUDIT_ENDPOINT: "/v0/pipes/policy_audit.json",
  STAGE_COUNTS_ENDPOINT: "/v0/pipes/stage_counts.json",
  REFRESH_MS: 120000,
  LIVE_REFRESH_MS: 5000,
  LIVE_WINDOW_MS: 120000,
  // Pipelines panel. The repository is public, so the GitHub REST API answers
  // without a token and sends Access-Control-Allow-Origin: *. The limit is 60
  // requests per hour per IP, so this cadence is deliberately slow and ignores
  // the Watch live window. Polling is deliberately slow so interactive use
  // (status filters, paging) has budget left over. No credential is shipped.
  GITHUB_REPO: "mdsarfarazalam840/SelfHeal",
  ACTIONS_REFRESH_MS: 300000,
  ACTIONS_PAGE_SIZE: 10
};
