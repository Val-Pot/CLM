-- CLM migration 0002: agreement foundation
-- SQLite. Apply after 0001_bootstrap.sql.
-- This migration adds the agreement/version/terms/rules foundation only.
-- Contribution registration and acceptance are intentionally deferred to 0003.

PRAGMA foreign_keys = ON;

CREATE TABLE agreement (
  agreement_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(project_id),
  agreement_type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft',
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  created_by_user_id TEXT NOT NULL REFERENCES app_user(user_id)
);

CREATE INDEX ix_agreement_project
  ON agreement(project_id);

CREATE TABLE agreement_party (
  agreement_party_id TEXT PRIMARY KEY,
  agreement_id TEXT NOT NULL REFERENCES agreement(agreement_id),
  project_participant_id TEXT NOT NULL REFERENCES project_participant(project_participant_id),
  party_role TEXT NOT NULL,
  UNIQUE(agreement_id, project_participant_id, party_role)
);

-- Agreement parties must be participants in the same project as the agreement.
CREATE TRIGGER trg_agreement_party_same_project_insert
BEFORE INSERT ON agreement_party
FOR EACH ROW
WHEN (
  SELECT a.project_id
  FROM agreement a
  WHERE a.agreement_id = NEW.agreement_id
) <> (
  SELECT pp.project_id
  FROM project_participant pp
  WHERE pp.project_participant_id = NEW.project_participant_id
)
BEGIN
  SELECT RAISE(ABORT, 'agreement party must belong to the agreement project');
END;

CREATE TRIGGER trg_agreement_party_same_project_update
BEFORE UPDATE OF agreement_id, project_participant_id ON agreement_party
FOR EACH ROW
WHEN (
  SELECT a.project_id
  FROM agreement a
  WHERE a.agreement_id = NEW.agreement_id
) <> (
  SELECT pp.project_id
  FROM project_participant pp
  WHERE pp.project_participant_id = NEW.project_participant_id
)
BEGIN
  SELECT RAISE(ABORT, 'agreement party must belong to the agreement project');
END;

CREATE TABLE agreement_version (
  agreement_version_id TEXT PRIMARY KEY,
  agreement_id TEXT NOT NULL REFERENCES agreement(agreement_id),
  version_no INTEGER NOT NULL CHECK (version_no > 0),
  status TEXT NOT NULL,
  valid_from TEXT NOT NULL,
  valid_to TEXT,
  raw_agreed_text TEXT NOT NULL,
  parameterized_agreed_text TEXT NOT NULL,
  raw_text_hash TEXT,
  parameterized_text_hash TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  created_by_user_id TEXT NOT NULL REFERENCES app_user(user_id),
  change_reason TEXT,
  UNIQUE(agreement_id, version_no),
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

CREATE INDEX ix_agreement_version_period
  ON agreement_version(agreement_id, valid_from, valid_to);

CREATE TABLE agreement_term (
  agreement_term_id TEXT PRIMARY KEY,
  agreement_version_id TEXT NOT NULL REFERENCES agreement_version(agreement_version_id),
  term_type TEXT NOT NULL,
  value TEXT,
  unit TEXT,
  parameters TEXT,
  description TEXT
);

CREATE INDEX ix_agreement_term_version
  ON agreement_term(agreement_version_id);

CREATE TABLE contribution_type (
  contribution_type_id TEXT PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  description TEXT,
  status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE agreement_contribution_rule (
  agreement_contribution_rule_id TEXT PRIMARY KEY,
  agreement_version_id TEXT NOT NULL REFERENCES agreement_version(agreement_version_id),
  contribution_type_id TEXT NOT NULL REFERENCES contribution_type(contribution_type_id),
  measurement_required INTEGER NOT NULL DEFAULT 0 CHECK (measurement_required IN (0,1)),
  acceptance_required INTEGER NOT NULL DEFAULT 1 CHECK (acceptance_required IN (0,1)),
  valuation_required INTEGER NOT NULL DEFAULT 0 CHECK (valuation_required IN (0,1)),
  rule_parameters TEXT,
  UNIQUE(agreement_version_id, contribution_type_id)
);

CREATE INDEX ix_agreement_rule_type
  ON agreement_contribution_rule(contribution_type_id);
