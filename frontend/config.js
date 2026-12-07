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
  LIVE_WINDOW_MS: 120000
};
