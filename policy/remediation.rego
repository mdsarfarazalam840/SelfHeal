# SelfHeal remediation policy.
#
# Default deny. Every allow is the absence of a deny, and every deny carries a
# machine-readable reason that consume-policy.yml writes to decision_read_model.
#
# Evaluate:
#   opa eval --format=json --stdin-input --data policy/remediation.rego \
#     'data.selfheal.remediation.decision'

package selfheal.remediation

import rego.v1

policy_version := "selfheal-policy/1.0.0"

# Only actions that are safe inside the GitHub ecosystem.
allowed_actions := {
	"comment_on_issue",
	"open_runbook_pr",
}

allowed_targets := {
	"production",
	"staging",
	"development",
}

default allow := false

deny contains "action_missing" if {
	not input.action
}

deny contains "action_delete_forbidden" if {
	input.action == "delete"
}

deny contains "action_delete_forbidden" if {
	startswith(lower(input.action), "delete")
}

deny contains "action_not_allowlisted" if {
	input.action
	not allowed_actions[input.action]
}

deny contains "target_missing" if {
	not input.target
}

deny contains "target_unknown" if {
	input.target
	not allowed_targets[input.target]
}

# Production requires an explicit approval flag on the plan.
deny contains "target_production_requires_approval" if {
	input.target == "production"
	not input.approved == true
}

deny contains "environment_production_requires_approval" if {
	input.environment == "production"
	not input.approved == true
}

allow if {
	count(deny) == 0
}

reason := msg if {
	count(deny) > 0
	msg := concat("; ", sort(deny))
}

reason := "allowed: action allowlisted and no deny rule matched" if {
	count(deny) == 0
}

decision := {
	"allowed": allow,
	"reason": reason,
	"policy_version": policy_version,
	"denies": sort(deny),
}
