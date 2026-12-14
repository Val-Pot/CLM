-- CLM migration 0003: contribution registration, evidence, acceptance and recognition
-- SQLite. Apply after 0001_bootstrap.sql and 0002_agreements.sql.
-- Monetary valuation, measurement methods, work logs and Ledger are deferred.

PRAGMA foreign_keys = ON;

CREATE TABLE contribution_input (
  contribution_input_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(project_id),
  project_participant_id TEXT NOT NULL REFERENCES project_participant(project_participant_id),
  agreement_contribution_rule_id TEXT NOT NULL REFERENCES agreement_contribution_rule(agreement_contribution_rule_id),
  contribution_type_id TEXT NOT NULL REFERENCES contribution_type(contribution_type_id),
  input_kind TEXT NOT NULL,
  description TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  submitted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  submitted_by_user_id TEXT NOT NULL REFERENCES app_user(user_id),
  status TEXT NOT NULL DEFAULT 'submitted'
);

CREATE INDEX ix_contribution_input_project
  ON contribution_input(project_id, occurred_at);
CREATE INDEX ix_contribution_input_participant
  ON contribution_input(project_participant_id, status);

-- Enforce that participant, rule and contribution type all belong to the stated project/rule.
CREATE TRIGGER trg_contribution_input_consistency_insert
BEFORE INSERT ON contribution_input
FOR EACH ROW
WHEN
  (SELECT project_id FROM project_participant
   WHERE project_participant_id = NEW.project_participant_id) <> NEW.project_id
  OR
  (SELECT av.agreement_id
   FROM agreement_contribution_rule r
   JOIN agreement_version v ON v.agreement_version_id = r.agreement_version_id
   JOIN agreement av ON av.agreement_id = v.agreement_id
   WHERE r.agreement_contribution_rule_id = NEW.agreement_contribution_rule_id
  ) IS NULL
  OR
  (SELECT av.project_id
   FROM agreement_contribution_rule r
   JOIN agreement_version v ON v.agreement_version_id = r.agreement_version_id
   JOIN agreement av ON av.agreement_id = v.agreement_id
   WHERE r.agreement_contribution_rule_id = NEW.agreement_contribution_rule_id
  ) <> NEW.project_id
  OR
  (SELECT contribution_type_id FROM agreement_contribution_rule
   WHERE agreement_contribution_rule_id = NEW.agreement_contribution_rule_id
  ) <> NEW.contribution_type_id
BEGIN
  SELECT RAISE(ABORT, 'contribution input project, participant, rule or type mismatch');
END;

CREATE TRIGGER trg_contribution_input_consistency_update
BEFORE UPDATE OF project_id, project_participant_id, agreement_contribution_rule_id, contribution_type_id
ON contribution_input
FOR EACH ROW
WHEN
  (SELECT project_id FROM project_participant
   WHERE project_participant_id = NEW.project_participant_id) <> NEW.project_id
  OR
  (SELECT av.project_id
   FROM agreement_contribution_rule r
   JOIN agreement_version v ON v.agreement_version_id = r.agreement_version_id
   JOIN agreement av ON av.agreement_id = v.agreement_id
   WHERE r.agreement_contribution_rule_id = NEW.agreement_contribution_rule_id
  ) <> NEW.project_id
  OR
  (SELECT contribution_type_id FROM agreement_contribution_rule
   WHERE agreement_contribution_rule_id = NEW.agreement_contribution_rule_id
  ) <> NEW.contribution_type_id
BEGIN
  SELECT RAISE(ABORT, 'contribution input project, participant, rule or type mismatch');
END;

CREATE TABLE contribution_input_value (
  contribution_input_value_id TEXT PRIMARY KEY,
  contribution_input_id TEXT NOT NULL REFERENCES contribution_input(contribution_input_id),
  value TEXT NOT NULL,
  unit TEXT NOT NULL,
  value_role TEXT NOT NULL,
  currency_code TEXT
);

CREATE INDEX ix_contribution_input_value_input
  ON contribution_input_value(contribution_input_id);

CREATE TABLE evidence (
  evidence_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(project_id),
  owner_user_id TEXT NOT NULL REFERENCES app_user(user_id),
  evidence_type TEXT NOT NULL,
  uri TEXT NOT NULL,
  description TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  checksum TEXT
);

CREATE INDEX ix_evidence_project
  ON evidence(project_id);

CREATE TABLE contribution_input_evidence (
  contribution_input_evidence_id TEXT PRIMARY KEY,
  contribution_input_id TEXT NOT NULL REFERENCES contribution_input(contribution_input_id),
  evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
  relation_description TEXT,
  UNIQUE(contribution_input_id, evidence_id)
);

CREATE TRIGGER trg_contribution_input_evidence_same_project_insert
BEFORE INSERT ON contribution_input_evidence
FOR EACH ROW
WHEN
  (SELECT project_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
  <>
  (SELECT project_id FROM evidence WHERE evidence_id = NEW.evidence_id)
BEGIN
  SELECT RAISE(ABORT, 'evidence and contribution input must belong to the same project');
END;

CREATE TABLE acceptance (
  acceptance_id TEXT PRIMARY KEY,
  contribution_input_id TEXT NOT NULL REFERENCES contribution_input(contribution_input_id),
  decision TEXT NOT NULL,
  decided_by_participant_id TEXT NOT NULL REFERENCES project_participant(project_participant_id),
  decided_by_user_id TEXT NOT NULL REFERENCES app_user(user_id),
  decided_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  comment TEXT,
  supersedes_acceptance_id TEXT REFERENCES acceptance(acceptance_id)
);

CREATE INDEX ix_acceptance_input
  ON acceptance(contribution_input_id, decided_at);

-- Acceptance must be made by a participant in the same project, never by the contributor.
CREATE TRIGGER trg_acceptance_valid_actor_insert
BEFORE INSERT ON acceptance
FOR EACH ROW
WHEN
  (SELECT project_id FROM project_participant
   WHERE project_participant_id = NEW.decided_by_participant_id)
  <>
  (SELECT project_id FROM contribution_input
   WHERE contribution_input_id = NEW.contribution_input_id)
  OR
  (SELECT user_id FROM project_participant
   WHERE project_participant_id = NEW.decided_by_participant_id)
  <>
  NEW.decided_by_user_id
  OR
  NEW.decided_by_participant_id =
  (SELECT project_participant_id FROM contribution_input
   WHERE contribution_input_id = NEW.contribution_input_id)
BEGIN
  SELECT RAISE(ABORT, 'acceptance actor must be another participant in the same project');
END;

CREATE TABLE contribution (
  contribution_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(project_id),
  project_participant_id TEXT NOT NULL REFERENCES project_participant(project_participant_id),
  contribution_type_id TEXT NOT NULL REFERENCES contribution_type(contribution_type_id),
  recognized_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'recognized',
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE INDEX ix_contribution_participant
  ON contribution(project_id, project_participant_id, recognized_at);

CREATE TABLE contribution_source (
  contribution_source_id TEXT PRIMARY KEY,
  contribution_id TEXT NOT NULL REFERENCES contribution(contribution_id),
  contribution_input_id TEXT NOT NULL REFERENCES contribution_input(contribution_input_id),
  allocated_value TEXT,
  unit TEXT,
  source_role TEXT NOT NULL,
  UNIQUE(contribution_id, contribution_input_id, source_role)
);

CREATE INDEX ix_contribution_source_input
  ON contribution_source(contribution_input_id);

-- A recognized contribution and its source must have the same project, participant and type.
CREATE TRIGGER trg_contribution_source_consistency_insert
BEFORE INSERT ON contribution_source
FOR EACH ROW
WHEN
  (SELECT project_id FROM contribution WHERE contribution_id = NEW.contribution_id)
  <>
  (SELECT project_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
  OR
  (SELECT project_participant_id FROM contribution WHERE contribution_id = NEW.contribution_id)
  <>
  (SELECT project_participant_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
  OR
  (SELECT contribution_type_id FROM contribution WHERE contribution_id = NEW.contribution_id)
  <>
  (SELECT contribution_type_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
BEGIN
  SELECT RAISE(ABORT, 'contribution and source must have the same project, participant and type');
END;


-- Mirror cross-project checks on UPDATE so existing rows cannot be moved across projects.
CREATE TRIGGER trg_contribution_input_evidence_same_project_update
BEFORE UPDATE OF contribution_input_id, evidence_id ON contribution_input_evidence
FOR EACH ROW
WHEN
  (SELECT project_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
  <>
  (SELECT project_id FROM evidence WHERE evidence_id = NEW.evidence_id)
BEGIN
  SELECT RAISE(ABORT, 'evidence and contribution input must belong to the same project');
END;

-- Contribution itself must identify a participant in the stated project.
CREATE TRIGGER trg_contribution_consistency_insert
BEFORE INSERT ON contribution
FOR EACH ROW
WHEN
  (SELECT project_id FROM project_participant
   WHERE project_participant_id = NEW.project_participant_id) <> NEW.project_id
BEGIN
  SELECT RAISE(ABORT, 'contribution participant must belong to the contribution project');
END;

CREATE TRIGGER trg_contribution_consistency_update
BEFORE UPDATE OF project_id, project_participant_id ON contribution
FOR EACH ROW
WHEN
  (SELECT project_id FROM project_participant
   WHERE project_participant_id = NEW.project_participant_id) <> NEW.project_id
BEGIN
  SELECT RAISE(ABORT, 'contribution participant must belong to the contribution project');
END;

CREATE TRIGGER trg_contribution_source_consistency_update
BEFORE UPDATE OF contribution_id, contribution_input_id ON contribution_source
FOR EACH ROW
WHEN
  (SELECT project_id FROM contribution WHERE contribution_id = NEW.contribution_id)
  <>
  (SELECT project_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
  OR
  (SELECT project_participant_id FROM contribution WHERE contribution_id = NEW.contribution_id)
  <>
  (SELECT project_participant_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
  OR
  (SELECT contribution_type_id FROM contribution WHERE contribution_id = NEW.contribution_id)
  <>
  (SELECT contribution_type_id FROM contribution_input WHERE contribution_input_id = NEW.contribution_input_id)
BEGIN
  SELECT RAISE(ABORT, 'contribution and source must have the same project, participant and type');
END;

CREATE TRIGGER trg_acceptance_valid_actor_update
BEFORE UPDATE OF contribution_input_id, decided_by_participant_id, decided_by_user_id ON acceptance
FOR EACH ROW
WHEN
  (SELECT project_id FROM project_participant
   WHERE project_participant_id = NEW.decided_by_participant_id)
  <>
  (SELECT project_id FROM contribution_input
   WHERE contribution_input_id = NEW.contribution_input_id)
  OR
  (SELECT user_id FROM project_participant
   WHERE project_participant_id = NEW.decided_by_participant_id)
  <>
  NEW.decided_by_user_id
  OR
  NEW.decided_by_participant_id =
  (SELECT project_participant_id FROM contribution_input
   WHERE contribution_input_id = NEW.contribution_input_id)
BEGIN
  SELECT RAISE(ABORT, 'acceptance actor must be another participant in the same project');
END;
