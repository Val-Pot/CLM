-- CLM migration 0004: extensible JSON parameters for contribution inputs and acceptance
-- SQLite. Apply after 0001_bootstrap.sql, 0002_agreements.sql and 0003_contribution_workflow.sql.
--
-- Parameters are stored as JSON objects rather than a growing set of dedicated columns.
-- Keep relational columns for identity, relationships, lifecycle status and integrity.
-- JSON examples (illustrative only; these are not inserted as data):
--
-- contribution_input.parameters_json for a Founder work contribution:
-- {
--   "work": {
--     "unit": "work_package",
--     "package_codes": ["FND-01", "FND-02"],
--     "grouping_policy": "parties_may_agree_at_acceptance"
--   },
--   "attribution": {
--     "participant_role": "FOUNDER",
--     "tooling": ["ChatGPT"]
--   },
--   "measurement": {
--     "actual_time": null,
--     "norm_hours": null,
--     "method": null
--   },
--   "valuation": {
--     "rate": null,
--     "risk_coefficient": null,
--     "amount": null,
--     "currency": null
--   }
-- }
--
-- contribution_input.parameters_json for the planned 500 RUB cash contribution:
-- {
--   "cash": {
--     "amount": "500",
--     "currency": "RUB",
--     "purpose": "fund_freelancer_contract"
--   },
--   "funding": {
--     "status": "planned",
--     "escrow": "freelance_marketplace_guarantee",
--     "release_condition": "contract_completion",
--     "recipient": "freelancer"
--   }
-- }
--
-- acceptance.parameters_json for agreed acceptance grouping:
-- {
--   "grouping": {
--     "group_id": "agreed-group-identifier",
--     "package_codes": ["FND-01", "FND-02"],
--     "basis": "mutual_agreement",
--     "decision_scope": "group_or_individual"
--   }
-- }
--
-- JSON is descriptive data. It does not replace the relational foreign keys,
-- does not itself recognize a contribution, and does not create a payment.

PRAGMA foreign_keys = ON;

ALTER TABLE contribution_input
  ADD COLUMN parameters_json TEXT NOT NULL DEFAULT '{}'
  CHECK (
    json_valid(parameters_json)
    AND json_type(parameters_json) = 'object'
  );

ALTER TABLE acceptance
  ADD COLUMN parameters_json TEXT NOT NULL DEFAULT '{}'
  CHECK (
    json_valid(parameters_json)
    AND json_type(parameters_json) = 'object'
  );
