/* SelfHeal frontend configuration.
 *
 * Replace TINYBIRD_TOKEN with a Tinybird token that has read access to the
 * mttr_trend and policy_audit endpoints. The token is visible to anyone who can
 * load this page, so create a scoped read-only token, never an admin token.
 */
window.SELFHEAL_CONFIG = {
  TINYBIRD_HOST: "https://api.eu-central-1.aws.tinybird.co",
  TINYBIRD_TOKEN: "__TINYBIRD_TOKEN__",
  MTTR_ENDPOINT: "/v0/pipes/mttr_trend.json",
  POLICY_AUDIT_ENDPOINT: "/v0/pipes/policy_audit.json",
  STAGE_COUNTS_ENDPOINT: "/v0/pipes/stage_counts.json",
  REFRESH_MS: 60000
};
