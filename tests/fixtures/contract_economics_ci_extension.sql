-- CI-only extension for the contract repayment E2E.
-- Not part of db/sqlite/schema.sql and not a canonical/production schema.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS ci_project_income_events (
  income_event_id BLOB PRIMARY KEY CHECK(typeof(income_event_id)='blob' AND length(income_event_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  income_amount TEXT NOT NULL,
  eligible_expenses TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  source_reference TEXT NOT NULL CHECK(length(trim(source_reference)) BETWEEN 1 AND 200),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  CHECK(CAST(income_amount AS NUMERIC)>=0),
  CHECK(CAST(eligible_expenses AS NUMERIC)>=0)
);

CREATE TABLE IF NOT EXISTS ci_compensation_obligations (
  obligation_id BLOB PRIMARY KEY CHECK(typeof(obligation_id)='blob' AND length(obligation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  executor_participant_id BLOB NOT NULL CHECK(typeof(executor_participant_id)='blob' AND length(executor_participant_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  principal TEXT NOT NULL CHECK(CAST(principal AS NUMERIC)>0),
  paid TEXT NOT NULL DEFAULT '0.00' CHECK(CAST(paid AS NUMERIC)>=0 AND CAST(paid AS NUMERIC)<=CAST(principal AS NUMERIC))
);

CREATE TABLE IF NOT EXISTS ci_repayment_allocations (
  allocation_id BLOB PRIMARY KEY CHECK(typeof(allocation_id)='blob' AND length(allocation_id)=16),
  income_event_id BLOB NOT NULL REFERENCES ci_project_income_events(income_event_id),
  obligation_id BLOB NOT NULL REFERENCES ci_compensation_obligations(obligation_id),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(CAST(amount AS NUMERIC)>0),
  UNIQUE(income_event_id, obligation_id)
);

CREATE TABLE IF NOT EXISTS ci_settlements (
  settlement_id BLOB PRIMARY KEY CHECK(typeof(settlement_id)='blob' AND length(settlement_id)=16),
  allocation_id BLOB NOT NULL UNIQUE REFERENCES ci_repayment_allocations(allocation_id),
  obligation_id BLOB NOT NULL REFERENCES ci_compensation_obligations(obligation_id),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(CAST(amount AS NUMERIC)>0),
  status TEXT NOT NULL CHECK(status IN ('PENDING','PAID'))
);

CREATE TABLE IF NOT EXISTS ci_settlement_confirmations (
  settlement_id BLOB NOT NULL REFERENCES ci_settlements(settlement_id),
  party_role TEXT NOT NULL CHECK(party_role IN ('FOUNDER','EXECUTOR')),
  confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
  confirmed_at TEXT NOT NULL,
  PRIMARY KEY(settlement_id, party_role)
);

CREATE TRIGGER IF NOT EXISTS trg_ci_income_no_update
BEFORE UPDATE ON ci_project_income_events BEGIN
  SELECT RAISE(ABORT, 'CI income events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_income_no_delete
BEFORE DELETE ON ci_project_income_events BEGIN
  SELECT RAISE(ABORT, 'CI income events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_allocation_no_update
BEFORE UPDATE ON ci_repayment_allocations BEGIN
  SELECT RAISE(ABORT, 'CI repayment allocations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_allocation_no_delete
BEFORE DELETE ON ci_repayment_allocations BEGIN
  SELECT RAISE(ABORT, 'CI repayment allocations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_confirmation_no_update
BEFORE UPDATE ON ci_settlement_confirmations BEGIN
  SELECT RAISE(ABORT, 'CI settlement confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_confirmation_no_delete
BEFORE DELETE ON ci_settlement_confirmations BEGIN
  SELECT RAISE(ABORT, 'CI settlement confirmations are append-only');
END;

-- Agreement publication requires explicit consent to the exact immutable version.
CREATE TABLE IF NOT EXISTS ci_agreement_version_confirmations (
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  agreement_party_id BLOB NOT NULL CHECK(typeof(agreement_party_id)='blob' AND length(agreement_party_id)=16),
  party_role TEXT NOT NULL CHECK(party_role IN ('FOUNDER','EXECUTOR')),
  raw_text_hash BLOB NOT NULL CHECK(typeof(raw_text_hash)='blob' AND length(raw_text_hash)=32),
  parameterized_text_hash BLOB NOT NULL CHECK(typeof(parameterized_text_hash)='blob' AND length(parameterized_text_hash)=32),
  confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
  confirmed_at TEXT NOT NULL,
  PRIMARY KEY(agreement_version_id, agreement_party_id)
);
CREATE TABLE IF NOT EXISTS ci_work_item_agreements (
  work_item_id BLOB PRIMARY KEY REFERENCES work_items(work_item_id),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16)
);
CREATE TABLE IF NOT EXISTS ci_obligation_sources (
  obligation_id BLOB NOT NULL REFERENCES ci_compensation_obligations(obligation_id),
  contribution_input_id BLOB NOT NULL CHECK(typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  PRIMARY KEY(obligation_id, contribution_input_id),
  UNIQUE(contribution_input_id)
);
CREATE TRIGGER IF NOT EXISTS trg_ci_agreement_confirmation_no_update
BEFORE UPDATE ON ci_agreement_version_confirmations BEGIN
  SELECT RAISE(ABORT, 'CI agreement confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_agreement_confirmation_no_delete
BEFORE DELETE ON ci_agreement_version_confirmations BEGIN
  SELECT RAISE(ABORT, 'CI agreement confirmations are append-only');
END;

-- Structured, version-bound repayment economics. The rate and principal are
-- never accepted from income-allocation or payout requests.
CREATE TABLE IF NOT EXISTS ci_repayment_policies (
  agreement_version_id BLOB PRIMARY KEY CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  principal TEXT NOT NULL CHECK(CAST(principal AS NUMERIC)>0),
  allocation_rate TEXT NOT NULL CHECK(CAST(allocation_rate AS NUMERIC)>=0 AND CAST(allocation_rate AS NUMERIC)<=1),
  configured_by_user_id BLOB NOT NULL CHECK(typeof(configured_by_user_id)='blob' AND length(configured_by_user_id)=16),
  configured_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_ci_repayment_policy_no_update
BEFORE UPDATE ON ci_repayment_policies BEGIN
  SELECT RAISE(ABORT, 'CI repayment policy is immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_ci_repayment_policy_no_delete
BEFORE DELETE ON ci_repayment_policies BEGIN
  SELECT RAISE(ABORT, 'CI repayment policy is immutable');
END;
