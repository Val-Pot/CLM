-- CLM SQLite schema derived from current MySQL Physical Model specifications.
-- DRAFT / MODEL_DERIVED. SQLite is a test copy, not a MySQL compatibility proof.
-- UUID BINARY(16) -> 16-byte BLOB; DATETIME(6)/DATE -> canonical TEXT.
-- DECIMAL -> canonical decimal TEXT to avoid IEEE-754 loss; no arithmetic via SQLite REAL.
-- JSON -> TEXT with JSON1 checks; SQLite JSON1 must be available.
-- Candidate-key parity: scoped association keys and WorkLog→ContributionInput same-participant FK.
-- All declared FK targets are PK/UNIQUE tuples; FK actions intentionally remain NO ACTION.
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;

CREATE TABLE IF NOT EXISTS users (
  user_id BLOB NOT NULL CHECK (user_id IS NULL OR (typeof(user_id)='blob' AND length(user_id)=16)),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  PRIMARY KEY (user_id)
);

CREATE TABLE IF NOT EXISTS external_identity_mappings (
  identity_mapping_id BLOB NOT NULL CHECK (typeof(identity_mapping_id)='blob' AND length(identity_mapping_id)=16),
  issuer TEXT COLLATE BINARY NOT NULL CHECK (length(issuer) BETWEEN 1 AND 2048),
  subject TEXT COLLATE BINARY NOT NULL CHECK (length(subject) BETWEEN 1 AND 2048),
  user_id BLOB NOT NULL CHECK (typeof(user_id)='blob' AND length(user_id)=16),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IN ('ACTIVE','DISABLED')),
  created_at TEXT NOT NULL CHECK (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  created_by_user_id BLOB CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  disabled_at TEXT CHECK (disabled_at IS NULL OR (length(disabled_at)=27 AND disabled_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  disabled_by_user_id BLOB CHECK (disabled_by_user_id IS NULL OR (typeof(disabled_by_user_id)='blob' AND length(disabled_by_user_id)=16)),
  PRIMARY KEY (identity_mapping_id),
  UNIQUE (issuer, subject),
  FOREIGN KEY (user_id) REFERENCES users(user_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY (disabled_by_user_id) REFERENCES users(user_id),
  CHECK (
    (status='ACTIVE' AND disabled_at IS NULL AND disabled_by_user_id IS NULL)
    OR
    (status='DISABLED' AND disabled_at IS NOT NULL AND disabled_by_user_id IS NOT NULL)
  )
);
CREATE INDEX IF NOT EXISTS ix_external_identity_mappings_user
  ON external_identity_mappings(user_id);

-- Idempotency and durable result for verified self-service Project bootstrap.
-- This is part of the SQLite reference schema only; no MySQL DDL is implied.
CREATE TABLE IF NOT EXISTS self_service_project_registrations (
  registration_id BLOB NOT NULL CHECK(typeof(registration_id)='blob' AND length(registration_id)=16),
  issuer TEXT COLLATE BINARY NOT NULL CHECK(length(issuer) BETWEEN 1 AND 2048),
  subject TEXT COLLATE BINARY NOT NULL CHECK(length(subject) BETWEEN 1 AND 2048),
  idempotency_key TEXT COLLATE BINARY NOT NULL CHECK(length(idempotency_key)=36),
  request_hash BLOB NOT NULL CHECK(typeof(request_hash)='blob' AND length(request_hash)=32),
  user_id BLOB NOT NULL CHECK(typeof(user_id)='blob' AND length(user_id)=16),
  workspace_id BLOB NOT NULL CHECK(typeof(workspace_id)='blob' AND length(workspace_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  created_user INTEGER NOT NULL CHECK(created_user IN (0,1)),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  PRIMARY KEY(registration_id),
  UNIQUE(issuer,subject,idempotency_key),
  FOREIGN KEY(user_id) REFERENCES users(user_id),
  FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(project_participant_id) REFERENCES project_participants(project_participant_id)
);
CREATE INDEX IF NOT EXISTS ix_self_service_registration_user
  ON self_service_project_registrations(user_id,created_at);

CREATE TABLE IF NOT EXISTS workspaces (
  workspace_id BLOB NOT NULL CHECK (workspace_id IS NULL OR (typeof(workspace_id)='blob' AND length(workspace_id)=16)),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  PRIMARY KEY (workspace_id)
);

CREATE TABLE IF NOT EXISTS workspace_members (
  workspace_member_id BLOB NOT NULL CHECK (workspace_member_id IS NULL OR (typeof(workspace_member_id)='blob' AND length(workspace_member_id)=16)),
  workspace_id BLOB NOT NULL CHECK (workspace_id IS NULL OR (typeof(workspace_id)='blob' AND length(workspace_id)=16)),
  user_id BLOB NOT NULL CHECK (user_id IS NULL OR (typeof(user_id)='blob' AND length(user_id)=16)),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  joined_at TEXT NOT NULL CHECK (joined_at IS NULL OR (length(joined_at)=27 AND joined_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(joined_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(joined_at,1,19))=substr(joined_at,1,19))),
  left_at TEXT CHECK (left_at IS NULL OR (length(left_at)=27 AND left_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(left_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(left_at,1,19))=substr(left_at,1,19))),
  PRIMARY KEY (workspace_member_id),
  FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS workspace_roles (
  workspace_role_id BLOB NOT NULL CHECK (workspace_role_id IS NULL OR (typeof(workspace_role_id)='blob' AND length(workspace_role_id)=16)),
  code TEXT COLLATE BINARY NOT NULL CHECK (code IS NULL OR length(code)<=64) CHECK (code IS NULL OR code NOT GLOB '*[^ -~]*'),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  description TEXT,
  PRIMARY KEY (workspace_role_id),
  UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS workspace_role_assignments (
  workspace_role_assignment_id BLOB NOT NULL CHECK (workspace_role_assignment_id IS NULL OR (typeof(workspace_role_assignment_id)='blob' AND length(workspace_role_assignment_id)=16)),
  workspace_member_id BLOB NOT NULL CHECK (workspace_member_id IS NULL OR (typeof(workspace_member_id)='blob' AND length(workspace_member_id)=16)),
  workspace_role_id BLOB NOT NULL CHECK (workspace_role_id IS NULL OR (typeof(workspace_role_id)='blob' AND length(workspace_role_id)=16)),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  assigned_by_user_id BLOB NOT NULL CHECK (assigned_by_user_id IS NULL OR (typeof(assigned_by_user_id)='blob' AND length(assigned_by_user_id)=16)),
  PRIMARY KEY (workspace_role_assignment_id),
  FOREIGN KEY (workspace_member_id) REFERENCES workspace_members (workspace_member_id),
  FOREIGN KEY (workspace_role_id) REFERENCES workspace_roles (workspace_role_id),
  FOREIGN KEY (assigned_by_user_id) REFERENCES users (user_id),
  CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE IF NOT EXISTS projects (
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  workspace_id BLOB NOT NULL CHECK (workspace_id IS NULL OR (typeof(workspace_id)='blob' AND length(workspace_id)=16)),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  description TEXT,
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  PRIMARY KEY (project_id),
  UNIQUE (workspace_id, project_id),
  FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id)
);

CREATE TABLE IF NOT EXISTS project_status_transitions (
 project_status_transition_id BLOB NOT NULL CHECK(typeof(project_status_transition_id)='blob' AND length(project_status_transition_id)=16),
 project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
 from_status TEXT COLLATE BINARY CHECK(from_status IS NULL OR from_status IN ('DRAFT','FORMING','ACTIVE','PAUSED','COMPLETED','CANCELLED','ARCHIVED')),
 to_status TEXT COLLATE BINARY NOT NULL CHECK(to_status IN ('DRAFT','FORMING','ACTIVE','PAUSED','COMPLETED','CANCELLED','ARCHIVED')),
 changed_by_user_id BLOB NOT NULL CHECK(typeof(changed_by_user_id)='blob' AND length(changed_by_user_id)=16),
 changed_at TEXT NOT NULL CHECK(length(changed_at)=27 AND changed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
 reason TEXT NOT NULL CHECK(length(trim(reason))>0),
 project_decision_id BLOB CHECK(project_decision_id IS NULL OR (typeof(project_decision_id)='blob' AND length(project_decision_id)=16)),
 governance_decision_id BLOB CHECK(governance_decision_id IS NULL OR (typeof(governance_decision_id)='blob' AND length(governance_decision_id)=16)),
 transition_request_id TEXT COLLATE BINARY,
 PRIMARY KEY(project_status_transition_id),
 FOREIGN KEY(project_id) REFERENCES projects(project_id),
 FOREIGN KEY(changed_by_user_id) REFERENCES users(user_id),
 UNIQUE(project_id,project_status_transition_id),
 FOREIGN KEY(project_id,project_decision_id) REFERENCES project_decisions(project_id,project_decision_id),
 FOREIGN KEY(project_id,governance_decision_id) REFERENCES governance_decisions(project_id,governance_decision_id),
 CHECK(from_status IS NULL OR from_status<>to_status),
 CHECK(NOT(project_decision_id IS NOT NULL AND governance_decision_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_status_transition_request ON project_status_transitions(project_id,transition_request_id) WHERE transition_request_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_project_status_transition_history ON project_status_transitions(project_id,changed_at,project_status_transition_id);
CREATE TRIGGER IF NOT EXISTS trg_project_status_transitions_no_update BEFORE UPDATE ON project_status_transitions BEGIN SELECT RAISE(ABORT,'project status transition history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_status_transitions_no_delete BEFORE DELETE ON project_status_transitions BEGIN SELECT RAISE(ABORT,'project status transition history is immutable'); END;

CREATE TABLE IF NOT EXISTS project_participants (
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  user_id BLOB NOT NULL CHECK (user_id IS NULL OR (typeof(user_id)='blob' AND length(user_id)=16)),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  joined_at TEXT NOT NULL CHECK (joined_at IS NULL OR (length(joined_at)=27 AND joined_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(joined_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(joined_at,1,19))=substr(joined_at,1,19))),
  left_at TEXT CHECK (left_at IS NULL OR (length(left_at)=27 AND left_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(left_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(left_at,1,19))=substr(left_at,1,19))),
  PRIMARY KEY (project_participant_id),
  UNIQUE (project_id, project_participant_id),
  UNIQUE (project_id, project_participant_id, user_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
);
-- Recreate the composite parent key for databases created before user-scoped participant identity.
-- CREATE TABLE IF NOT EXISTS does not retrofit table-level UNIQUE constraints on existing SQLite files.
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_participants_project_participant_user
  ON project_participants(project_id, project_participant_id, user_id);

CREATE TABLE IF NOT EXISTS project_roles (
  project_role_id BLOB NOT NULL CHECK (project_role_id IS NULL OR (typeof(project_role_id)='blob' AND length(project_role_id)=16)),
  code TEXT COLLATE BINARY NOT NULL CHECK (code IS NULL OR length(code)<=64) CHECK (code IS NULL OR code NOT GLOB '*[^ -~]*'),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  description TEXT,
  PRIMARY KEY (project_role_id),
  UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS project_role_assignments (
  role_assignment_id BLOB NOT NULL CHECK (role_assignment_id IS NULL OR (typeof(role_assignment_id)='blob' AND length(role_assignment_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  project_role_id BLOB NOT NULL CHECK (project_role_id IS NULL OR (typeof(project_role_id)='blob' AND length(project_role_id)=16)),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  assigned_by_user_id BLOB CHECK (assigned_by_user_id IS NULL OR (typeof(assigned_by_user_id)='blob' AND length(assigned_by_user_id)=16)),
  PRIMARY KEY (role_assignment_id),
  FOREIGN KEY (project_participant_id) REFERENCES project_participants (project_participant_id),
  FOREIGN KEY (project_role_id) REFERENCES project_roles (project_role_id),
  FOREIGN KEY (assigned_by_user_id) REFERENCES users (user_id),
  CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE IF NOT EXISTS project_invitations (
  invitation_id BLOB NOT NULL CHECK(typeof(invitation_id)='blob' AND length(invitation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  token_hash BLOB NOT NULL CHECK(typeof(token_hash)='blob' AND length(token_hash)=32),
  target_role_code TEXT COLLATE BINARY NOT NULL CHECK(length(target_role_code) BETWEEN 1 AND 64),
  invitation_type TEXT COLLATE BINARY NOT NULL DEFAULT 'PUBLIC' CHECK(invitation_type IN ('PUBLIC','PERSONAL')),
  target_email_salt BLOB CHECK(target_email_salt IS NULL OR (typeof(target_email_salt)='blob' AND length(target_email_salt)=16)),
  target_email_hash BLOB CHECK(target_email_hash IS NULL OR (typeof(target_email_hash)='blob' AND length(target_email_hash)=32)),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('PENDING','CLAIMED','REVOKED')),
  expires_at TEXT NOT NULL CHECK(length(expires_at)=27 AND expires_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  claimed_at TEXT CHECK(claimed_at IS NULL OR (length(claimed_at)=27 AND claimed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  claimed_by_user_id BLOB CHECK(claimed_by_user_id IS NULL OR (typeof(claimed_by_user_id)='blob' AND length(claimed_by_user_id)=16)),
  revoked_at TEXT CHECK(revoked_at IS NULL OR (length(revoked_at)=27 AND revoked_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  revoked_by_user_id BLOB CHECK(revoked_by_user_id IS NULL OR (typeof(revoked_by_user_id)='blob' AND length(revoked_by_user_id)=16)),
  PRIMARY KEY(invitation_id),
  UNIQUE(project_id,invitation_id),
  UNIQUE(token_hash),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(target_role_code) REFERENCES project_roles(code),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(claimed_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(revoked_by_user_id) REFERENCES users(user_id),
  CHECK((invitation_type='PUBLIC' AND target_email_salt IS NULL AND target_email_hash IS NULL) OR (invitation_type='PERSONAL' AND target_email_salt IS NOT NULL AND target_email_hash IS NOT NULL)),
  CHECK(expires_at>created_at),
  CHECK(claimed_at IS NULL OR claimed_at>=created_at),
  CHECK(revoked_at IS NULL OR revoked_at>=created_at),
  CHECK(
    (status='PENDING' AND claimed_at IS NULL AND claimed_by_user_id IS NULL AND revoked_at IS NULL AND revoked_by_user_id IS NULL)
    OR
    (status='CLAIMED' AND claimed_at IS NOT NULL AND claimed_by_user_id IS NOT NULL AND revoked_at IS NULL AND revoked_by_user_id IS NULL)
    OR
    (status='REVOKED' AND claimed_at IS NULL AND claimed_by_user_id IS NULL AND revoked_at IS NOT NULL AND revoked_by_user_id IS NOT NULL)
  )
);
CREATE INDEX IF NOT EXISTS ix_project_invitations_project_status
  ON project_invitations(project_id,status,expires_at);
CREATE TRIGGER IF NOT EXISTS trg_project_invitations_no_delete
BEFORE DELETE ON project_invitations
BEGIN SELECT RAISE(ABORT,'project invitation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_invitations_immutable_fields
BEFORE UPDATE OF invitation_id,project_id,token_hash,target_role_code,invitation_type,target_email_salt,target_email_hash,expires_at,created_at,created_by_user_id
ON project_invitations
BEGIN SELECT RAISE(ABORT,'project invitation identity is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_invitations_one_way_lifecycle
BEFORE UPDATE ON project_invitations
WHEN NOT (OLD.status='PENDING' AND NEW.status IN ('CLAIMED','REVOKED'))
BEGIN SELECT RAISE(ABORT,'project invitation lifecycle transition is invalid'); END;

CREATE TABLE IF NOT EXISTS project_join_requests (
  join_request_id BLOB NOT NULL CHECK(typeof(join_request_id)='blob' AND length(join_request_id)=16),
  invitation_id BLOB NOT NULL CHECK(typeof(invitation_id)='blob' AND length(invitation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  user_id BLOB NOT NULL CHECK(typeof(user_id)='blob' AND length(user_id)=16),
  target_role_code TEXT COLLATE BINARY NOT NULL CHECK(length(target_role_code) BETWEEN 1 AND 64),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('PENDING','APPROVED','REJECTED')),
  requested_at TEXT NOT NULL CHECK(length(requested_at)=27 AND requested_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  reviewed_at TEXT CHECK(reviewed_at IS NULL OR (length(reviewed_at)=27 AND reviewed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  reviewed_by_user_id BLOB CHECK(reviewed_by_user_id IS NULL OR (typeof(reviewed_by_user_id)='blob' AND length(reviewed_by_user_id)=16)),
  decision_reason TEXT,
  PRIMARY KEY(join_request_id),
  UNIQUE(invitation_id,user_id),
  FOREIGN KEY(project_id,invitation_id) REFERENCES project_invitations(project_id,invitation_id),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(user_id) REFERENCES users(user_id),
  FOREIGN KEY(target_role_code) REFERENCES project_roles(code),
  FOREIGN KEY(reviewed_by_user_id) REFERENCES users(user_id),
  CHECK((status='PENDING' AND reviewed_at IS NULL AND reviewed_by_user_id IS NULL AND decision_reason IS NULL)
     OR (status IN ('APPROVED','REJECTED') AND reviewed_at IS NOT NULL AND reviewed_by_user_id IS NOT NULL AND length(trim(decision_reason))>0))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_join_request_pending_user
  ON project_join_requests(project_id,user_id) WHERE status='PENDING';
CREATE INDEX IF NOT EXISTS ix_project_join_requests_project_status
  ON project_join_requests(project_id,status,requested_at);
CREATE TRIGGER IF NOT EXISTS trg_project_join_requests_no_delete
BEFORE DELETE ON project_join_requests
BEGIN SELECT RAISE(ABORT,'project join request history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_join_requests_immutable_fields
BEFORE UPDATE OF join_request_id,invitation_id,project_id,user_id,target_role_code,requested_at
ON project_join_requests
BEGIN SELECT RAISE(ABORT,'project join request identity is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_join_requests_one_way_lifecycle
BEFORE UPDATE ON project_join_requests
WHEN NOT (OLD.status='PENDING' AND NEW.status IN ('APPROVED','REJECTED'))
BEGIN SELECT RAISE(ABORT,'project join request lifecycle transition is invalid'); END;

CREATE TABLE IF NOT EXISTS permissions (
  permission_id BLOB NOT NULL CHECK (permission_id IS NULL OR (typeof(permission_id)='blob' AND length(permission_id)=16)),
  code TEXT COLLATE BINARY NOT NULL CHECK (code IS NULL OR length(code)<=96) CHECK (code IS NULL OR code NOT GLOB '*[^ -~]*'),
  description TEXT,
  scope_type TEXT COLLATE BINARY NOT NULL CHECK (scope_type IN ('WORKSPACE','PROJECT','BOTH')) CHECK (scope_type IS NULL OR scope_type NOT GLOB '*[^ -~]*') CHECK (scope_type IS NULL OR length(scope_type)<=16),
  PRIMARY KEY (permission_id),
  UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS project_role_permissions (
  project_role_id BLOB NOT NULL CHECK (project_role_id IS NULL OR (typeof(project_role_id)='blob' AND length(project_role_id)=16)),
  permission_id BLOB NOT NULL CHECK (permission_id IS NULL OR (typeof(permission_id)='blob' AND length(permission_id)=16)),
  PRIMARY KEY (project_role_id, permission_id),
  FOREIGN KEY (project_role_id) REFERENCES project_roles (project_role_id),
  FOREIGN KEY (permission_id) REFERENCES permissions (permission_id)
);

CREATE TABLE IF NOT EXISTS workspace_role_permissions (
  workspace_role_id BLOB NOT NULL CHECK (workspace_role_id IS NULL OR (typeof(workspace_role_id)='blob' AND length(workspace_role_id)=16)),
  permission_id BLOB NOT NULL CHECK (permission_id IS NULL OR (typeof(permission_id)='blob' AND length(permission_id)=16)),
  PRIMARY KEY (workspace_role_id, permission_id),
  FOREIGN KEY (workspace_role_id) REFERENCES workspace_roles (workspace_role_id),
  FOREIGN KEY (permission_id) REFERENCES permissions (permission_id)
);

CREATE TABLE IF NOT EXISTS delegations (
  delegation_id BLOB NOT NULL CHECK (delegation_id IS NULL OR (typeof(delegation_id)='blob' AND length(delegation_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  delegator_participant_id BLOB NOT NULL CHECK (delegator_participant_id IS NULL OR (typeof(delegator_participant_id)='blob' AND length(delegator_participant_id)=16)),
  delegate_user_id BLOB NOT NULL CHECK (delegate_user_id IS NULL OR (typeof(delegate_user_id)='blob' AND length(delegate_user_id)=16)),
  permission_code TEXT COLLATE BINARY NOT NULL CHECK (permission_code IS NULL OR length(permission_code)<=96) CHECK (permission_code IS NULL OR permission_code NOT GLOB '*[^ -~]*'),
  object_type TEXT COLLATE BINARY CHECK (object_type IS NULL OR length(object_type)<=64) CHECK (object_type IS NULL OR object_type NOT GLOB '*[^ -~]*'),
  object_id BLOB CHECK (object_id IS NULL OR (typeof(object_id)='blob' AND length(object_id)=16)),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  revoked_at TEXT CHECK (revoked_at IS NULL OR (length(revoked_at)=27 AND revoked_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(revoked_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(revoked_at,1,19))=substr(revoked_at,1,19))),
  reason TEXT NOT NULL,
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  PRIMARY KEY (delegation_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, delegator_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (delegate_user_id) REFERENCES users (user_id),
  FOREIGN KEY (permission_code) REFERENCES permissions (code),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  CHECK ((object_type IS NULL AND object_id IS NULL) OR (object_type IS NOT NULL AND object_id IS NOT NULL)),
  CHECK (valid_to IS NULL OR valid_to > valid_from),
  CHECK (revoked_at IS NULL OR revoked_at >= created_at)
);

CREATE TABLE IF NOT EXISTS audit_events (
  audit_event_id BLOB NOT NULL CHECK (audit_event_id IS NULL OR (typeof(audit_event_id)='blob' AND length(audit_event_id)=16)),
  workspace_id BLOB CHECK (workspace_id IS NULL OR (typeof(workspace_id)='blob' AND length(workspace_id)=16)),
  project_id BLOB CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  actor_user_id BLOB NOT NULL CHECK (actor_user_id IS NULL OR (typeof(actor_user_id)='blob' AND length(actor_user_id)=16)),
  action_code TEXT COLLATE BINARY NOT NULL CHECK (action_code IS NULL OR length(action_code)<=96) CHECK (action_code IS NULL OR action_code NOT GLOB '*[^ -~]*'),
  object_type TEXT COLLATE BINARY NOT NULL CHECK (object_type IS NULL OR length(object_type)<=64) CHECK (object_type IS NULL OR object_type NOT GLOB '*[^ -~]*'),
  object_id BLOB NOT NULL CHECK (object_id IS NULL OR (typeof(object_id)='blob' AND length(object_id)=16)),
  occurred_at TEXT NOT NULL CHECK (occurred_at IS NULL OR (length(occurred_at)=27 AND occurred_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(occurred_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(occurred_at,1,19))=substr(occurred_at,1,19))),
  result TEXT COLLATE BINARY NOT NULL CHECK (result IS NULL OR length(result)<=24) CHECK (result IS NULL OR result NOT GLOB '*[^ -~]*'),
  denial_reason TEXT,
  delegation_id BLOB CHECK (delegation_id IS NULL OR (typeof(delegation_id)='blob' AND length(delegation_id)=16)),
  context_reference TEXT CHECK (context_reference IS NULL OR length(context_reference)<=255),
  PRIMARY KEY (audit_event_id),
  FOREIGN KEY (workspace_id) REFERENCES workspaces (workspace_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (workspace_id, project_id) REFERENCES projects (workspace_id, project_id),
  FOREIGN KEY (actor_user_id) REFERENCES users (user_id),
  FOREIGN KEY (delegation_id) REFERENCES delegations (delegation_id),
  CHECK (delegation_id IS NULL OR project_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS agreements (
  agreement_id BLOB NOT NULL CHECK (agreement_id IS NULL OR (typeof(agreement_id)='blob' AND length(agreement_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  agreement_type TEXT COLLATE BINARY NOT NULL CHECK (agreement_type IS NULL OR length(agreement_type)<=64) CHECK (agreement_type IS NULL OR agreement_type NOT GLOB '*[^ -~]*'),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  PRIMARY KEY (agreement_id),
  UNIQUE (project_id, agreement_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS agreement_parties (
  agreement_party_id BLOB NOT NULL CHECK (agreement_party_id IS NULL OR (typeof(agreement_party_id)='blob' AND length(agreement_party_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  agreement_id BLOB NOT NULL CHECK (agreement_id IS NULL OR (typeof(agreement_id)='blob' AND length(agreement_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  party_role TEXT COLLATE BINARY NOT NULL CHECK (party_role IS NULL OR length(party_role)<=64) CHECK (party_role IS NULL OR party_role NOT GLOB '*[^ -~]*'),
  PRIMARY KEY (agreement_party_id),
  FOREIGN KEY (project_id, agreement_id) REFERENCES agreements (project_id, agreement_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  UNIQUE (agreement_id, project_participant_id, party_role)
);

CREATE TABLE IF NOT EXISTS agreement_versions (
  agreement_version_id BLOB NOT NULL CHECK (agreement_version_id IS NULL OR (typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16)),
  agreement_id BLOB NOT NULL CHECK (agreement_id IS NULL OR (typeof(agreement_id)='blob' AND length(agreement_id)=16)),
  version_no INTEGER NOT NULL CHECK (version_no>0 AND version_no<=4294967295),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=10 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND substr(valid_from,1,4)>='1000' AND date(valid_from,'+0 days')=valid_from)),
  valid_to TEXT CHECK (valid_to IS NULL OR valid_to>=valid_from) CHECK (valid_to IS NULL OR (length(valid_to)=10 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND substr(valid_to,1,4)>='1000' AND date(valid_to,'+0 days')=valid_to)),
  raw_agreed_text TEXT NOT NULL,
  parameterized_agreed_text TEXT NOT NULL,
  raw_text_hash BLOB CHECK (raw_text_hash IS NULL OR (typeof(raw_text_hash)='blob' AND length(raw_text_hash)<=64)),
  parameterized_text_hash BLOB CHECK (parameterized_text_hash IS NULL OR (typeof(parameterized_text_hash)='blob' AND length(parameterized_text_hash)<=64)),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  change_reason TEXT,
  PRIMARY KEY (agreement_version_id),
  UNIQUE (agreement_id, version_no),
  UNIQUE (agreement_id, agreement_version_id),
  FOREIGN KEY (agreement_id) REFERENCES agreements (agreement_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS agreement_terms (
  agreement_term_id BLOB NOT NULL CHECK (agreement_term_id IS NULL OR (typeof(agreement_term_id)='blob' AND length(agreement_term_id)=16)),
  agreement_version_id BLOB NOT NULL CHECK (agreement_version_id IS NULL OR (typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16)),
  term_type TEXT COLLATE BINARY NOT NULL CHECK (term_type IS NULL OR length(term_type)<=64) CHECK (term_type IS NULL OR term_type NOT GLOB '*[^ -~]*'),
  rate_amount TEXT,
  currency_code TEXT COLLATE BINARY CHECK (currency_code IS NULL OR (length(currency_code)=3 AND currency_code GLOB '[A-Z][A-Z][A-Z]')) CHECK (currency_code IS NULL OR currency_code NOT GLOB '*[^ -~]*') CHECK (currency_code IS NULL OR length(currency_code)<=3),
  risk_coefficient TEXT,
  unit TEXT COLLATE BINARY CHECK (unit IS NULL OR length(unit)<=64) CHECK (unit IS NULL OR unit NOT GLOB '*[^ -~]*'),
  parameters TEXT CHECK (parameters IS NULL OR (json_valid(parameters) AND json_type(parameters)='object')),
  description TEXT,
  PRIMARY KEY (agreement_term_id),
  FOREIGN KEY (agreement_version_id) REFERENCES agreement_versions (agreement_version_id),
  CHECK ((term_type='HOURLY_RATE' AND rate_amount IS NOT NULL AND currency_code IS NOT NULL AND risk_coefficient IS NULL) OR (term_type='RISK_COEFFICIENT' AND risk_coefficient IS NOT NULL AND rate_amount IS NULL AND currency_code IS NULL))
);

CREATE TABLE IF NOT EXISTS contribution_types (
  contribution_type_id BLOB NOT NULL CHECK (contribution_type_id IS NULL OR (typeof(contribution_type_id)='blob' AND length(contribution_type_id)=16)),
  code TEXT COLLATE BINARY NOT NULL CHECK (code IS NULL OR length(code)<=64) CHECK (code IS NULL OR code NOT GLOB '*[^ -~]*'),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  description TEXT,
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  PRIMARY KEY (contribution_type_id),
  UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS agreement_contribution_rules (
  agreement_contribution_rule_id BLOB NOT NULL CHECK (agreement_contribution_rule_id IS NULL OR (typeof(agreement_contribution_rule_id)='blob' AND length(agreement_contribution_rule_id)=16)),
  agreement_version_id BLOB NOT NULL CHECK (agreement_version_id IS NULL OR (typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16)),
  contribution_type_id BLOB NOT NULL CHECK (contribution_type_id IS NULL OR (typeof(contribution_type_id)='blob' AND length(contribution_type_id)=16)),
  method_version_id BLOB CHECK (method_version_id IS NULL OR (typeof(method_version_id)='blob' AND length(method_version_id)=16)),
  measurement_required INTEGER NOT NULL CHECK (measurement_required IN (0,1)),
  acceptance_required INTEGER NOT NULL CHECK (acceptance_required IN (0,1)),
  valuation_required INTEGER NOT NULL CHECK (valuation_required IN (0,1)),
  shared_result_allocation_required INTEGER NOT NULL DEFAULT 0 CHECK (shared_result_allocation_required IN (0,1)),
  allocation_unit_or_currency TEXT COLLATE BINARY CHECK (allocation_unit_or_currency IS NULL OR (length(allocation_unit_or_currency)<=64 AND allocation_unit_or_currency NOT GLOB '*[^ -~]*')),
  allocation_value_role TEXT COLLATE BINARY CHECK (allocation_value_role IS NULL OR (length(allocation_value_role)<=64 AND allocation_value_role NOT GLOB '*[^ -~]*')),
  full_allocation_required INTEGER NOT NULL DEFAULT 0 CHECK (full_allocation_required IN (0,1)),
  rule_parameters TEXT CHECK (rule_parameters IS NULL OR (json_valid(rule_parameters) AND json_type(rule_parameters)='object')),
  PRIMARY KEY (agreement_contribution_rule_id),
  FOREIGN KEY (agreement_version_id) REFERENCES agreement_versions (agreement_version_id),
  FOREIGN KEY (contribution_type_id) REFERENCES contribution_types (contribution_type_id),
  FOREIGN KEY (method_version_id) REFERENCES method_versions (method_version_id),
  UNIQUE (agreement_version_id, contribution_type_id),
  UNIQUE (agreement_version_id, agreement_contribution_rule_id),
  CHECK (measurement_required=0 OR method_version_id IS NOT NULL),
  CHECK ((shared_result_allocation_required=0 AND allocation_unit_or_currency IS NULL AND allocation_value_role IS NULL AND full_allocation_required=0)
      OR (shared_result_allocation_required=1 AND allocation_unit_or_currency IS NOT NULL AND allocation_value_role IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS contribution_inputs (
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  agreement_contribution_rule_id BLOB CHECK (agreement_contribution_rule_id IS NULL OR (typeof(agreement_contribution_rule_id)='blob' AND length(agreement_contribution_rule_id)=16)),
  contribution_type_id BLOB NOT NULL CHECK (contribution_type_id IS NULL OR (typeof(contribution_type_id)='blob' AND length(contribution_type_id)=16)),
  input_kind TEXT COLLATE BINARY NOT NULL CHECK (input_kind IS NULL OR length(input_kind)<=64) CHECK (input_kind IS NULL OR input_kind NOT GLOB '*[^ -~]*'),
  description TEXT,
  occurred_at TEXT CHECK (occurred_at IS NULL OR (length(occurred_at)=27 AND occurred_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(occurred_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(occurred_at,1,19))=substr(occurred_at,1,19))),
  submitted_at TEXT NOT NULL CHECK (submitted_at IS NULL OR (length(submitted_at)=27 AND submitted_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(submitted_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(submitted_at,1,19))=substr(submitted_at,1,19))),
  submitted_by_user_id BLOB NOT NULL CHECK (submitted_by_user_id IS NULL OR (typeof(submitted_by_user_id)='blob' AND length(submitted_by_user_id)=16)),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  parameters_json TEXT NOT NULL CHECK (parameters_json IS NULL OR (json_valid(parameters_json) AND json_type(parameters_json)='object')),
  PRIMARY KEY (contribution_input_id),
  UNIQUE (project_id, contribution_input_id),
  UNIQUE (project_participant_id, contribution_input_id),
  UNIQUE (project_id, contribution_input_id, project_participant_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (agreement_contribution_rule_id) REFERENCES agreement_contribution_rules (agreement_contribution_rule_id),
  FOREIGN KEY (contribution_type_id) REFERENCES contribution_types (contribution_type_id),
  FOREIGN KEY (submitted_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS value_roles (
  value_role TEXT COLLATE BINARY NOT NULL,
  dimension_kind TEXT COLLATE BINARY NOT NULL CHECK (dimension_kind IN ('TIME','QUANTITY','CURRENCY')),
  description TEXT NOT NULL,
  PRIMARY KEY (value_role)
);

INSERT OR IGNORE INTO value_roles(value_role,dimension_kind,description) VALUES
  ('EFFORT','TIME','Elapsed working time'),
  ('QUANTITY','QUANTITY','Count of output objects or units'),
  ('CONTRACTUAL_VALUE','CURRENCY','Agreed contractual value of a result'),
  ('MONETARY_AMOUNT','CURRENCY','Actual monetary amount, expense or charge');

CREATE TABLE IF NOT EXISTS unit_codes (
  unit_code TEXT COLLATE BINARY NOT NULL,
  dimension_kind TEXT COLLATE BINARY NOT NULL CHECK (dimension_kind IN ('TIME','QUANTITY','CURRENCY')),
  is_currency INTEGER NOT NULL CHECK (is_currency IN (0,1)),
  description TEXT NOT NULL,
  PRIMARY KEY (unit_code),
  CHECK ((dimension_kind='CURRENCY' AND is_currency=1) OR
         (dimension_kind<>'CURRENCY' AND is_currency=0))
);

INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES
  ('MIN','TIME',0,'Minute'),
  ('HOUR','TIME',0,'Hour'),
  ('UNIT','QUANTITY',0,'Counted unit'),
  ('MAD','CURRENCY',1,'Moroccan dirham'),
  ('EUR','CURRENCY',1,'Euro'),
  ('USD','CURRENCY',1,'US dollar'),
  ('RUB','CURRENCY',1,'Russian ruble');

-- SQLite CI/reference append-only binding between an immutable Input and a rule.
CREATE TABLE IF NOT EXISTS contribution_input_rule_assignments (
  contribution_input_rule_assignment_id BLOB NOT NULL CHECK(typeof(contribution_input_rule_assignment_id)='blob' AND length(contribution_input_rule_assignment_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  contribution_input_id BLOB NOT NULL CHECK(typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  agreement_contribution_rule_id BLOB NOT NULL CHECK(typeof(agreement_contribution_rule_id)='blob' AND length(agreement_contribution_rule_id)=16),
  supersedes_assignment_id BLOB CHECK(supersedes_assignment_id IS NULL OR (typeof(supersedes_assignment_id)='blob' AND length(supersedes_assignment_id)=16)),
  assigned_by_user_id BLOB NOT NULL CHECK(typeof(assigned_by_user_id)='blob' AND length(assigned_by_user_id)=16),
  assigned_at TEXT NOT NULL CHECK(length(assigned_at)=27 AND assigned_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  reason TEXT NOT NULL CHECK(length(trim(reason))>0),
  PRIMARY KEY(contribution_input_rule_assignment_id),
  UNIQUE(project_id,contribution_input_id,contribution_input_rule_assignment_id),
  UNIQUE(supersedes_assignment_id),
  FOREIGN KEY(project_id,contribution_input_id) REFERENCES contribution_inputs(project_id,contribution_input_id),
  FOREIGN KEY(agreement_contribution_rule_id) REFERENCES agreement_contribution_rules(agreement_contribution_rule_id),
  FOREIGN KEY(supersedes_assignment_id) REFERENCES contribution_input_rule_assignments(contribution_input_rule_assignment_id),
  FOREIGN KEY(assigned_by_user_id) REFERENCES users(user_id)
);
CREATE INDEX IF NOT EXISTS ix_input_rule_assignment_current
  ON contribution_input_rule_assignments(project_id,contribution_input_id,assigned_at);
CREATE TRIGGER IF NOT EXISTS trg_input_rule_assignment_no_update
  BEFORE UPDATE ON contribution_input_rule_assignments
  BEGIN SELECT RAISE(ABORT,'ContributionInput rule assignment history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_input_rule_assignment_no_delete
  BEFORE DELETE ON contribution_input_rule_assignments
  BEGIN SELECT RAISE(ABORT,'ContributionInput rule assignment history is immutable'); END;

CREATE TABLE IF NOT EXISTS contribution_input_values (
  contribution_input_value_id BLOB NOT NULL CHECK (contribution_input_value_id IS NULL OR (typeof(contribution_input_value_id)='blob' AND length(contribution_input_value_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  value TEXT NOT NULL,
  unit TEXT COLLATE BINARY CHECK (unit IS NULL OR (length(unit)<=64 AND unit NOT GLOB '*[^ -~]*')),
  value_role TEXT COLLATE BINARY NOT NULL CHECK (value_role IS NULL OR length(value_role)<=64) CHECK (value_role IS NULL OR value_role NOT GLOB '*[^ -~]*'),
  currency_code TEXT COLLATE BINARY CHECK (currency_code IS NULL OR (length(currency_code)=3 AND currency_code GLOB '[A-Z][A-Z][A-Z]')) CHECK (currency_code IS NULL OR currency_code NOT GLOB '*[^ -~]*') CHECK (currency_code IS NULL OR length(currency_code)<=3),
  PRIMARY KEY (contribution_input_value_id),
  UNIQUE (contribution_input_id, contribution_input_value_id),
  FOREIGN KEY (contribution_input_id) REFERENCES contribution_inputs (contribution_input_id),
  FOREIGN KEY (value_role) REFERENCES value_roles (value_role),
  FOREIGN KEY (unit) REFERENCES unit_codes (unit_code),
  FOREIGN KEY (currency_code) REFERENCES unit_codes (unit_code),
  CHECK ((unit IS NULL AND currency_code IS NOT NULL) OR
         (unit IS NOT NULL AND currency_code IS NULL))
);

CREATE TRIGGER IF NOT EXISTS trg_contribution_input_values_domain_insert
BEFORE INSERT ON contribution_input_values
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1
  FROM value_roles vr
  JOIN unit_codes uc ON uc.unit_code=COALESCE(NEW.unit,NEW.currency_code)
  WHERE vr.value_role=NEW.value_role
    AND vr.dimension_kind=uc.dimension_kind
    AND ((vr.dimension_kind='CURRENCY' AND NEW.unit IS NULL AND NEW.currency_code IS NOT NULL AND uc.is_currency=1)
      OR (vr.dimension_kind<>'CURRENCY' AND NEW.unit IS NOT NULL AND NEW.currency_code IS NULL AND uc.is_currency=0))
)
BEGIN
  SELECT RAISE(ABORT,'invalid ContributionInputValue role/unit/currency domain');
END;

CREATE TRIGGER IF NOT EXISTS trg_contribution_input_values_domain_update
BEFORE UPDATE OF value_role,unit,currency_code ON contribution_input_values
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1
  FROM value_roles vr
  JOIN unit_codes uc ON uc.unit_code=COALESCE(NEW.unit,NEW.currency_code)
  WHERE vr.value_role=NEW.value_role
    AND vr.dimension_kind=uc.dimension_kind
    AND ((vr.dimension_kind='CURRENCY' AND NEW.unit IS NULL AND NEW.currency_code IS NOT NULL AND uc.is_currency=1)
      OR (vr.dimension_kind<>'CURRENCY' AND NEW.unit IS NOT NULL AND NEW.currency_code IS NULL AND uc.is_currency=0))
)
BEGIN
  SELECT RAISE(ABORT,'invalid ContributionInputValue role/unit/currency domain');
END;

CREATE TABLE IF NOT EXISTS measurement_methods (
  measurement_method_id BLOB NOT NULL CHECK (measurement_method_id IS NULL OR (typeof(measurement_method_id)='blob' AND length(measurement_method_id)=16)),
  code TEXT COLLATE BINARY NOT NULL CHECK (code IS NULL OR length(code)<=64) CHECK (code IS NULL OR code NOT GLOB '*[^ -~]*'),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  description TEXT,
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  PRIMARY KEY (measurement_method_id),
  UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS method_versions (
  method_version_id BLOB NOT NULL CHECK (method_version_id IS NULL OR (typeof(method_version_id)='blob' AND length(method_version_id)=16)),
  measurement_method_id BLOB NOT NULL CHECK (measurement_method_id IS NULL OR (typeof(measurement_method_id)='blob' AND length(measurement_method_id)=16)),
  version_no INTEGER NOT NULL CHECK (version_no>0 AND version_no<=4294967295),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  definition TEXT NOT NULL,
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=10 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND substr(valid_from,1,4)>='1000' AND date(valid_from,'+0 days')=valid_from)),
  valid_to TEXT CHECK (valid_to IS NULL OR valid_to>valid_from) CHECK (valid_to IS NULL OR (length(valid_to)=10 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND substr(valid_to,1,4)>='1000' AND date(valid_to,'+0 days')=valid_to)),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  PRIMARY KEY (method_version_id),
  UNIQUE (measurement_method_id, version_no),
  FOREIGN KEY (measurement_method_id) REFERENCES measurement_methods (measurement_method_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS measurement_records (
  measurement_record_id BLOB NOT NULL CHECK (measurement_record_id IS NULL OR (typeof(measurement_record_id)='blob' AND length(measurement_record_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  method_version_id BLOB NOT NULL CHECK (method_version_id IS NULL OR (typeof(method_version_id)='blob' AND length(method_version_id)=16)),
  measured_value TEXT NOT NULL,
  unit TEXT COLLATE BINARY NOT NULL CHECK (unit IS NULL OR length(unit)<=64) CHECK (unit IS NULL OR unit NOT GLOB '*[^ -~]*'),
  measured_at TEXT NOT NULL CHECK (measured_at IS NULL OR (length(measured_at)=27 AND measured_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(measured_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(measured_at,1,19))=substr(measured_at,1,19))),
  recorded_at TEXT NOT NULL CHECK (recorded_at IS NULL OR (length(recorded_at)=27 AND recorded_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(recorded_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(recorded_at,1,19))=substr(recorded_at,1,19))),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  supersedes_measurement_record_id BLOB CHECK (supersedes_measurement_record_id IS NULL OR (typeof(supersedes_measurement_record_id)='blob' AND length(supersedes_measurement_record_id)=16)),
  PRIMARY KEY (measurement_record_id),
  UNIQUE (project_id, measurement_record_id),
  UNIQUE (contribution_input_id, measurement_record_id),
  UNIQUE (supersedes_measurement_record_id),
  CHECK (supersedes_measurement_record_id IS NULL OR supersedes_measurement_record_id<>measurement_record_id),
  FOREIGN KEY (project_id, contribution_input_id) REFERENCES contribution_inputs (project_id, contribution_input_id),
  FOREIGN KEY (contribution_input_id, supersedes_measurement_record_id) REFERENCES measurement_records (contribution_input_id, measurement_record_id),
  FOREIGN KEY (method_version_id) REFERENCES method_versions (method_version_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS work_items (
  work_item_id BLOB NOT NULL CHECK (work_item_id IS NULL OR (typeof(work_item_id)='blob' AND length(work_item_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  title TEXT NOT NULL CHECK (title IS NULL OR length(title)<=200),
  description TEXT,
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=32) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  PRIMARY KEY (work_item_id),
  UNIQUE (project_id, work_item_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS shared_result_allocations (
  shared_result_allocation_id BLOB NOT NULL CHECK (typeof(shared_result_allocation_id)='blob' AND length(shared_result_allocation_id)=16),
  project_id BLOB NOT NULL CHECK (typeof(project_id)='blob' AND length(project_id)=16),
  work_item_id BLOB NOT NULL CHECK (typeof(work_item_id)='blob' AND length(work_item_id)=16),
  agreement_version_id BLOB NOT NULL CHECK (typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  agreement_contribution_rule_id BLOB NOT NULL CHECK (typeof(agreement_contribution_rule_id)='blob' AND length(agreement_contribution_rule_id)=16),
  allocation_version_no INTEGER NOT NULL CHECK (allocation_version_no>0 AND allocation_version_no<=4294967295),
  total_value TEXT NOT NULL CHECK (length(total_value)>0),
  unit_or_currency TEXT COLLATE BINARY NOT NULL CHECK (length(unit_or_currency)>0 AND length(unit_or_currency)<=64 AND unit_or_currency NOT GLOB '*[^ -~]*'),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IN ('DRAFT','CONFIRMED','SUPERSEDED','WITHDRAWN')),
  created_by_user_id BLOB NOT NULL CHECK (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  confirmed_at TEXT CHECK (confirmed_at IS NULL OR (length(confirmed_at)=27 AND confirmed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  reason TEXT NOT NULL CHECK (length(trim(reason))>0),
  supersedes_allocation_id BLOB CHECK (supersedes_allocation_id IS NULL OR (typeof(supersedes_allocation_id)='blob' AND length(supersedes_allocation_id)=16)),
  PRIMARY KEY (shared_result_allocation_id),
  UNIQUE (project_id, shared_result_allocation_id),
  UNIQUE (project_id, work_item_id, agreement_contribution_rule_id, allocation_version_no),
  UNIQUE (supersedes_allocation_id),
  FOREIGN KEY (project_id, work_item_id) REFERENCES work_items (project_id, work_item_id),
  FOREIGN KEY (agreement_version_id, agreement_contribution_rule_id) REFERENCES agreement_contribution_rules (agreement_version_id, agreement_contribution_rule_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  FOREIGN KEY (project_id, supersedes_allocation_id) REFERENCES shared_result_allocations (project_id, shared_result_allocation_id),
  CHECK (supersedes_allocation_id IS NULL OR supersedes_allocation_id<>shared_result_allocation_id),
  CHECK ((status='CONFIRMED' AND confirmed_at IS NOT NULL) OR (status<>'CONFIRMED' AND confirmed_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_shared_result_allocation_one_confirmed_per_rule
  ON shared_result_allocations(project_id,work_item_id,agreement_contribution_rule_id)
  WHERE status='CONFIRMED';

CREATE TABLE IF NOT EXISTS shared_result_allocation_lines (
  shared_result_allocation_line_id BLOB NOT NULL CHECK (typeof(shared_result_allocation_line_id)='blob' AND length(shared_result_allocation_line_id)=16),
  project_id BLOB NOT NULL CHECK (typeof(project_id)='blob' AND length(project_id)=16),
  shared_result_allocation_id BLOB NOT NULL CHECK (typeof(shared_result_allocation_id)='blob' AND length(shared_result_allocation_id)=16),
  project_participant_id BLOB NOT NULL CHECK (typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  contribution_input_id BLOB NOT NULL CHECK (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  contribution_input_value_id BLOB NOT NULL CHECK (typeof(contribution_input_value_id)='blob' AND length(contribution_input_value_id)=16),
  allocated_value TEXT NOT NULL CHECK (length(allocated_value)>0),
  unit_or_currency TEXT COLLATE BINARY NOT NULL CHECK (length(unit_or_currency)>0 AND length(unit_or_currency)<=64 AND unit_or_currency NOT GLOB '*[^ -~]*'),
  rationale TEXT NOT NULL CHECK (length(trim(rationale))>0),
  PRIMARY KEY (shared_result_allocation_line_id),
  UNIQUE (shared_result_allocation_id,contribution_input_id),
  UNIQUE (contribution_input_id,shared_result_allocation_line_id),
  FOREIGN KEY (project_id,shared_result_allocation_id) REFERENCES shared_result_allocations(project_id,shared_result_allocation_id),
  FOREIGN KEY (project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY (project_id,contribution_input_id,project_participant_id) REFERENCES contribution_inputs(project_id,contribution_input_id,project_participant_id),
  FOREIGN KEY (contribution_input_id,contribution_input_value_id) REFERENCES contribution_input_values(contribution_input_id,contribution_input_value_id)
);

CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_rule_insert
BEFORE INSERT ON shared_result_allocations
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM agreement_contribution_rules r
  WHERE r.agreement_version_id=NEW.agreement_version_id
    AND r.agreement_contribution_rule_id=NEW.agreement_contribution_rule_id
    AND r.shared_result_allocation_required=1
    AND r.allocation_unit_or_currency=NEW.unit_or_currency
)
BEGIN SELECT RAISE(ABORT,'allocation must use an enabled matching agreement rule and dimension'); END;

CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_rule_update
BEFORE UPDATE OF agreement_version_id,agreement_contribution_rule_id,unit_or_currency,project_id,work_item_id ON shared_result_allocations
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM agreement_contribution_rules r
  WHERE r.agreement_version_id=NEW.agreement_version_id
    AND r.agreement_contribution_rule_id=NEW.agreement_contribution_rule_id
    AND r.shared_result_allocation_required=1
    AND r.allocation_unit_or_currency=NEW.unit_or_currency
)
BEGIN SELECT RAISE(ABORT,'allocation must use an enabled matching agreement rule and dimension'); END;

CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_line_domain_insert
BEFORE INSERT ON shared_result_allocation_lines
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1
  FROM shared_result_allocations a
  JOIN agreement_contribution_rules r ON r.agreement_version_id=a.agreement_version_id
    AND r.agreement_contribution_rule_id=a.agreement_contribution_rule_id
  JOIN contribution_inputs ci ON ci.contribution_input_id=NEW.contribution_input_id
  JOIN contribution_input_values iv ON iv.contribution_input_id=ci.contribution_input_id
    AND iv.contribution_input_value_id=NEW.contribution_input_value_id
  WHERE a.shared_result_allocation_id=NEW.shared_result_allocation_id
    AND a.project_id=NEW.project_id
    AND a.status='DRAFT'
    AND ci.project_id=NEW.project_id
    AND ci.project_participant_id=NEW.project_participant_id
    AND ci.agreement_contribution_rule_id=a.agreement_contribution_rule_id
    AND iv.value_role=r.allocation_value_role
    AND COALESCE(iv.unit,iv.currency_code)=NEW.unit_or_currency
    AND a.unit_or_currency=NEW.unit_or_currency
)
BEGIN SELECT RAISE(ABORT,'allocation line source, participant, rule or dimension mismatch'); END;

CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_line_domain_update
BEFORE UPDATE ON shared_result_allocation_lines
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1
  FROM shared_result_allocations a
  JOIN agreement_contribution_rules r ON r.agreement_version_id=a.agreement_version_id
    AND r.agreement_contribution_rule_id=a.agreement_contribution_rule_id
  JOIN contribution_inputs ci ON ci.contribution_input_id=NEW.contribution_input_id
  JOIN contribution_input_values iv ON iv.contribution_input_id=ci.contribution_input_id
    AND iv.contribution_input_value_id=NEW.contribution_input_value_id
  WHERE a.shared_result_allocation_id=NEW.shared_result_allocation_id
    AND a.project_id=NEW.project_id
    AND a.status='DRAFT'
    AND ci.project_id=NEW.project_id
    AND ci.project_participant_id=NEW.project_participant_id
    AND ci.agreement_contribution_rule_id=a.agreement_contribution_rule_id
    AND iv.value_role=r.allocation_value_role
    AND COALESCE(iv.unit,iv.currency_code)=NEW.unit_or_currency
    AND a.unit_or_currency=NEW.unit_or_currency
)
BEGIN SELECT RAISE(ABORT,'allocation line source, participant, rule or dimension mismatch'); END;

CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_status_transition
BEFORE UPDATE OF status ON shared_result_allocations
FOR EACH ROW
WHEN NOT (
  (OLD.status='DRAFT' AND NEW.status IN ('DRAFT','CONFIRMED','WITHDRAWN'))
  OR (OLD.status='CONFIRMED' AND NEW.status IN ('SUPERSEDED','WITHDRAWN'))
  OR (OLD.status IN ('SUPERSEDED','WITHDRAWN') AND NEW.status=OLD.status)
)
BEGIN SELECT RAISE(ABORT,'invalid Allocation lifecycle transition'); END;

CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_confirmed_immutable
BEFORE UPDATE ON shared_result_allocations
FOR EACH ROW
WHEN OLD.status IN ('CONFIRMED','SUPERSEDED','WITHDRAWN')
 AND NOT (OLD.status='CONFIRMED' AND NEW.status IN ('SUPERSEDED','WITHDRAWN')
   AND NEW.shared_result_allocation_id=OLD.shared_result_allocation_id
   AND NEW.project_id=OLD.project_id AND NEW.work_item_id=OLD.work_item_id
   AND NEW.agreement_version_id=OLD.agreement_version_id
   AND NEW.agreement_contribution_rule_id=OLD.agreement_contribution_rule_id
   AND NEW.allocation_version_no=OLD.allocation_version_no
   AND NEW.total_value=OLD.total_value AND NEW.unit_or_currency=OLD.unit_or_currency
   AND NEW.created_by_user_id=OLD.created_by_user_id AND NEW.created_at=OLD.created_at
   AND NEW.reason=OLD.reason AND NEW.supersedes_allocation_id IS OLD.supersedes_allocation_id
   AND NEW.confirmed_at=OLD.confirmed_at)
BEGIN SELECT RAISE(ABORT,'confirmed allocation history is immutable except lifecycle status'); END;
CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_no_delete
BEFORE DELETE ON shared_result_allocations
FOR EACH ROW WHEN OLD.status<>'DRAFT'
BEGIN SELECT RAISE(ABORT,'effective allocation history cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_line_confirmed_immutable
BEFORE UPDATE ON shared_result_allocation_lines
FOR EACH ROW WHEN EXISTS (SELECT 1 FROM shared_result_allocations a WHERE a.shared_result_allocation_id=OLD.shared_result_allocation_id AND a.status<>'DRAFT')
BEGIN SELECT RAISE(ABORT,'confirmed allocation lines are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_shared_result_allocation_line_no_delete
BEFORE DELETE ON shared_result_allocation_lines
FOR EACH ROW WHEN EXISTS (SELECT 1 FROM shared_result_allocations a WHERE a.shared_result_allocation_id=OLD.shared_result_allocation_id AND a.status<>'DRAFT')
BEGIN SELECT RAISE(ABORT,'confirmed allocation lines cannot be deleted'); END;

CREATE TABLE IF NOT EXISTS work_logs (
  work_log_id BLOB NOT NULL CHECK (work_log_id IS NULL OR (typeof(work_log_id)='blob' AND length(work_log_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  work_item_id BLOB CHECK (work_item_id IS NULL OR (typeof(work_item_id)='blob' AND length(work_item_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  contribution_input_id BLOB CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  started_at TEXT NOT NULL CHECK (started_at IS NULL OR (length(started_at)=27 AND started_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(started_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(started_at,1,19))=substr(started_at,1,19))),
  ended_at TEXT CHECK (ended_at IS NULL OR (length(ended_at)=27 AND ended_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(ended_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(ended_at,1,19))=substr(ended_at,1,19))),
  quantity TEXT,
  unit TEXT COLLATE BINARY CHECK (unit IS NULL OR length(unit)<=64) CHECK (unit IS NULL OR unit NOT GLOB '*[^ -~]*'),
  description TEXT,
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IN ('ACTIVE','CANCELLED','SUPERSEDED')) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*') CHECK (status IS NULL OR length(status)<=32),
  PRIMARY KEY (work_log_id),
  UNIQUE (project_id, work_log_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, work_item_id) REFERENCES work_items (project_id, work_item_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (project_participant_id, contribution_input_id) REFERENCES contribution_inputs (project_participant_id, contribution_input_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  CHECK (ended_at IS NULL OR ended_at >= started_at),
  CHECK (quantity IS NULL OR unit IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS work_log_measurements (
  work_log_measurement_id BLOB NOT NULL CHECK (work_log_measurement_id IS NULL OR (typeof(work_log_measurement_id)='blob' AND length(work_log_measurement_id)=16)),
  work_log_id BLOB NOT NULL CHECK (work_log_id IS NULL OR (typeof(work_log_id)='blob' AND length(work_log_id)=16)),
  measurement_record_id BLOB NOT NULL CHECK (measurement_record_id IS NULL OR (typeof(measurement_record_id)='blob' AND length(measurement_record_id)=16)),
  included_quantity TEXT,
  PRIMARY KEY (work_log_measurement_id),
  UNIQUE (work_log_id, measurement_record_id),
  FOREIGN KEY (work_log_id) REFERENCES work_logs (work_log_id),
  FOREIGN KEY (measurement_record_id) REFERENCES measurement_records (measurement_record_id),
  CHECK (included_quantity IS NULL OR CAST(included_quantity AS NUMERIC) > 0)
);

CREATE TABLE IF NOT EXISTS work_log_revisions (
  work_log_revision_id BLOB NOT NULL CHECK (work_log_revision_id IS NULL OR (typeof(work_log_revision_id)='blob' AND length(work_log_revision_id)=16)),
  work_log_id BLOB NOT NULL CHECK (work_log_id IS NULL OR (typeof(work_log_id)='blob' AND length(work_log_id)=16)),
  previous_values TEXT NOT NULL CHECK (previous_values IS NULL OR (json_valid(previous_values) AND json_type(previous_values)='object')),
  changed_by_user_id BLOB NOT NULL CHECK (changed_by_user_id IS NULL OR (typeof(changed_by_user_id)='blob' AND length(changed_by_user_id)=16)),
  changed_at TEXT NOT NULL CHECK (changed_at IS NULL OR (length(changed_at)=27 AND changed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(changed_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(changed_at,1,19))=substr(changed_at,1,19))),
  reason TEXT NOT NULL,
  change_type TEXT COLLATE BINARY NOT NULL CHECK (change_type IN ('UPDATE','CANCEL')) CHECK (change_type IS NULL OR change_type NOT GLOB '*[^ -~]*') CHECK (change_type IS NULL OR length(change_type)<=16),
  PRIMARY KEY (work_log_revision_id),
  FOREIGN KEY (work_log_id) REFERENCES work_logs (work_log_id),
  FOREIGN KEY (changed_by_user_id) REFERENCES users (user_id)
);

CREATE TABLE IF NOT EXISTS work_log_corrections (
  work_log_correction_id BLOB NOT NULL CHECK (work_log_correction_id IS NULL OR (typeof(work_log_correction_id)='blob' AND length(work_log_correction_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  source_work_log_id BLOB NOT NULL CHECK (source_work_log_id IS NULL OR (typeof(source_work_log_id)='blob' AND length(source_work_log_id)=16)),
  replacement_work_log_id BLOB CHECK (replacement_work_log_id IS NULL OR (typeof(replacement_work_log_id)='blob' AND length(replacement_work_log_id)=16)),
  correction_type TEXT COLLATE BINARY NOT NULL CHECK (correction_type IS NULL OR length(correction_type)<=16) CHECK (correction_type IS NULL OR correction_type NOT GLOB '*[^ -~]*'),
  reason TEXT NOT NULL,
  corrected_by_user_id BLOB NOT NULL CHECK (corrected_by_user_id IS NULL OR (typeof(corrected_by_user_id)='blob' AND length(corrected_by_user_id)=16)),
  corrected_at TEXT NOT NULL CHECK (corrected_at IS NULL OR (length(corrected_at)=27 AND corrected_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(corrected_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(corrected_at,1,19))=substr(corrected_at,1,19))),
  downstream_review_status TEXT COLLATE BINARY NOT NULL CHECK (downstream_review_status IS NULL OR length(downstream_review_status)<=32) CHECK (downstream_review_status IS NULL OR downstream_review_status NOT GLOB '*[^ -~]*'),
  reviewed_by_user_id BLOB CHECK (reviewed_by_user_id IS NULL OR (typeof(reviewed_by_user_id)='blob' AND length(reviewed_by_user_id)=16)),
  reviewed_at TEXT CHECK (reviewed_at IS NULL OR (length(reviewed_at)=27 AND reviewed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(reviewed_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(reviewed_at,1,19))=substr(reviewed_at,1,19))),
  PRIMARY KEY (work_log_correction_id),
  UNIQUE (project_id, work_log_correction_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, source_work_log_id) REFERENCES work_logs (project_id, work_log_id),
  FOREIGN KEY (project_id, replacement_work_log_id) REFERENCES work_logs (project_id, work_log_id),
  FOREIGN KEY (corrected_by_user_id) REFERENCES users (user_id),
  FOREIGN KEY (reviewed_by_user_id) REFERENCES users (user_id),
  UNIQUE (source_work_log_id),
  UNIQUE (replacement_work_log_id),
  CHECK ((correction_type='REPLACE' AND replacement_work_log_id IS NOT NULL) OR
         (correction_type='CANCEL' AND replacement_work_log_id IS NULL)),
  CHECK (downstream_review_status IN
         ('NOT_APPLICABLE','PENDING','IN_PROGRESS','COMPLETED','NO_CHANGE_REQUIRED')),
  CHECK ((reviewed_by_user_id IS NULL AND reviewed_at IS NULL) OR
         (reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL)),
  CHECK (downstream_review_status NOT IN ('COMPLETED','NO_CHANGE_REQUIRED') OR
         (reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL)),
  CHECK (downstream_review_status <> 'NOT_APPLICABLE' OR
         (reviewed_by_user_id IS NULL AND reviewed_at IS NULL))
);

CREATE TABLE IF NOT EXISTS work_log_correction_review_items (
  work_log_correction_review_item_id BLOB NOT NULL CHECK (work_log_correction_review_item_id IS NULL OR (typeof(work_log_correction_review_item_id)='blob' AND length(work_log_correction_review_item_id)=16)),
  work_log_correction_id BLOB NOT NULL CHECK (work_log_correction_id IS NULL OR (typeof(work_log_correction_id)='blob' AND length(work_log_correction_id)=16)),
  stage_code TEXT COLLATE BINARY NOT NULL CHECK (stage_code IS NULL OR length(stage_code)<=24) CHECK (stage_code IS NULL OR stage_code NOT GLOB '*[^ -~]*'),
  source_measurement_record_id BLOB CHECK (source_measurement_record_id IS NULL OR (typeof(source_measurement_record_id)='blob' AND length(source_measurement_record_id)=16)),
  replacement_measurement_record_id BLOB CHECK (replacement_measurement_record_id IS NULL OR (typeof(replacement_measurement_record_id)='blob' AND length(replacement_measurement_record_id)=16)),
  source_verification_record_id BLOB CHECK (source_verification_record_id IS NULL OR (typeof(source_verification_record_id)='blob' AND length(source_verification_record_id)=16)),
  replacement_verification_record_id BLOB CHECK (replacement_verification_record_id IS NULL OR (typeof(replacement_verification_record_id)='blob' AND length(replacement_verification_record_id)=16)),
  source_acceptance_id BLOB CHECK (source_acceptance_id IS NULL OR (typeof(source_acceptance_id)='blob' AND length(source_acceptance_id)=16)),
  replacement_acceptance_id BLOB CHECK (replacement_acceptance_id IS NULL OR (typeof(replacement_acceptance_id)='blob' AND length(replacement_acceptance_id)=16)),
  source_contribution_id BLOB CHECK (source_contribution_id IS NULL OR (typeof(source_contribution_id)='blob' AND length(source_contribution_id)=16)),
  replacement_contribution_id BLOB CHECK (replacement_contribution_id IS NULL OR (typeof(replacement_contribution_id)='blob' AND length(replacement_contribution_id)=16)),
  source_contribution_valuation_id BLOB CHECK (source_contribution_valuation_id IS NULL OR (typeof(source_contribution_valuation_id)='blob' AND length(source_contribution_valuation_id)=16)),
  replacement_contribution_valuation_id BLOB CHECK (replacement_contribution_valuation_id IS NULL OR (typeof(replacement_contribution_valuation_id)='blob' AND length(replacement_contribution_valuation_id)=16)),
  source_ledger_entry_id BLOB CHECK (source_ledger_entry_id IS NULL OR (typeof(source_ledger_entry_id)='blob' AND length(source_ledger_entry_id)=16)),
  ledger_correction_id BLOB CHECK (ledger_correction_id IS NULL OR (typeof(ledger_correction_id)='blob' AND length(ledger_correction_id)=16)),
  decision TEXT COLLATE BINARY CHECK (decision IS NULL OR length(decision)<=24) CHECK (decision IS NULL OR decision NOT GLOB '*[^ -~]*'),
  rationale TEXT,
  reviewed_by_user_id BLOB CHECK (reviewed_by_user_id IS NULL OR (typeof(reviewed_by_user_id)='blob' AND length(reviewed_by_user_id)=16)),
  reviewed_at TEXT CHECK (reviewed_at IS NULL OR (length(reviewed_at)=27 AND reviewed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(reviewed_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(reviewed_at,1,19))=substr(reviewed_at,1,19))),
  PRIMARY KEY (work_log_correction_review_item_id),
  FOREIGN KEY (work_log_correction_id) REFERENCES work_log_corrections (work_log_correction_id),
  FOREIGN KEY (source_measurement_record_id) REFERENCES measurement_records (measurement_record_id),
  FOREIGN KEY (replacement_measurement_record_id) REFERENCES measurement_records (measurement_record_id),
  FOREIGN KEY (source_verification_record_id) REFERENCES verification_records (verification_record_id),
  FOREIGN KEY (replacement_verification_record_id) REFERENCES verification_records (verification_record_id),
  FOREIGN KEY (source_acceptance_id) REFERENCES acceptances (acceptance_id),
  FOREIGN KEY (replacement_acceptance_id) REFERENCES acceptances (acceptance_id),
  FOREIGN KEY (source_contribution_id) REFERENCES contributions (contribution_id),
  FOREIGN KEY (replacement_contribution_id) REFERENCES contributions (contribution_id),
  FOREIGN KEY (source_contribution_valuation_id) REFERENCES contribution_valuations (contribution_valuation_id),
  FOREIGN KEY (replacement_contribution_valuation_id) REFERENCES contribution_valuations (contribution_valuation_id),
  FOREIGN KEY (source_ledger_entry_id) REFERENCES contribution_ledger_entries (ledger_entry_id),
  FOREIGN KEY (ledger_correction_id) REFERENCES contribution_ledger_corrections (ledger_correction_id),
  FOREIGN KEY (reviewed_by_user_id) REFERENCES users (user_id),
  UNIQUE (work_log_correction_id, source_measurement_record_id),
  UNIQUE (work_log_correction_id, source_verification_record_id),
  UNIQUE (work_log_correction_id, source_acceptance_id),
  UNIQUE (work_log_correction_id, source_contribution_id),
  UNIQUE (work_log_correction_id, source_contribution_valuation_id),
  UNIQUE (work_log_correction_id, source_ledger_entry_id),
  CHECK ((stage_code='MEASUREMENT' AND ((source_measurement_record_id IS NOT NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL) OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL))) OR (stage_code='VERIFICATION' AND ((source_measurement_record_id IS NULL AND source_verification_record_id IS NOT NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL) OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL))) OR (stage_code='ACCEPTANCE' AND ((source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NOT NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL) OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL))) OR (stage_code='CONTRIBUTION' AND ((source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NOT NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL) OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL))) OR (stage_code='VALUATION' AND ((source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NOT NULL AND source_ledger_entry_id IS NULL) OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL))) OR (stage_code='LEDGER' AND ((source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NOT NULL) OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL))))
  CHECK ((stage_code='MEASUREMENT' OR replacement_measurement_record_id IS NULL) AND (stage_code='VERIFICATION' OR replacement_verification_record_id IS NULL) AND (stage_code='ACCEPTANCE' OR replacement_acceptance_id IS NULL) AND (stage_code='CONTRIBUTION' OR replacement_contribution_id IS NULL) AND (stage_code='VALUATION' OR replacement_contribution_valuation_id IS NULL) AND (stage_code='LEDGER' OR ledger_correction_id IS NULL)),
  CHECK (decision IS NULL OR decision IN ('REVISED','NO_CHANGE_REQUIRED','NOT_APPLICABLE','NO_EXISTING_RESULT')),
  CHECK ((decision IS NULL AND reviewed_by_user_id IS NULL AND reviewed_at IS NULL) OR (decision IS NOT NULL AND reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL)),
  CHECK (decision <> 'REVISED' OR ((source_measurement_record_id IS NOT NULL OR source_verification_record_id IS NOT NULL OR source_acceptance_id IS NOT NULL OR source_contribution_id IS NOT NULL OR source_contribution_valuation_id IS NOT NULL OR source_ledger_entry_id IS NOT NULL) AND (replacement_measurement_record_id IS NOT NULL OR replacement_verification_record_id IS NOT NULL OR replacement_acceptance_id IS NOT NULL OR replacement_contribution_id IS NOT NULL OR replacement_contribution_valuation_id IS NOT NULL OR ledger_correction_id IS NOT NULL))),
  CHECK (decision <> 'NO_CHANGE_REQUIRED' OR ((source_measurement_record_id IS NOT NULL OR source_verification_record_id IS NOT NULL OR source_acceptance_id IS NOT NULL OR source_contribution_id IS NOT NULL OR source_contribution_valuation_id IS NOT NULL OR source_ledger_entry_id IS NOT NULL) AND (replacement_measurement_record_id IS NULL AND replacement_verification_record_id IS NULL AND replacement_acceptance_id IS NULL AND replacement_contribution_id IS NULL AND replacement_contribution_valuation_id IS NULL AND ledger_correction_id IS NULL) AND rationale IS NOT NULL)),
  CHECK (decision NOT IN ('NOT_APPLICABLE','NO_EXISTING_RESULT') OR (source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL AND replacement_measurement_record_id IS NULL AND replacement_verification_record_id IS NULL AND replacement_acceptance_id IS NULL AND replacement_contribution_id IS NULL AND replacement_contribution_valuation_id IS NULL AND ledger_correction_id IS NULL)),
  CHECK (decision NOT IN ('NO_CHANGE_REQUIRED','NOT_APPLICABLE') OR rationale IS NOT NULL),
  CHECK (decision IS NOT NULL OR (replacement_measurement_record_id IS NULL AND replacement_verification_record_id IS NULL AND replacement_acceptance_id IS NULL AND replacement_contribution_id IS NULL AND replacement_contribution_valuation_id IS NULL AND ledger_correction_id IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_review_item_stage_level ON work_log_correction_review_items (work_log_correction_id, CASE WHEN source_measurement_record_id IS NULL AND source_verification_record_id IS NULL AND source_acceptance_id IS NULL AND source_contribution_id IS NULL AND source_contribution_valuation_id IS NULL AND source_ledger_entry_id IS NULL THEN stage_code ELSE NULL END);

CREATE TABLE IF NOT EXISTS contract_work_consultant_assignments (
  assignment_id BLOB NOT NULL CHECK(typeof(assignment_id)='blob' AND length(assignment_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  agreement_id BLOB NOT NULL CHECK(typeof(agreement_id)='blob' AND length(agreement_id)=16),
  work_item_id BLOB NOT NULL CHECK(typeof(work_item_id)='blob' AND length(work_item_id)=16),
  consultant_project_participant_id BLOB NOT NULL CHECK(typeof(consultant_project_participant_id)='blob' AND length(consultant_project_participant_id)=16),
  assigned_by_project_participant_id BLOB NOT NULL CHECK(typeof(assigned_by_project_participant_id)='blob' AND length(assigned_by_project_participant_id)=16),
  assigned_at TEXT NOT NULL CHECK(length(assigned_at)=27),
  valid_until TEXT NOT NULL CHECK(length(valid_until)=27 AND valid_until>assigned_at),
  reason TEXT NOT NULL CHECK(length(trim(reason))>0 AND length(reason)<=1000),
  revoked_at TEXT CHECK(revoked_at IS NULL OR length(revoked_at)=27),
  revoked_by_project_participant_id BLOB CHECK(revoked_by_project_participant_id IS NULL OR (typeof(revoked_by_project_participant_id)='blob' AND length(revoked_by_project_participant_id)=16)),
  revocation_reason TEXT,
  PRIMARY KEY(assignment_id),
  FOREIGN KEY(project_id,agreement_id) REFERENCES agreements(project_id,agreement_id),
  FOREIGN KEY(project_id,work_item_id) REFERENCES work_items(project_id,work_item_id),
  FOREIGN KEY(project_id,consultant_project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(project_id,assigned_by_project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(project_id,revoked_by_project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  CHECK((revoked_at IS NULL AND revoked_by_project_participant_id IS NULL AND revocation_reason IS NULL) OR
        (revoked_at IS NOT NULL AND revoked_by_project_participant_id IS NOT NULL AND revocation_reason IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_contract_work_consultant_assignment_lookup
 ON contract_work_consultant_assignments(project_id,agreement_id,work_item_id,consultant_project_participant_id,valid_until)
 WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS contract_work_reviewer_assignments (
  contract_work_reviewer_assignment_id BLOB NOT NULL CHECK (typeof(contract_work_reviewer_assignment_id)='blob' AND length(contract_work_reviewer_assignment_id)=16),
  project_id BLOB NOT NULL CHECK (typeof(project_id)='blob' AND length(project_id)=16),
  agreement_id BLOB NOT NULL CHECK (typeof(agreement_id)='blob' AND length(agreement_id)=16),
  contribution_input_id BLOB NOT NULL CHECK (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  reviewer_project_participant_id BLOB NOT NULL CHECK (typeof(reviewer_project_participant_id)='blob' AND length(reviewer_project_participant_id)=16),
  assigned_by_project_participant_id BLOB NOT NULL CHECK (typeof(assigned_by_project_participant_id)='blob' AND length(assigned_by_project_participant_id)=16),
  assigned_at TEXT NOT NULL CHECK (length(assigned_at)=27),
  assignment_reason TEXT NOT NULL CHECK (length(trim(assignment_reason))>0 AND length(assignment_reason)<=1000),
  revoked_at TEXT CHECK (revoked_at IS NULL OR length(revoked_at)=27),
  revoked_by_project_participant_id BLOB CHECK (revoked_by_project_participant_id IS NULL OR (typeof(revoked_by_project_participant_id)='blob' AND length(revoked_by_project_participant_id)=16)),
  revocation_reason TEXT,
  PRIMARY KEY (contract_work_reviewer_assignment_id),
  FOREIGN KEY (project_id,agreement_id) REFERENCES agreements(project_id,agreement_id),
  FOREIGN KEY (project_id,contribution_input_id) REFERENCES contribution_inputs(project_id,contribution_input_id),
  FOREIGN KEY (project_id,reviewer_project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY (project_id,assigned_by_project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY (project_id,revoked_by_project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  CHECK ((revoked_at IS NULL AND revoked_by_project_participant_id IS NULL AND revocation_reason IS NULL) OR
         (revoked_at IS NOT NULL AND revoked_by_project_participant_id IS NOT NULL AND revocation_reason IS NOT NULL)),
  CHECK (revoked_at IS NULL OR revoked_at>=assigned_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_contract_work_reviewer_assignment_active
  ON contract_work_reviewer_assignments(project_id,agreement_id,contribution_input_id)
  WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS work_log_correction_reviewer_assignments (
  work_log_correction_reviewer_assignment_id BLOB NOT NULL CHECK (work_log_correction_reviewer_assignment_id IS NULL OR (typeof(work_log_correction_reviewer_assignment_id)='blob' AND length(work_log_correction_reviewer_assignment_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  work_log_correction_id BLOB NOT NULL CHECK (work_log_correction_id IS NULL OR (typeof(work_log_correction_id)='blob' AND length(work_log_correction_id)=16)),
  reviewer_project_participant_id BLOB NOT NULL CHECK (reviewer_project_participant_id IS NULL OR (typeof(reviewer_project_participant_id)='blob' AND length(reviewer_project_participant_id)=16)),
  assigned_by_project_participant_id BLOB NOT NULL CHECK (assigned_by_project_participant_id IS NULL OR (typeof(assigned_by_project_participant_id)='blob' AND length(assigned_by_project_participant_id)=16)),
  assigned_at TEXT NOT NULL CHECK (assigned_at IS NULL OR (length(assigned_at)=27 AND assigned_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(assigned_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(assigned_at,1,19))=substr(assigned_at,1,19))),
  assignment_reason TEXT NOT NULL,
  revoked_at TEXT CHECK (revoked_at IS NULL OR (length(revoked_at)=27 AND revoked_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(revoked_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(revoked_at,1,19))=substr(revoked_at,1,19))),
  revoked_by_project_participant_id BLOB CHECK (revoked_by_project_participant_id IS NULL OR (typeof(revoked_by_project_participant_id)='blob' AND length(revoked_by_project_participant_id)=16)),
  revocation_reason TEXT,
  PRIMARY KEY (work_log_correction_reviewer_assignment_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, work_log_correction_id) REFERENCES work_log_corrections (project_id, work_log_correction_id),
  FOREIGN KEY (project_id, reviewer_project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (project_id, assigned_by_project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (project_id, revoked_by_project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  CHECK ((revoked_at IS NULL AND revoked_by_project_participant_id IS NULL AND revocation_reason IS NULL) OR (revoked_at IS NOT NULL AND revoked_by_project_participant_id IS NOT NULL AND revocation_reason IS NOT NULL)),
  CHECK (revoked_at IS NULL OR revoked_at > assigned_at)
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_reviewer_assignment_active_correction ON work_log_correction_reviewer_assignments (work_log_correction_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS project_decisions (
  project_decision_id BLOB NOT NULL CHECK (project_decision_id IS NULL OR (typeof(project_decision_id)='blob' AND length(project_decision_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  title TEXT NOT NULL CHECK (title IS NULL OR length(title)<=200),
  decision_text TEXT NOT NULL,
  rationale TEXT,
  recorded_by_user_id BLOB NOT NULL CHECK (recorded_by_user_id IS NULL OR (typeof(recorded_by_user_id)='blob' AND length(recorded_by_user_id)=16)),
  recorded_at TEXT NOT NULL CHECK (recorded_at IS NULL OR (length(recorded_at)=27 AND recorded_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(recorded_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(recorded_at,1,19))=substr(recorded_at,1,19))),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IN ('RECORDED','SUPERSEDED')) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*') CHECK (status IS NULL OR length(status)<=16),
  supersedes_decision_id BLOB CHECK (supersedes_decision_id IS NULL OR (typeof(supersedes_decision_id)='blob' AND length(supersedes_decision_id)=16)),
  PRIMARY KEY (project_decision_id),
  UNIQUE (project_id, project_decision_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, supersedes_decision_id) REFERENCES project_decisions (project_id, project_decision_id),
  FOREIGN KEY (recorded_by_user_id) REFERENCES users (user_id),
  CHECK (supersedes_decision_id IS NULL OR supersedes_decision_id <> project_decision_id)
);

CREATE TABLE IF NOT EXISTS project_decision_participants (
  project_decision_participant_id BLOB NOT NULL CHECK (project_decision_participant_id IS NULL OR (typeof(project_decision_participant_id)='blob' AND length(project_decision_participant_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  project_decision_id BLOB NOT NULL CHECK (project_decision_id IS NULL OR (typeof(project_decision_id)='blob' AND length(project_decision_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  participation_role TEXT COLLATE BINARY NOT NULL CHECK (participation_role IS NULL OR length(participation_role)<=32) CHECK (participation_role IS NULL OR participation_role NOT GLOB '*[^ -~]*'),
  acknowledgement_status TEXT COLLATE BINARY NOT NULL CHECK (acknowledgement_status IS NULL OR length(acknowledgement_status)<=24) CHECK (acknowledgement_status IS NULL OR acknowledgement_status NOT GLOB '*[^ -~]*'),
  acknowledged_at TEXT CHECK (acknowledged_at IS NULL OR (length(acknowledged_at)=27 AND acknowledged_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(acknowledged_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(acknowledged_at,1,19))=substr(acknowledged_at,1,19))),
  comment TEXT,
  PRIMARY KEY (project_decision_participant_id),
  UNIQUE (project_id, project_decision_participant_id),
  FOREIGN KEY (project_id, project_decision_id) REFERENCES project_decisions (project_id, project_decision_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  UNIQUE (project_decision_id, project_participant_id),
  CHECK (acknowledgement_status IN ('NOT_REQUIRED','PENDING','ACKNOWLEDGED','DISAGREED')),
  CHECK ((acknowledgement_status IN ('ACKNOWLEDGED','DISAGREED') AND acknowledged_at IS NOT NULL) OR (acknowledgement_status IN ('NOT_REQUIRED','PENDING') AND acknowledged_at IS NULL))
);

CREATE TABLE IF NOT EXISTS project_decision_participant_responses (
  response_id BLOB NOT NULL CHECK(typeof(response_id)='blob' AND length(response_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  project_decision_id BLOB NOT NULL CHECK(typeof(project_decision_id)='blob' AND length(project_decision_id)=16),
  project_decision_participant_id BLOB NOT NULL CHECK(typeof(project_decision_participant_id)='blob' AND length(project_decision_participant_id)=16),
  outcome TEXT COLLATE BINARY NOT NULL CHECK(outcome IN ('ACKNOWLEDGED','DISAGREED')),
  comment TEXT,
  responded_by_user_id BLOB NOT NULL CHECK(typeof(responded_by_user_id)='blob' AND length(responded_by_user_id)=16),
  occurred_at TEXT NOT NULL CHECK(length(occurred_at)=27 AND occurred_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  supersedes_response_id BLOB CHECK(supersedes_response_id IS NULL OR (typeof(supersedes_response_id)='blob' AND length(supersedes_response_id)=16)),
  PRIMARY KEY(response_id),
  UNIQUE(project_id,response_id),
  FOREIGN KEY(project_id,project_decision_id) REFERENCES project_decisions(project_id,project_decision_id),
  FOREIGN KEY(project_id,project_decision_participant_id) REFERENCES project_decision_participants(project_id,project_decision_participant_id),
  FOREIGN KEY(responded_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(project_id,supersedes_response_id) REFERENCES project_decision_participant_responses(project_id,response_id),
  CHECK(outcome<>'DISAGREED' OR (comment IS NOT NULL AND length(trim(comment))>0))
);
CREATE INDEX IF NOT EXISTS ix_project_decision_response_history
  ON project_decision_participant_responses(project_decision_participant_id,occurred_at,response_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_project_decision_response_successor
  ON project_decision_participant_responses(project_id,supersedes_response_id)
  WHERE supersedes_response_id IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS trg_project_decision_response_no_update
  BEFORE UPDATE ON project_decision_participant_responses
  BEGIN SELECT RAISE(ABORT,'ProjectDecision response history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_decision_response_no_delete
  BEFORE DELETE ON project_decision_participant_responses
  BEGIN SELECT RAISE(ABORT,'ProjectDecision response history is immutable'); END;

CREATE TABLE IF NOT EXISTS command_idempotency_receipts (
  receipt_id BLOB NOT NULL CHECK(typeof(receipt_id)='blob' AND length(receipt_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  actor_user_id BLOB NOT NULL CHECK(typeof(actor_user_id)='blob' AND length(actor_user_id)=16),
  command_name TEXT COLLATE BINARY NOT NULL CHECK(length(command_name) BETWEEN 1 AND 96),
  idempotency_key TEXT COLLATE BINARY NOT NULL CHECK(length(idempotency_key) BETWEEN 1 AND 128),
  request_hash TEXT COLLATE BINARY NOT NULL CHECK(length(request_hash)=64 AND request_hash NOT GLOB '*[^0-9a-f]*'),
  state TEXT COLLATE BINARY NOT NULL CHECK(state='COMPLETED'),
  response_json TEXT NOT NULL CHECK(json_valid(response_json)),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  completed_at TEXT NOT NULL CHECK(length(completed_at)=27 AND completed_at>=created_at),
  PRIMARY KEY(receipt_id),
  UNIQUE(project_id,actor_user_id,command_name,idempotency_key),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(actor_user_id) REFERENCES users(user_id)
);
CREATE INDEX IF NOT EXISTS ix_command_idempotency_receipt_lookup
  ON command_idempotency_receipts(project_id,actor_user_id,command_name,idempotency_key);
CREATE TRIGGER IF NOT EXISTS trg_command_idempotency_receipt_no_update
  BEFORE UPDATE ON command_idempotency_receipts
  BEGIN SELECT RAISE(ABORT,'Command idempotency receipts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_command_idempotency_receipt_no_delete
  BEFORE DELETE ON command_idempotency_receipts
  BEGIN SELECT RAISE(ABORT,'Command idempotency receipts are immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_project_decision_response_scope_insert
  BEFORE INSERT ON project_decision_participant_responses
  BEGIN
    SELECT CASE WHEN NOT EXISTS (
      SELECT 1 FROM project_decision_participants pdp
      WHERE pdp.project_id=NEW.project_id
        AND pdp.project_decision_id=NEW.project_decision_id
        AND pdp.project_decision_participant_id=NEW.project_decision_participant_id
        AND pdp.acknowledgement_status<>'NOT_REQUIRED'
    ) THEN RAISE(ABORT,'response participant/decision scope mismatch or terminal participant') END;
    SELECT CASE WHEN NEW.supersedes_response_id IS NOT NULL AND NOT EXISTS (
      SELECT 1 FROM project_decision_participant_responses prior
      WHERE prior.project_id=NEW.project_id
        AND prior.response_id=NEW.supersedes_response_id
        AND prior.project_decision_participant_id=NEW.project_decision_participant_id
    ) THEN RAISE(ABORT,'response predecessor belongs to another participant row') END;
  END;

CREATE TABLE IF NOT EXISTS project_process_profile_versions (
  project_process_profile_version_id BLOB NOT NULL CHECK (project_process_profile_version_id IS NULL OR (typeof(project_process_profile_version_id)='blob' AND length(project_process_profile_version_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  version_no INTEGER NOT NULL CHECK (version_no>0 AND version_no<=4294967295),
  profile_code TEXT COLLATE BINARY NOT NULL CHECK (profile_code IS NULL OR length(profile_code)<=16) CHECK (profile_code IS NULL OR profile_code NOT GLOB '*[^ -~]*'),
  specification_revision TEXT COLLATE BINARY NOT NULL CHECK (specification_revision IS NULL OR length(specification_revision)<=32) CHECK (specification_revision IS NULL OR specification_revision NOT GLOB '*[^ -~]*'),
  profile_config_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(profile_config_json)),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  reason TEXT NOT NULL,
  PRIMARY KEY (project_process_profile_version_id),
  UNIQUE (project_id, project_process_profile_version_id),
  UNIQUE (project_id, version_no),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  CHECK (profile_code IN ('BASIC','EXTENDED','FULL'))
);

CREATE TABLE IF NOT EXISTS matching_sessions (
  matching_session_id BLOB NOT NULL CHECK(typeof(matching_session_id)='blob' AND length(matching_session_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  requirements_version_id BLOB NOT NULL CHECK(typeof(requirements_version_id)='blob' AND length(requirements_version_id)=16),
  candidate_profile_version_id BLOB NOT NULL CHECK(typeof(candidate_profile_version_id)='blob' AND length(candidate_profile_version_id)=16),
  role_template_version_id BLOB NOT NULL CHECK(typeof(role_template_version_id)='blob' AND length(role_template_version_id)=16),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('BLOCKED_EVIDENCE','ACTIVE','STALE','COMPLETED','CANCELLED')),
  blocked_evidence_properties_json TEXT NOT NULL DEFAULT '[]'
    CHECK(json_valid(blocked_evidence_properties_json) AND json_type(blocked_evidence_properties_json)='array'),
  contractual_decisions_json TEXT NOT NULL DEFAULT '{}'
    CHECK(json_valid(contractual_decisions_json) AND json_type(contractual_decisions_json)='object'),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19)),
  updated_at TEXT NOT NULL CHECK(length(updated_at)=27 AND updated_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(updated_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(updated_at,1,19))=substr(updated_at,1,19) AND updated_at>=created_at),
  completed_at TEXT CHECK(completed_at IS NULL OR (length(completed_at)=27 AND completed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%S',substr(completed_at,1,19))=substr(completed_at,1,19) AND completed_at>=created_at)),
  cancelled_at TEXT CHECK(cancelled_at IS NULL OR (length(cancelled_at)=27 AND cancelled_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND strftime('%Y-%m-%dT%H:%M:%S',substr(cancelled_at,1,19))=substr(cancelled_at,1,19) AND cancelled_at>=created_at)),
  supersedes_session_id BLOB CHECK(supersedes_session_id IS NULL OR (typeof(supersedes_session_id)='blob' AND length(supersedes_session_id)=16)),
  stale_source_type TEXT COLLATE BINARY CHECK(stale_source_type IS NULL OR stale_source_type IN
    ('CONTRIBUTION_INPUT','CONTRIBUTION_INPUT_VALUE','MEASUREMENT_RECORD','EVIDENCE_ATTACHMENT','VERIFICATION_RECORD')),
  stale_source_id BLOB CHECK(stale_source_id IS NULL OR (typeof(stale_source_id)='blob' AND length(stale_source_id)=16)),
  PRIMARY KEY(matching_session_id),
  UNIQUE(project_id,matching_session_id),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(project_id,supersedes_session_id) REFERENCES matching_sessions(project_id,matching_session_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  CHECK((status='COMPLETED' AND completed_at IS NOT NULL AND cancelled_at IS NULL AND stale_source_type IS NULL AND stale_source_id IS NULL)
     OR (status='CANCELLED' AND cancelled_at IS NOT NULL AND completed_at IS NULL AND stale_source_type IS NULL AND stale_source_id IS NULL)
     OR (status='STALE' AND completed_at IS NULL AND cancelled_at IS NULL AND stale_source_type IS NOT NULL AND stale_source_id IS NOT NULL)
     OR (status IN ('BLOCKED_EVIDENCE','ACTIVE') AND completed_at IS NULL AND cancelled_at IS NULL AND stale_source_type IS NULL AND stale_source_id IS NULL))
);

CREATE INDEX IF NOT EXISTS idx_matching_sessions_project_status
  ON matching_sessions(project_id,status,created_at);

CREATE UNIQUE INDEX IF NOT EXISTS ux_matching_session_one_successor
  ON matching_sessions(supersedes_session_id) WHERE supersedes_session_id IS NOT NULL;


CREATE TRIGGER IF NOT EXISTS trg_matching_session_pins_immutable
BEFORE UPDATE OF project_id,requirements_version_id,candidate_profile_version_id,
                 role_template_version_id,created_by_user_id,created_at
ON matching_sessions
BEGIN
  SELECT RAISE(ABORT, 'Matching Session version pins and origin are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_terminal_immutable
BEFORE UPDATE ON matching_sessions
WHEN OLD.status IN ('COMPLETED','CANCELLED')
BEGIN
  SELECT RAISE(ABORT, 'terminal Matching Session is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_transition_guard
BEFORE UPDATE OF status ON matching_sessions
WHEN OLD.status<>NEW.status
 AND NOT (
   (OLD.status='BLOCKED_EVIDENCE' AND NEW.status IN ('ACTIVE','CANCELLED'))
   OR (OLD.status='ACTIVE' AND NEW.status IN ('STALE','COMPLETED','CANCELLED'))
 )
BEGIN
  SELECT RAISE(ABORT, 'invalid Matching Session lifecycle transition; stale and terminal sessions require a successor');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_successor_link_immutable
BEFORE UPDATE OF supersedes_session_id ON matching_sessions
WHEN OLD.supersedes_session_id IS NOT NEW.supersedes_session_id
BEGIN
  SELECT RAISE(ABORT, 'Matching Session successor link is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_stale_origin_immutable
BEFORE UPDATE OF stale_source_type,stale_source_id ON matching_sessions
WHEN OLD.status='STALE'
  OR (NEW.status<>'STALE' AND (NEW.stale_source_type IS NOT NULL OR NEW.stale_source_id IS NOT NULL))
  OR (NEW.status='STALE' AND OLD.status<>'ACTIVE')
BEGIN
  SELECT RAISE(ABORT, 'Matching Session stale source is set only once during ACTIVE to STALE transition');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_updated_at_monotonic
BEFORE UPDATE ON matching_sessions
WHEN NEW.updated_at<OLD.updated_at
BEGIN
  SELECT RAISE(ABORT, 'Matching Session updated_at cannot move backwards');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_no_delete
BEFORE DELETE ON matching_sessions
BEGIN
  SELECT RAISE(ABORT, 'Matching Session history cannot be deleted');
END;



-- CandidateProfile ownership is project-participant scoped. A profile is inert
-- until the authenticated account mapped to the participant explicitly confirms it.
CREATE TABLE IF NOT EXISTS candidate_profiles (
  candidate_profile_id BLOB NOT NULL CHECK(typeof(candidate_profile_id)='blob' AND length(candidate_profile_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  owner_user_id BLOB NOT NULL CHECK(typeof(owner_user_id)='blob' AND length(owner_user_id)=16),
  ownership_status TEXT COLLATE BINARY NOT NULL CHECK(ownership_status IN ('PENDING_CONFIRMATION','CONFIRMED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  ownership_confirmed_by_user_id BLOB CHECK(ownership_confirmed_by_user_id IS NULL OR (typeof(ownership_confirmed_by_user_id)='blob' AND length(ownership_confirmed_by_user_id)=16)),
  ownership_confirmed_at TEXT CHECK(ownership_confirmed_at IS NULL OR (length(ownership_confirmed_at)=27 AND ownership_confirmed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  PRIMARY KEY(candidate_profile_id),
  UNIQUE(project_id,project_participant_id),
  UNIQUE(project_id,candidate_profile_id),
  UNIQUE(project_id,candidate_profile_id,project_participant_id,owner_user_id),
  FOREIGN KEY(project_id,project_participant_id,owner_user_id)
    REFERENCES project_participants(project_id,project_participant_id,user_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(ownership_confirmed_by_user_id) REFERENCES users(user_id),
  CHECK(created_by_user_id=owner_user_id),
  CHECK((ownership_status='PENDING_CONFIRMATION'
         AND ownership_confirmed_by_user_id IS NULL AND ownership_confirmed_at IS NULL)
     OR (ownership_status='CONFIRMED'
         AND ownership_confirmed_by_user_id=owner_user_id AND ownership_confirmed_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS candidate_profile_ownership_confirmations (
  ownership_confirmation_id BLOB NOT NULL CHECK(typeof(ownership_confirmation_id)='blob' AND length(ownership_confirmation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  candidate_profile_id BLOB NOT NULL CHECK(typeof(candidate_profile_id)='blob' AND length(candidate_profile_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  owner_user_id BLOB NOT NULL CHECK(typeof(owner_user_id)='blob' AND length(owner_user_id)=16),
  confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
  confirmation_method TEXT COLLATE BINARY NOT NULL CHECK(confirmation_method='AUTHENTICATED_ACCOUNT_MATCH'),
  confirmed_at TEXT NOT NULL CHECK(length(confirmed_at)=27 AND confirmed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  PRIMARY KEY(ownership_confirmation_id),
  UNIQUE(candidate_profile_id),
  FOREIGN KEY(project_id,candidate_profile_id,project_participant_id,owner_user_id)
    REFERENCES candidate_profiles(project_id,candidate_profile_id,project_participant_id,owner_user_id),
  FOREIGN KEY(project_id,project_participant_id,owner_user_id)
    REFERENCES project_participants(project_id,project_participant_id,user_id),
  FOREIGN KEY(confirmed_by_user_id) REFERENCES users(user_id),
  CHECK(confirmed_by_user_id=owner_user_id)
);

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_insert_pending_owner_only
BEFORE INSERT ON candidate_profiles
WHEN NEW.ownership_status<>'PENDING_CONFIRMATION'
  OR NEW.created_by_user_id<>NEW.owner_user_id
  OR NOT EXISTS (
    SELECT 1 FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
     WHERE pp.project_id=NEW.project_id
       AND pp.project_participant_id=NEW.project_participant_id
       AND pp.user_id=NEW.owner_user_id
       AND pp.status='ACTIVE' AND pp.left_at IS NULL AND u.status='ACTIVE'
  )
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile must be created by its active participant owner');
END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_identity_immutable
BEFORE UPDATE OF candidate_profile_id,project_id,project_participant_id,owner_user_id,
                 created_by_user_id,created_at
ON candidate_profiles
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile identity and ownership anchor are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_ownership_transition
BEFORE UPDATE ON candidate_profiles
WHEN NOT (
  OLD.ownership_status='PENDING_CONFIRMATION'
  AND NEW.ownership_status='CONFIRMED'
  AND NEW.ownership_confirmed_by_user_id=OLD.owner_user_id
  AND NEW.ownership_confirmed_at IS NOT NULL
  AND EXISTS (
    SELECT 1 FROM candidate_profile_ownership_confirmations c
     WHERE c.project_id=OLD.project_id
       AND c.candidate_profile_id=OLD.candidate_profile_id
       AND c.project_participant_id=OLD.project_participant_id
       AND c.owner_user_id=OLD.owner_user_id
       AND c.confirmed_by_user_id=OLD.owner_user_id
       AND c.confirmed_at=NEW.ownership_confirmed_at
  )
)
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile ownership can only be confirmed once by its owner');
END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_no_delete
BEFORE DELETE ON candidate_profiles
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile ownership history cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_confirmation_insert_guard
BEFORE INSERT ON candidate_profile_ownership_confirmations
WHEN NEW.confirmed_by_user_id<>NEW.owner_user_id
  OR NOT EXISTS (
    SELECT 1 FROM candidate_profiles cp
      JOIN project_participants pp
        ON pp.project_id=cp.project_id
       AND pp.project_participant_id=cp.project_participant_id
       AND pp.user_id=cp.owner_user_id
      JOIN users u ON u.user_id=pp.user_id
     WHERE cp.project_id=NEW.project_id
       AND cp.candidate_profile_id=NEW.candidate_profile_id
       AND cp.project_participant_id=NEW.project_participant_id
       AND cp.owner_user_id=NEW.owner_user_id
       AND cp.ownership_status='PENDING_CONFIRMATION'
       AND pp.status='ACTIVE' AND pp.left_at IS NULL AND u.status='ACTIVE'
  )
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile ownership confirmation does not match an active owner');
END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_confirmation_no_update
BEFORE UPDATE ON candidate_profile_ownership_confirmations
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile ownership confirmation is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_confirmation_no_delete
BEFORE DELETE ON candidate_profile_ownership_confirmations
BEGIN
  SELECT RAISE(ABORT,'CandidateProfile ownership confirmation history cannot be deleted');
END;

CREATE TABLE IF NOT EXISTS contribution_input_profile_assignments (
  contribution_input_profile_assignment_id BLOB NOT NULL CHECK (contribution_input_profile_assignment_id IS NULL OR (typeof(contribution_input_profile_assignment_id)='blob' AND length(contribution_input_profile_assignment_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  project_process_profile_version_id BLOB NOT NULL CHECK (project_process_profile_version_id IS NULL OR (typeof(project_process_profile_version_id)='blob' AND length(project_process_profile_version_id)=16)),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  assigned_by_user_id BLOB NOT NULL CHECK (assigned_by_user_id IS NULL OR (typeof(assigned_by_user_id)='blob' AND length(assigned_by_user_id)=16)),
  reason TEXT NOT NULL,
  PRIMARY KEY (contribution_input_profile_assignment_id),
  UNIQUE (project_id, contribution_input_profile_assignment_id),
  FOREIGN KEY (project_id, contribution_input_id) REFERENCES contribution_inputs (project_id, contribution_input_id),
  FOREIGN KEY (project_id, project_process_profile_version_id) REFERENCES project_process_profile_versions (project_id, project_process_profile_version_id),
  FOREIGN KEY (assigned_by_user_id) REFERENCES users (user_id),
  CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_contribution_input_profile_assignment_current
  ON contribution_input_profile_assignments(project_id, contribution_input_id)
  WHERE valid_to IS NULL;

CREATE TRIGGER IF NOT EXISTS trg_project_process_profile_version_immutable_update
BEFORE UPDATE ON project_process_profile_versions
BEGIN
  SELECT RAISE(ABORT, 'ProjectProcessProfileVersion is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_project_process_profile_version_immutable_delete
BEFORE DELETE ON project_process_profile_versions
BEGIN
  SELECT RAISE(ABORT, 'ProjectProcessProfileVersion is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_contribution_input_profile_assignment_no_overlap_insert
BEFORE INSERT ON contribution_input_profile_assignments
WHEN EXISTS (
  SELECT 1 FROM contribution_input_profile_assignments existing
   WHERE existing.project_id=NEW.project_id
     AND existing.contribution_input_id=NEW.contribution_input_id
     AND COALESCE(existing.valid_to,'9999-12-31T23:59:59.999999Z') > NEW.valid_from
     AND COALESCE(NEW.valid_to,'9999-12-31T23:59:59.999999Z') > existing.valid_from
)
BEGIN
  SELECT RAISE(ABORT, 'ContributionInput profile assignment intervals cannot overlap');
END;

CREATE TABLE IF NOT EXISTS evidence (
  evidence_id BLOB NOT NULL CHECK (evidence_id IS NULL OR (typeof(evidence_id)='blob' AND length(evidence_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  owner_user_id BLOB NOT NULL CHECK (owner_user_id IS NULL OR (typeof(owner_user_id)='blob' AND length(owner_user_id)=16)),
  evidence_type TEXT COLLATE BINARY NOT NULL CHECK (evidence_type IS NULL OR length(evidence_type)<=64) CHECK (evidence_type IS NULL OR evidence_type NOT GLOB '*[^ -~]*'),
  storage_provider TEXT COLLATE BINARY NOT NULL CHECK (storage_provider IS NULL OR length(storage_provider)<=64) CHECK (storage_provider IS NULL OR storage_provider NOT GLOB '*[^ -~]*'),
  uri_or_storage_key TEXT NOT NULL,
  filename TEXT CHECK (filename IS NULL OR length(filename)<=255),
  mime_type TEXT COLLATE BINARY CHECK (mime_type IS NULL OR length(mime_type)<=127) CHECK (mime_type IS NULL OR mime_type NOT GLOB '*[^ -~]*'),
  size_bytes TEXT CHECK (size_bytes IS NULL OR (typeof(size_bytes)='text' AND length(size_bytes) BETWEEN 1 AND 20 AND size_bytes NOT GLOB '*[^0-9]*' AND (size_bytes='0' OR substr(size_bytes,1,1) BETWEEN '1' AND '9') AND (length(size_bytes)<20 OR size_bytes<='18446744073709551615'))),
  description TEXT,
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  checksum BLOB CHECK (checksum IS NULL OR (typeof(checksum)='blob' AND length(checksum)=32)),
  PRIMARY KEY (evidence_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (owner_user_id) REFERENCES users (user_id),
  UNIQUE (project_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS contribution_input_evidence (
  contribution_input_evidence_id BLOB NOT NULL CHECK (contribution_input_evidence_id IS NULL OR (typeof(contribution_input_evidence_id)='blob' AND length(contribution_input_evidence_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  evidence_id BLOB NOT NULL CHECK (evidence_id IS NULL OR (typeof(evidence_id)='blob' AND length(evidence_id)=16)),
  relation_description TEXT,
  PRIMARY KEY (contribution_input_evidence_id),
  UNIQUE (project_id, contribution_input_evidence_id),
  FOREIGN KEY (project_id, contribution_input_id) REFERENCES contribution_inputs (project_id, contribution_input_id),
  FOREIGN KEY (project_id, evidence_id) REFERENCES evidence (project_id, evidence_id),
  UNIQUE (contribution_input_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS measurement_evidence (
  measurement_evidence_id BLOB NOT NULL CHECK (measurement_evidence_id IS NULL OR (typeof(measurement_evidence_id)='blob' AND length(measurement_evidence_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  measurement_record_id BLOB NOT NULL CHECK (measurement_record_id IS NULL OR (typeof(measurement_record_id)='blob' AND length(measurement_record_id)=16)),
  evidence_id BLOB NOT NULL CHECK (evidence_id IS NULL OR (typeof(evidence_id)='blob' AND length(evidence_id)=16)),
  relation_description TEXT,
  PRIMARY KEY (measurement_evidence_id),
  UNIQUE (project_id, measurement_evidence_id),
  FOREIGN KEY (project_id, measurement_record_id) REFERENCES measurement_records (project_id, measurement_record_id),
  FOREIGN KEY (project_id, evidence_id) REFERENCES evidence (project_id, evidence_id),
  UNIQUE (measurement_record_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS governance_policies (
  governance_policy_id BLOB NOT NULL CHECK (governance_policy_id IS NULL OR (typeof(governance_policy_id)='blob' AND length(governance_policy_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  version_no INTEGER NOT NULL CHECK (version_no>0 AND version_no<=4294967295),
  status TEXT COLLATE BINARY NOT NULL CHECK (length(status)<=24) CHECK (status NOT GLOB '*[^ -~]*') CHECK (status IN ('DRAFT','APPROVED','PUBLISHED','REJECTED','WITHDRAWN')),
  valid_from TEXT CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  decision_rules TEXT NOT NULL CHECK (decision_rules IS NULL OR (json_valid(decision_rules) AND json_type(decision_rules)='object')),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  approved_by_decision_id BLOB CHECK (approved_by_decision_id IS NULL OR (typeof(approved_by_decision_id)='blob' AND length(approved_by_decision_id)=16)),
  PRIMARY KEY (governance_policy_id),
  UNIQUE (project_id, version_no),
  UNIQUE (project_id, governance_policy_id),
  UNIQUE (project_id, approved_by_decision_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  FOREIGN KEY (project_id, approved_by_decision_id) REFERENCES governance_decisions (project_id, governance_decision_id),
  CHECK (valid_from IS NOT NULL OR status='DRAFT'),
  CHECK (valid_to IS NULL OR (valid_from IS NOT NULL AND valid_to > valid_from))
);

CREATE TABLE IF NOT EXISTS voting_weight_assignments (
  voting_weight_assignment_id BLOB NOT NULL CHECK (voting_weight_assignment_id IS NULL OR (typeof(voting_weight_assignment_id)='blob' AND length(voting_weight_assignment_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  weight TEXT NOT NULL,
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  assigned_by_user_id BLOB NOT NULL CHECK (assigned_by_user_id IS NULL OR (typeof(assigned_by_user_id)='blob' AND length(assigned_by_user_id)=16)),
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  PRIMARY KEY (voting_weight_assignment_id),
  FOREIGN KEY (project_participant_id) REFERENCES project_participants (project_participant_id),
  FOREIGN KEY (assigned_by_user_id) REFERENCES users (user_id),
  CHECK (valid_to IS NULL OR valid_to > valid_from)
);

CREATE TABLE IF NOT EXISTS governance_decisions (
  governance_decision_id BLOB NOT NULL CHECK (governance_decision_id IS NULL OR (typeof(governance_decision_id)='blob' AND length(governance_decision_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  governance_policy_id BLOB NOT NULL CHECK (governance_policy_id IS NULL OR (typeof(governance_policy_id)='blob' AND length(governance_policy_id)=16)),
  decision_type TEXT COLLATE BINARY NOT NULL CHECK (decision_type IS NULL OR length(decision_type)<=64) CHECK (decision_type IS NULL OR decision_type NOT GLOB '*[^ -~]*'),
  subject TEXT NOT NULL CHECK (subject IS NULL OR length(subject)<=200),
  description TEXT,
  options TEXT NOT NULL CHECK (json_valid(options) AND CASE WHEN json_valid(options) THEN
      json_type(options)='object'
      AND json_type(options,'$.schema_version') IS 'integer'
      AND json_extract(options,'$.schema_version') IS 1
      AND json_type(options,'$.options') IS 'array'
      AND json_array_length(options,'$.options')>0
    ELSE 0 END
  ),
  current_round_no INTEGER NOT NULL DEFAULT 1 CHECK (current_round_no>=1 AND current_round_no<=10),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IN ('DRAFT','OPEN','CLOSED')) CHECK (length(status)<=32) CHECK (status NOT GLOB '*[^ -~]*'),
  opened_at TEXT CHECK (opened_at IS NULL OR (length(opened_at)=27 AND opened_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(opened_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(opened_at,1,19))=substr(opened_at,1,19))),
  voting_deadline TEXT CHECK (voting_deadline IS NULL OR (length(voting_deadline)=27 AND voting_deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(voting_deadline,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(voting_deadline,1,19))=substr(voting_deadline,1,19))),
  overall_voting_deadline TEXT CHECK (overall_voting_deadline IS NULL OR (length(overall_voting_deadline)=27 AND overall_voting_deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(overall_voting_deadline,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(overall_voting_deadline,1,19))=substr(overall_voting_deadline,1,19))),
  closed_at TEXT CHECK (closed_at IS NULL OR (length(closed_at)=27 AND closed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(closed_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(closed_at,1,19))=substr(closed_at,1,19))),
  result TEXT CHECK (result IS NULL OR (json_valid(result) AND CASE WHEN json_valid(result) THEN
      json_type(result)='object'
      AND json_type(result,'$.schema_version') IS 'integer'
      AND json_extract(result,'$.schema_version') IS 1
      AND (json_extract(result,'$.outcome') IS 'WINNER' OR json_extract(result,'$.outcome') IS 'NO_WINNER')
      AND (
        (json_extract(result,'$.outcome') IS 'WINNER'
          AND json_type(result,'$.option_key') IS 'text'
          AND length(json_extract(result,'$.option_key'))>0)
        OR
        (json_extract(result,'$.outcome') IS 'NO_WINNER'
          AND (json_type(result,'$.option_key') IS NULL OR json_type(result,'$.option_key')='null'))
      )
    ELSE 0 END)),
  close_reason TEXT,
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  closed_by_user_id BLOB CHECK (closed_by_user_id IS NULL OR (typeof(closed_by_user_id)='blob' AND length(closed_by_user_id)=16)),
  PRIMARY KEY (governance_decision_id),
  UNIQUE (project_id, governance_decision_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, governance_policy_id) REFERENCES governance_policies (project_id, governance_policy_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  FOREIGN KEY (closed_by_user_id) REFERENCES users (user_id),
  CHECK (opened_at IS NULL OR voting_deadline IS NULL OR voting_deadline > opened_at),
  CHECK (overall_voting_deadline IS NULL OR (opened_at IS NOT NULL AND overall_voting_deadline > opened_at)),
  CHECK (overall_voting_deadline IS NULL OR voting_deadline IS NULL OR voting_deadline <= overall_voting_deadline),
  CHECK (
    (status='DRAFT' AND opened_at IS NULL AND voting_deadline IS NULL
      AND overall_voting_deadline IS NULL AND closed_at IS NULL AND result IS NULL)
    OR
    (status='OPEN' AND opened_at IS NOT NULL AND voting_deadline IS NOT NULL
      AND overall_voting_deadline IS NOT NULL AND closed_at IS NULL AND result IS NULL)
    OR
    (status='CLOSED' AND opened_at IS NOT NULL AND voting_deadline IS NOT NULL
      AND overall_voting_deadline IS NOT NULL AND closed_at IS NOT NULL AND result IS NOT NULL)
  )
);

CREATE TABLE IF NOT EXISTS governance_decision_rounds (
  governance_decision_id BLOB NOT NULL CHECK (typeof(governance_decision_id)='blob' AND length(governance_decision_id)=16),
  round_no INTEGER NOT NULL CHECK (round_no>=1 AND round_no<=10),
  opened_at TEXT NOT NULL CHECK (opened_at IS NULL OR (length(opened_at)=27 AND opened_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(opened_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(opened_at,1,19))=substr(opened_at,1,19))),
  voting_deadline TEXT NOT NULL CHECK (voting_deadline IS NULL OR (length(voting_deadline)=27 AND voting_deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(voting_deadline,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(voting_deadline,1,19))=substr(voting_deadline,1,19)) AND voting_deadline>opened_at),
  closed_at TEXT CHECK (closed_at IS NULL OR (length(closed_at)=27 AND closed_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(closed_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(closed_at,1,19))=substr(closed_at,1,19)) AND closed_at>=opened_at),
  round_status TEXT COLLATE BINARY NOT NULL CHECK (round_status IN ('OPEN','CLOSED')) CHECK (length(round_status)<=16) CHECK (round_status NOT GLOB '*[^ -~]*'),
  PRIMARY KEY (governance_decision_id,round_no),
  FOREIGN KEY (governance_decision_id) REFERENCES governance_decisions (governance_decision_id),
  CHECK ((round_status='OPEN' AND closed_at IS NULL) OR (round_status='CLOSED' AND closed_at IS NOT NULL))
);

CREATE TRIGGER IF NOT EXISTS governance_decision_round_deadline_immutable
BEFORE UPDATE OF opened_at,voting_deadline ON governance_decision_rounds
BEGIN
  SELECT RAISE(ABORT,'decision round dates are immutable');
END;

CREATE TRIGGER IF NOT EXISTS governance_decision_round_lifecycle_guard
BEFORE UPDATE ON governance_decision_rounds
WHEN NOT (
  OLD.round_status='OPEN' AND NEW.round_status='CLOSED'
  AND NEW.governance_decision_id=OLD.governance_decision_id
  AND NEW.round_no=OLD.round_no
  AND NEW.opened_at=OLD.opened_at
  AND NEW.voting_deadline=OLD.voting_deadline
  AND OLD.closed_at IS NULL
  AND NEW.closed_at IS NOT NULL
  AND NEW.closed_at>=OLD.opened_at
)
BEGIN
  SELECT RAISE(ABORT,'decision round may only close once');
END;

CREATE UNIQUE INDEX IF NOT EXISTS ux_governance_decision_round_open
ON governance_decision_rounds (governance_decision_id)
WHERE round_status='OPEN';

CREATE TRIGGER IF NOT EXISTS governance_decision_round_no_delete
BEFORE DELETE ON governance_decision_rounds
BEGIN
  SELECT RAISE(ABORT,'decision round history is immutable');
END;

CREATE TABLE IF NOT EXISTS governance_electorate_entries (
  governance_electorate_entry_id BLOB NOT NULL CHECK (governance_electorate_entry_id IS NULL OR (typeof(governance_electorate_entry_id)='blob' AND length(governance_electorate_entry_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  governance_decision_id BLOB NOT NULL CHECK (governance_decision_id IS NULL OR (typeof(governance_decision_id)='blob' AND length(governance_decision_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  applied_weight TEXT NOT NULL,
  eligibility_status TEXT COLLATE BINARY NOT NULL CHECK (eligibility_status IN ('ELIGIBLE','NOT_ELIGIBLE')) CHECK (length(eligibility_status)<=24) CHECK (eligibility_status NOT GLOB '*[^ -~]*'),
  eligibility_reason TEXT NOT NULL,
  captured_at TEXT NOT NULL CHECK (captured_at IS NULL OR (length(captured_at)=27 AND captured_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(captured_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(captured_at,1,19))=substr(captured_at,1,19))),
  PRIMARY KEY (governance_electorate_entry_id),
  UNIQUE (project_id, governance_electorate_entry_id),
  UNIQUE (governance_decision_id, project_participant_id),
  FOREIGN KEY (project_id, governance_decision_id) REFERENCES governance_decisions (project_id, governance_decision_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id)
);

CREATE TABLE IF NOT EXISTS governance_votes (
  governance_vote_id BLOB NOT NULL CHECK (governance_vote_id IS NULL OR (typeof(governance_vote_id)='blob' AND length(governance_vote_id)=16)),
  governance_decision_id BLOB NOT NULL CHECK (governance_decision_id IS NULL OR (typeof(governance_decision_id)='blob' AND length(governance_decision_id)=16)),
  round_no INTEGER NOT NULL CHECK (round_no>=1 AND round_no<=4294967295),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  version_no INTEGER NOT NULL CHECK (version_no>0 AND version_no<=4294967295),
  valid_from TEXT NOT NULL CHECK (valid_from IS NULL OR (length(valid_from)=27 AND valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_from,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_from,1,19))=substr(valid_from,1,19))),
  valid_to TEXT CHECK (valid_to IS NULL OR (length(valid_to)=27 AND valid_to GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valid_to,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valid_to,1,19))=substr(valid_to,1,19))),
  vote_status TEXT COLLATE BINARY NOT NULL CHECK (vote_status IS NULL OR length(vote_status)<=16) CHECK (vote_status IS NULL OR vote_status NOT GLOB '*[^ -~]*'),
  vote_value TEXT COLLATE BINARY CHECK (vote_value IS NULL OR length(vote_value)<=128) CHECK (vote_value IS NULL OR vote_value NOT GLOB '*[^ -~]*'),
  applied_weight TEXT NOT NULL,
  comment TEXT,
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  PRIMARY KEY (governance_vote_id),
  UNIQUE (governance_decision_id, round_no, project_participant_id, version_no),
  FOREIGN KEY (governance_decision_id) REFERENCES governance_decisions (governance_decision_id),
  FOREIGN KEY (project_participant_id) REFERENCES project_participants (project_participant_id),
  FOREIGN KEY (governance_decision_id, project_participant_id) REFERENCES governance_electorate_entries (governance_decision_id, project_participant_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  CHECK (valid_to IS NULL OR valid_to > valid_from),
  CHECK (vote_status IN ('ACTIVE','WITHDRAWN')),
  CHECK ((vote_status='ACTIVE' AND vote_value IS NOT NULL) OR (vote_status='WITHDRAWN' AND vote_value IS NULL))
);

CREATE TABLE IF NOT EXISTS governance_random_draws (
  governance_random_draw_id BLOB NOT NULL CHECK (governance_random_draw_id IS NULL OR (typeof(governance_random_draw_id)='blob' AND length(governance_random_draw_id)=16)),
  governance_decision_id BLOB NOT NULL CHECK (governance_decision_id IS NULL OR (typeof(governance_decision_id)='blob' AND length(governance_decision_id)=16)),
  round_no INTEGER NOT NULL CHECK (round_no>=1 AND round_no<=4294967295),
  draw_purpose TEXT COLLATE BINARY NOT NULL CHECK (draw_purpose IN ('TIE_WINNER','ELIMINATE_OPTION')) CHECK (draw_purpose IS NULL OR draw_purpose NOT GLOB '*[^ -~]*') CHECK (draw_purpose IS NULL OR length(draw_purpose)<=32),
  candidates TEXT NOT NULL CHECK (json_valid(candidates) AND json_type(candidates)='array'),
  algorithm_id TEXT COLLATE BINARY NOT NULL CHECK (algorithm_id IS NULL OR length(algorithm_id)<=64) CHECK (algorithm_id IS NULL OR algorithm_id NOT GLOB '*[^ -~]*'),
  algorithm_version TEXT COLLATE BINARY NOT NULL CHECK (algorithm_version IS NULL OR length(algorithm_version)<=32) CHECK (algorithm_version IS NULL OR algorithm_version NOT GLOB '*[^ -~]*'),
  seed_commitment BLOB NOT NULL CHECK (typeof(seed_commitment)='blob' AND length(seed_commitment)=32),
  revealed_seed BLOB CHECK (revealed_seed IS NULL OR (typeof(revealed_seed)='blob' AND length(revealed_seed)<=128)),
  selected_candidate TEXT COLLATE BINARY NOT NULL CHECK (selected_candidate IS NULL OR length(selected_candidate)<=128) CHECK (selected_candidate IS NULL OR selected_candidate NOT GLOB '*[^ -~]*'),
  drawn_at TEXT NOT NULL CHECK (drawn_at IS NULL OR (length(drawn_at)=27 AND drawn_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(drawn_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(drawn_at,1,19))=substr(drawn_at,1,19))),
  PRIMARY KEY (governance_random_draw_id),
  UNIQUE (governance_decision_id, round_no),
  FOREIGN KEY (governance_decision_id) REFERENCES governance_decisions (governance_decision_id),
  CHECK (draw_purpose IN ('TIE_WINNER','ELIMINATE_OPTION')),
  CHECK (json_valid(candidates) AND json_type(candidates)='array')
);

CREATE TABLE IF NOT EXISTS verification_records (
  verification_record_id BLOB NOT NULL CHECK (verification_record_id IS NULL OR (typeof(verification_record_id)='blob' AND length(verification_record_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  result TEXT COLLATE BINARY NOT NULL CHECK (result IS NULL OR length(result)<=32) CHECK (result IS NULL OR result NOT GLOB '*[^ -~]*'),
  record_status TEXT COLLATE BINARY NOT NULL CHECK (record_status IS NULL OR length(record_status)<=16) CHECK (record_status IS NULL OR record_status NOT GLOB '*[^ -~]*'),
  verified_by_participant_id BLOB NOT NULL CHECK (verified_by_participant_id IS NULL OR (typeof(verified_by_participant_id)='blob' AND length(verified_by_participant_id)=16)),
  verified_by_user_id BLOB NOT NULL CHECK (verified_by_user_id IS NULL OR (typeof(verified_by_user_id)='blob' AND length(verified_by_user_id)=16)),
  verified_at TEXT NOT NULL CHECK (verified_at IS NULL OR (length(verified_at)=27 AND verified_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(verified_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(verified_at,1,19))=substr(verified_at,1,19))),
  comment TEXT,
  supersedes_verification_id BLOB CHECK (supersedes_verification_id IS NULL OR (typeof(supersedes_verification_id)='blob' AND length(supersedes_verification_id)=16)),
  PRIMARY KEY (verification_record_id),
  UNIQUE (contribution_input_id, verification_record_id),
  UNIQUE (supersedes_verification_id),
  FOREIGN KEY (contribution_input_id) REFERENCES contribution_inputs (contribution_input_id),
  FOREIGN KEY (contribution_input_id, supersedes_verification_id) REFERENCES verification_records (contribution_input_id, verification_record_id),
  FOREIGN KEY (verified_by_participant_id) REFERENCES project_participants (project_participant_id),
  FOREIGN KEY (verified_by_user_id) REFERENCES users (user_id),
  CHECK (result IN ('VERIFIED','NOT_VERIFIED','NEEDS_CLARIFICATION')),
  CHECK (record_status IN ('CURRENT','SUPERSEDED')),
  CHECK (supersedes_verification_id IS NULL OR supersedes_verification_id <> verification_record_id)
);

CREATE TABLE IF NOT EXISTS acceptances (
  acceptance_id BLOB NOT NULL CHECK (acceptance_id IS NULL OR (typeof(acceptance_id)='blob' AND length(acceptance_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  decision TEXT COLLATE BINARY NOT NULL CHECK (decision IS NULL OR length(decision)<=24) CHECK (decision IS NULL OR decision NOT GLOB '*[^ -~]*'),
  record_status TEXT COLLATE BINARY NOT NULL CHECK (record_status IS NULL OR length(record_status)<=16) CHECK (record_status IS NULL OR record_status NOT GLOB '*[^ -~]*'),
  decided_by_participant_id BLOB NOT NULL CHECK (decided_by_participant_id IS NULL OR (typeof(decided_by_participant_id)='blob' AND length(decided_by_participant_id)=16)),
  decided_by_user_id BLOB NOT NULL CHECK (decided_by_user_id IS NULL OR (typeof(decided_by_user_id)='blob' AND length(decided_by_user_id)=16)),
  decided_at TEXT NOT NULL CHECK (decided_at IS NULL OR (length(decided_at)=27 AND decided_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(decided_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(decided_at,1,19))=substr(decided_at,1,19))),
  comment TEXT,
  supersedes_acceptance_id BLOB CHECK (supersedes_acceptance_id IS NULL OR (typeof(supersedes_acceptance_id)='blob' AND length(supersedes_acceptance_id)=16)),
  parameters_json TEXT NOT NULL CHECK (parameters_json IS NULL OR (json_valid(parameters_json) AND json_type(parameters_json)='object')),
  PRIMARY KEY (acceptance_id),
  UNIQUE (contribution_input_id, acceptance_id),
  UNIQUE (supersedes_acceptance_id),
  FOREIGN KEY (contribution_input_id) REFERENCES contribution_inputs (contribution_input_id),
  FOREIGN KEY (contribution_input_id, supersedes_acceptance_id) REFERENCES acceptances (contribution_input_id, acceptance_id),
  FOREIGN KEY (decided_by_participant_id) REFERENCES project_participants (project_participant_id),
  FOREIGN KEY (decided_by_user_id) REFERENCES users (user_id),
  CHECK (record_status IN ('CURRENT','SUPERSEDED')),
  CHECK (supersedes_acceptance_id IS NULL OR supersedes_acceptance_id <> acceptance_id)
);

CREATE TABLE IF NOT EXISTS contributions (
  contribution_id BLOB NOT NULL CHECK (contribution_id IS NULL OR (typeof(contribution_id)='blob' AND length(contribution_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  contribution_type_id BLOB NOT NULL CHECK (contribution_type_id IS NULL OR (typeof(contribution_type_id)='blob' AND length(contribution_type_id)=16)),
  recognized_at TEXT NOT NULL CHECK (recognized_at IS NULL OR (length(recognized_at)=27 AND recognized_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(recognized_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(recognized_at,1,19))=substr(recognized_at,1,19))),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=16) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  supersedes_contribution_id BLOB CHECK (supersedes_contribution_id IS NULL OR (typeof(supersedes_contribution_id)='blob' AND length(supersedes_contribution_id)=16)),
  PRIMARY KEY (contribution_id),
  UNIQUE (project_id, contribution_id),
  UNIQUE (project_id, project_participant_id, contribution_type_id, contribution_id),
  UNIQUE (supersedes_contribution_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (contribution_type_id) REFERENCES contribution_types (contribution_type_id),
  FOREIGN KEY (project_id, project_participant_id, contribution_type_id, supersedes_contribution_id) REFERENCES contributions (project_id, project_participant_id, contribution_type_id, contribution_id),
  CHECK (status IN ('ACTIVE','SUPERSEDED','WITHDRAWN')),
  CHECK (supersedes_contribution_id IS NULL OR supersedes_contribution_id <> contribution_id)
);

CREATE TABLE IF NOT EXISTS contribution_sources (
  contribution_source_id BLOB NOT NULL CHECK (contribution_source_id IS NULL OR (typeof(contribution_source_id)='blob' AND length(contribution_source_id)=16)),
  contribution_id BLOB NOT NULL CHECK (contribution_id IS NULL OR (typeof(contribution_id)='blob' AND length(contribution_id)=16)),
  contribution_input_id BLOB NOT NULL CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  contribution_input_value_id BLOB CHECK (contribution_input_value_id IS NULL OR (typeof(contribution_input_value_id)='blob' AND length(contribution_input_value_id)=16)),
  allocated_value TEXT,
  unit TEXT COLLATE BINARY CHECK (unit IS NULL OR length(unit)<=64) CHECK (unit IS NULL OR unit NOT GLOB '*[^ -~]*'),
  source_role TEXT COLLATE BINARY NOT NULL CHECK (source_role IS NULL OR length(source_role)<=64) CHECK (source_role IS NULL OR source_role NOT GLOB '*[^ -~]*'),
  shared_result_allocation_line_id BLOB CHECK (shared_result_allocation_line_id IS NULL OR (typeof(shared_result_allocation_line_id)='blob' AND length(shared_result_allocation_line_id)=16)),
  PRIMARY KEY (contribution_source_id),
  FOREIGN KEY (contribution_id) REFERENCES contributions (contribution_id),
  FOREIGN KEY (contribution_input_id) REFERENCES contribution_inputs (contribution_input_id),
  FOREIGN KEY (contribution_input_id, contribution_input_value_id) REFERENCES contribution_input_values (contribution_input_id, contribution_input_value_id),
  FOREIGN KEY (contribution_input_id, shared_result_allocation_line_id) REFERENCES shared_result_allocation_lines (contribution_input_id, shared_result_allocation_line_id),
  CHECK ((contribution_input_value_id IS NULL AND allocated_value IS NULL AND unit IS NULL) OR (contribution_input_value_id IS NOT NULL AND allocated_value IS NOT NULL AND unit IS NOT NULL)),
  CHECK (shared_result_allocation_line_id IS NULL OR contribution_input_value_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS contribution_valuations (
  contribution_valuation_id BLOB NOT NULL CHECK (contribution_valuation_id IS NULL OR (typeof(contribution_valuation_id)='blob' AND length(contribution_valuation_id)=16)),
  contribution_id BLOB NOT NULL CHECK (contribution_id IS NULL OR (typeof(contribution_id)='blob' AND length(contribution_id)=16)),
  amount TEXT NOT NULL,
  currency_or_unit TEXT COLLATE BINARY NOT NULL CHECK (currency_or_unit IS NULL OR length(currency_or_unit)<=64) CHECK (currency_or_unit IS NULL OR currency_or_unit NOT GLOB '*[^ -~]*'),
  valuation_basis TEXT NOT NULL CHECK (valuation_basis IS NULL OR length(valuation_basis)<=64),
  valued_at TEXT NOT NULL CHECK (valued_at IS NULL OR (length(valued_at)=27 AND valued_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(valued_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(valued_at,1,19))=substr(valued_at,1,19))),
  agreement_version_id BLOB CHECK (agreement_version_id IS NULL OR (typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16)),
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=16) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  supersedes_valuation_id BLOB CHECK (supersedes_valuation_id IS NULL OR (typeof(supersedes_valuation_id)='blob' AND length(supersedes_valuation_id)=16)),
  PRIMARY KEY (contribution_valuation_id),
  UNIQUE (supersedes_valuation_id),
  FOREIGN KEY (contribution_id) REFERENCES contributions (contribution_id),
  FOREIGN KEY (agreement_version_id) REFERENCES agreement_versions (agreement_version_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  FOREIGN KEY (supersedes_valuation_id) REFERENCES contribution_valuations (contribution_valuation_id),
  CHECK (status IN ('ACTIVE','SUPERSEDED','WITHDRAWN')),
  CHECK (supersedes_valuation_id IS NULL OR supersedes_valuation_id <> contribution_valuation_id)
);

CREATE TABLE IF NOT EXISTS balance_types (
  balance_type_id BLOB NOT NULL CHECK (balance_type_id IS NULL OR (typeof(balance_type_id)='blob' AND length(balance_type_id)=16)),
  code TEXT COLLATE BINARY NOT NULL CHECK (code IS NULL OR length(code)<=64) CHECK (code IS NULL OR code NOT GLOB '*[^ -~]*'),
  name TEXT NOT NULL CHECK (name IS NULL OR length(name)<=200),
  description TEXT,
  status TEXT COLLATE BINARY NOT NULL CHECK (status IS NULL OR length(status)<=16) CHECK (status IS NULL OR status NOT GLOB '*[^ -~]*'),
  PRIMARY KEY (balance_type_id),
  UNIQUE (code)
);

CREATE TABLE IF NOT EXISTS contribution_ledger_entries (
  ledger_entry_id BLOB NOT NULL CHECK (ledger_entry_id IS NULL OR (typeof(ledger_entry_id)='blob' AND length(ledger_entry_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  project_participant_id BLOB NOT NULL CHECK (project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  contribution_id BLOB CHECK (contribution_id IS NULL OR (typeof(contribution_id)='blob' AND length(contribution_id)=16)),
  entry_type TEXT COLLATE BINARY NOT NULL CHECK (entry_type IS NULL OR length(entry_type)<=32) CHECK (entry_type IS NULL OR entry_type NOT GLOB '*[^ -~]*'),
  balance_type_id BLOB NOT NULL CHECK (balance_type_id IS NULL OR (typeof(balance_type_id)='blob' AND length(balance_type_id)=16)),
  quantity TEXT,
  unit TEXT COLLATE BINARY CHECK (unit IS NULL OR length(unit)<=64) CHECK (unit IS NULL OR unit NOT GLOB '*[^ -~]*'),
  amount TEXT,
  currency TEXT COLLATE BINARY CHECK (currency IS NULL OR (length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]')) CHECK (currency IS NULL OR currency NOT GLOB '*[^ -~]*') CHECK (currency IS NULL OR length(currency)<=3),
  occurred_at TEXT NOT NULL CHECK (occurred_at IS NULL OR (length(occurred_at)=27 AND occurred_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(occurred_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(occurred_at,1,19))=substr(occurred_at,1,19))),
  recorded_at TEXT NOT NULL CHECK (recorded_at IS NULL OR (length(recorded_at)=27 AND recorded_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(recorded_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(recorded_at,1,19))=substr(recorded_at,1,19))),
  source_reference TEXT NOT NULL CHECK (source_reference IS NULL OR length(source_reference)<=255),
  reason TEXT,
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  PRIMARY KEY (ledger_entry_id),
  UNIQUE (project_id, ledger_entry_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, project_participant_id) REFERENCES project_participants (project_id, project_participant_id),
  FOREIGN KEY (project_id, contribution_id) REFERENCES contributions (project_id, contribution_id),
  FOREIGN KEY (balance_type_id) REFERENCES balance_types (balance_type_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  CHECK ((quantity IS NOT NULL AND unit IS NOT NULL AND amount IS NULL AND currency IS NULL) OR (quantity IS NULL AND unit IS NULL AND amount IS NOT NULL AND currency IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS contribution_ledger_corrections (
  ledger_correction_id BLOB NOT NULL CHECK (ledger_correction_id IS NULL OR (typeof(ledger_correction_id)='blob' AND length(ledger_correction_id)=16)),
  project_id BLOB NOT NULL CHECK (project_id IS NULL OR (typeof(project_id)='blob' AND length(project_id)=16)),
  source_entry_id BLOB NOT NULL CHECK (source_entry_id IS NULL OR (typeof(source_entry_id)='blob' AND length(source_entry_id)=16)),
  reversal_entry_id BLOB NOT NULL CHECK (reversal_entry_id IS NULL OR (typeof(reversal_entry_id)='blob' AND length(reversal_entry_id)=16)),
  replacement_entry_id BLOB CHECK (replacement_entry_id IS NULL OR (typeof(replacement_entry_id)='blob' AND length(replacement_entry_id)=16)),
  reason TEXT NOT NULL,
  created_by_user_id BLOB NOT NULL CHECK (created_by_user_id IS NULL OR (typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16)),
  created_at TEXT NOT NULL CHECK (created_at IS NULL OR (length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19))),
  PRIMARY KEY (ledger_correction_id),
  FOREIGN KEY (project_id) REFERENCES projects (project_id),
  FOREIGN KEY (project_id, source_entry_id) REFERENCES contribution_ledger_entries (project_id, ledger_entry_id),
  FOREIGN KEY (project_id, reversal_entry_id) REFERENCES contribution_ledger_entries (project_id, ledger_entry_id),
  FOREIGN KEY (project_id, replacement_entry_id) REFERENCES contribution_ledger_entries (project_id, ledger_entry_id),
  FOREIGN KEY (created_by_user_id) REFERENCES users (user_id),
  UNIQUE (source_entry_id),
  UNIQUE (reversal_entry_id),
  UNIQUE (replacement_entry_id),
  CHECK (source_entry_id <> reversal_entry_id),
  CHECK (replacement_entry_id IS NULL OR (replacement_entry_id <> source_entry_id AND replacement_entry_id <> reversal_entry_id))
);

CREATE TABLE IF NOT EXISTS review_lock_registry (
  review_lock_id BLOB NOT NULL CHECK (typeof(review_lock_id)='blob' AND length(review_lock_id)=16),
  work_log_correction_id BLOB NOT NULL CHECK (typeof(work_log_correction_id)='blob' AND length(work_log_correction_id)=16),
  resource_type TEXT COLLATE BINARY NOT NULL CHECK (resource_type IN ('CONTRIBUTION_INPUT','WORK_LOG','MEASUREMENT_RECORD','VERIFICATION_RECORD','ACCEPTANCE','CONTRIBUTION','CONTRIBUTION_VALUATION','LEDGER_ENTRY')) CHECK (resource_type IS NULL OR resource_type NOT GLOB '*[^ -~]*') CHECK (resource_type IS NULL OR length(resource_type)<=48),
  resource_id BLOB NOT NULL CHECK (typeof(resource_id)='blob' AND length(resource_id)=16),
  contribution_input_id BLOB CHECK (contribution_input_id IS NULL OR (typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16)),
  work_log_id BLOB CHECK (work_log_id IS NULL OR (typeof(work_log_id)='blob' AND length(work_log_id)=16)),
  measurement_record_id BLOB CHECK (measurement_record_id IS NULL OR (typeof(measurement_record_id)='blob' AND length(measurement_record_id)=16)),
  verification_record_id BLOB CHECK (verification_record_id IS NULL OR (typeof(verification_record_id)='blob' AND length(verification_record_id)=16)),
  acceptance_id BLOB CHECK (acceptance_id IS NULL OR (typeof(acceptance_id)='blob' AND length(acceptance_id)=16)),
  contribution_id BLOB CHECK (contribution_id IS NULL OR (typeof(contribution_id)='blob' AND length(contribution_id)=16)),
  contribution_valuation_id BLOB CHECK (contribution_valuation_id IS NULL OR (typeof(contribution_valuation_id)='blob' AND length(contribution_valuation_id)=16)),
  ledger_entry_id BLOB CHECK (ledger_entry_id IS NULL OR (typeof(ledger_entry_id)='blob' AND length(ledger_entry_id)=16)),
  acquired_at TEXT NOT NULL CHECK (acquired_at IS NULL OR (length(acquired_at)=27 AND acquired_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(acquired_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(acquired_at,1,19))=substr(acquired_at,1,19))),
  released_at TEXT CHECK (released_at IS NULL OR (length(released_at)=27 AND released_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(released_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(released_at,1,19))=substr(released_at,1,19))),
  PRIMARY KEY (review_lock_id),
  CHECK (
    (resource_type='CONTRIBUTION_INPUT' AND contribution_input_id=resource_id AND work_log_id IS NULL AND measurement_record_id IS NULL AND verification_record_id IS NULL AND acceptance_id IS NULL AND contribution_id IS NULL AND contribution_valuation_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='WORK_LOG' AND work_log_id=resource_id AND contribution_input_id IS NULL AND measurement_record_id IS NULL AND verification_record_id IS NULL AND acceptance_id IS NULL AND contribution_id IS NULL AND contribution_valuation_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='MEASUREMENT_RECORD' AND measurement_record_id=resource_id AND contribution_input_id IS NULL AND work_log_id IS NULL AND verification_record_id IS NULL AND acceptance_id IS NULL AND contribution_id IS NULL AND contribution_valuation_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='VERIFICATION_RECORD' AND verification_record_id=resource_id AND contribution_input_id IS NULL AND work_log_id IS NULL AND measurement_record_id IS NULL AND acceptance_id IS NULL AND contribution_id IS NULL AND contribution_valuation_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='ACCEPTANCE' AND acceptance_id=resource_id AND contribution_input_id IS NULL AND work_log_id IS NULL AND measurement_record_id IS NULL AND verification_record_id IS NULL AND contribution_id IS NULL AND contribution_valuation_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='CONTRIBUTION' AND contribution_id=resource_id AND contribution_input_id IS NULL AND work_log_id IS NULL AND measurement_record_id IS NULL AND verification_record_id IS NULL AND acceptance_id IS NULL AND contribution_valuation_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='CONTRIBUTION_VALUATION' AND contribution_valuation_id=resource_id AND contribution_input_id IS NULL AND work_log_id IS NULL AND measurement_record_id IS NULL AND verification_record_id IS NULL AND acceptance_id IS NULL AND contribution_id IS NULL AND ledger_entry_id IS NULL) OR
    (resource_type='LEDGER_ENTRY' AND ledger_entry_id=resource_id AND contribution_input_id IS NULL AND work_log_id IS NULL AND measurement_record_id IS NULL AND verification_record_id IS NULL AND acceptance_id IS NULL AND contribution_id IS NULL AND contribution_valuation_id IS NULL)
  ),
  FOREIGN KEY (work_log_correction_id) REFERENCES work_log_corrections (work_log_correction_id),
  FOREIGN KEY (contribution_input_id) REFERENCES contribution_inputs (contribution_input_id),
  FOREIGN KEY (work_log_id) REFERENCES work_logs (work_log_id),
  FOREIGN KEY (measurement_record_id) REFERENCES measurement_records (measurement_record_id),
  FOREIGN KEY (verification_record_id) REFERENCES verification_records (verification_record_id),
  FOREIGN KEY (acceptance_id) REFERENCES acceptances (acceptance_id),
  FOREIGN KEY (contribution_id) REFERENCES contributions (contribution_id),
  FOREIGN KEY (contribution_valuation_id) REFERENCES contribution_valuations (contribution_valuation_id),
  FOREIGN KEY (ledger_entry_id) REFERENCES contribution_ledger_entries (ledger_entry_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_review_lock_active_resource ON review_lock_registry (resource_type, resource_id) WHERE released_at IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_governance_vote_current ON governance_votes (governance_decision_id, round_no, project_participant_id) WHERE valid_to IS NULL;


-- Historical result payloads are immutable. Only the documented lifecycle
-- status transition is permitted; new content is represented by a successor row.
CREATE TRIGGER IF NOT EXISTS trg_verification_records_status_only
BEFORE UPDATE ON verification_records
WHEN NOT (
  OLD.record_status='CURRENT' AND NEW.record_status='SUPERSEDED'
  AND NEW.verification_record_id IS OLD.verification_record_id
  AND NEW.contribution_input_id IS OLD.contribution_input_id
  AND NEW.result IS OLD.result
  AND NEW.verified_by_participant_id IS OLD.verified_by_participant_id
  AND NEW.verified_by_user_id IS OLD.verified_by_user_id
  AND NEW.verified_at IS OLD.verified_at
  AND NEW.comment IS OLD.comment
  AND NEW.supersedes_verification_id IS OLD.supersedes_verification_id
)
BEGIN
  SELECT RAISE(ABORT,'VerificationRecord payload is immutable; only CURRENT to SUPERSEDED is allowed');
END;
CREATE TRIGGER IF NOT EXISTS trg_verification_records_no_delete
BEFORE DELETE ON verification_records
BEGIN
  SELECT RAISE(ABORT,'VerificationRecord history cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS trg_acceptances_status_only
BEFORE UPDATE ON acceptances
WHEN NOT (
  OLD.record_status='CURRENT' AND NEW.record_status='SUPERSEDED'
  AND NEW.acceptance_id IS OLD.acceptance_id
  AND NEW.contribution_input_id IS OLD.contribution_input_id
  AND NEW.decision IS OLD.decision
  AND NEW.decided_by_participant_id IS OLD.decided_by_participant_id
  AND NEW.decided_by_user_id IS OLD.decided_by_user_id
  AND NEW.decided_at IS OLD.decided_at
  AND NEW.comment IS OLD.comment
  AND NEW.supersedes_acceptance_id IS OLD.supersedes_acceptance_id
  AND NEW.parameters_json IS OLD.parameters_json
)
BEGIN
  SELECT RAISE(ABORT,'Acceptance payload is immutable; only CURRENT to SUPERSEDED is allowed');
END;
CREATE TRIGGER IF NOT EXISTS trg_acceptances_no_delete
BEFORE DELETE ON acceptances
BEGIN
  SELECT RAISE(ABORT,'Acceptance history cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS trg_contributions_status_only
BEFORE UPDATE ON contributions
WHEN NOT (
  OLD.status='ACTIVE' AND NEW.status IN ('SUPERSEDED','WITHDRAWN')
  AND NEW.contribution_id IS OLD.contribution_id
  AND NEW.project_id IS OLD.project_id
  AND NEW.project_participant_id IS OLD.project_participant_id
  AND NEW.contribution_type_id IS OLD.contribution_type_id
  AND NEW.recognized_at IS OLD.recognized_at
  AND NEW.created_at IS OLD.created_at
  AND NEW.supersedes_contribution_id IS OLD.supersedes_contribution_id
)
BEGIN
  SELECT RAISE(ABORT,'Contribution payload is immutable; only ACTIVE to SUPERSEDED/WITHDRAWN is allowed');
END;
CREATE TRIGGER IF NOT EXISTS trg_contributions_no_delete
BEFORE DELETE ON contributions
BEGIN
  SELECT RAISE(ABORT,'Contribution history cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS trg_contribution_valuations_status_only
BEFORE UPDATE ON contribution_valuations
WHEN NOT (
  OLD.status='ACTIVE' AND NEW.status IN ('SUPERSEDED','WITHDRAWN')
  AND NEW.contribution_valuation_id IS OLD.contribution_valuation_id
  AND NEW.contribution_id IS OLD.contribution_id
  AND NEW.amount IS OLD.amount
  AND NEW.currency_or_unit IS OLD.currency_or_unit
  AND NEW.valuation_basis IS OLD.valuation_basis
  AND NEW.valued_at IS OLD.valued_at
  AND NEW.agreement_version_id IS OLD.agreement_version_id
  AND NEW.created_by_user_id IS OLD.created_by_user_id
  AND NEW.supersedes_valuation_id IS OLD.supersedes_valuation_id
)
BEGIN
  SELECT RAISE(ABORT,'ContributionValuation payload is immutable; only ACTIVE to SUPERSEDED/WITHDRAWN is allowed');
END;
CREATE TRIGGER IF NOT EXISTS trg_contribution_valuations_no_delete
BEFORE DELETE ON contribution_valuations
BEGIN
  SELECT RAISE(ABORT,'ContributionValuation history cannot be deleted');
END;

-- Secondary access-path indexes transcribed from current MySQL Physical Table specifications.
-- These improve representative lookups; they do not prove MySQL query-plan quality.
CREATE INDEX IF NOT EXISTS ix_workspace_members_user_id_workspace_id ON workspace_members (user_id, workspace_id);
CREATE INDEX IF NOT EXISTS ix_workspace_role_assignments_workspace_member_id_valid_from ON workspace_role_assignments (workspace_member_id, valid_from);
CREATE INDEX IF NOT EXISTS ix_workspace_role_assignments_workspace_role_id_valid_from ON workspace_role_assignments (workspace_role_id, valid_from);
CREATE INDEX IF NOT EXISTS ix_workspace_role_assignments_assigned_by_user_id ON workspace_role_assignments (assigned_by_user_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_participants_project_user ON project_participants (project_id, user_id);
CREATE INDEX IF NOT EXISTS ix_project_participants_user_id_project_id ON project_participants (user_id, project_id);
CREATE INDEX IF NOT EXISTS ix_contribution_inputs_project_id_submitted_at ON contribution_inputs (project_id, submitted_at);
CREATE INDEX IF NOT EXISTS ix_contribution_inputs_project_participant_id_occurred_at ON contribution_inputs (project_participant_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_contribution_inputs_agreement_contribution_rule_id ON contribution_inputs (agreement_contribution_rule_id);
CREATE INDEX IF NOT EXISTS ix_contribution_inputs_contribution_type_id_status ON contribution_inputs (contribution_type_id, status);
CREATE INDEX IF NOT EXISTS ix_evidence_project_id_created_at ON evidence (project_id, created_at);
CREATE INDEX IF NOT EXISTS ix_evidence_owner_user_id_created_at ON evidence (owner_user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_evidence_evidence_type_created_at ON evidence (evidence_type, created_at);
CREATE INDEX IF NOT EXISTS ix_work_logs_project_participant_id_started_at ON work_logs (project_participant_id, started_at);
CREATE INDEX IF NOT EXISTS ix_work_logs_contribution_input_id ON work_logs (contribution_input_id);
CREATE INDEX IF NOT EXISTS ix_work_logs_work_item_id ON work_logs (work_item_id);
CREATE INDEX IF NOT EXISTS ix_work_logs_created_by_user_id_created_at ON work_logs (created_by_user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_work_logs_status_created_at ON work_logs (status, created_at);
CREATE INDEX IF NOT EXISTS ix_work_log_revisions_work_log_id_changed_at ON work_log_revisions (work_log_id, changed_at);
CREATE INDEX IF NOT EXISTS ix_work_log_revisions_changed_by_user_id_changed_at ON work_log_revisions (changed_by_user_id, changed_at);
CREATE INDEX IF NOT EXISTS ix_work_log_measurements_measurement_record_id_work_log_id ON work_log_measurements (measurement_record_id, work_log_id);
CREATE INDEX IF NOT EXISTS ix_work_log_corrections_downstream_review_status_corrected_at ON work_log_corrections (downstream_review_status, corrected_at);
CREATE INDEX IF NOT EXISTS ix_work_log_correction_review_items_work_log_correction_id_stage_code_decision ON work_log_correction_review_items (work_log_correction_id, stage_code, decision);
-- At most one current fact may exist for an input; history remains append-only.
CREATE UNIQUE INDEX IF NOT EXISTS ux_verification_records_one_current_per_input
  ON verification_records (contribution_input_id) WHERE record_status='CURRENT';
CREATE UNIQUE INDEX IF NOT EXISTS ux_measurement_records_one_current_per_input
  ON measurement_records (contribution_input_id) WHERE status='CURRENT';
CREATE INDEX IF NOT EXISTS ix_verification_records_contribution_input_id_verified_at ON verification_records (contribution_input_id, verified_at);
CREATE INDEX IF NOT EXISTS ix_verification_records_verified_by_participant_id_verified_at ON verification_records (verified_by_participant_id, verified_at);
CREATE INDEX IF NOT EXISTS ix_contributions_project_id_project_participant_id_recognized_at ON contributions (project_id, project_participant_id, recognized_at);
CREATE INDEX IF NOT EXISTS ix_contributions_project_id_contribution_type_id_status ON contributions (project_id, contribution_type_id, status);
CREATE INDEX IF NOT EXISTS ix_contribution_sources_contribution_id ON contribution_sources (contribution_id);
CREATE INDEX IF NOT EXISTS ix_contribution_sources_contribution_input_id ON contribution_sources (contribution_input_id);
CREATE INDEX IF NOT EXISTS ix_contribution_valuations_contribution_id_status_valued_at ON contribution_valuations (contribution_id, status, valued_at);
CREATE INDEX IF NOT EXISTS ix_contribution_valuations_agreement_version_id ON contribution_valuations (agreement_version_id);
CREATE INDEX IF NOT EXISTS ix_contribution_ledger_entries_project_id_project_participant_id_occurred_at ON contribution_ledger_entries (project_id, project_participant_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_contribution_ledger_entries_contribution_id_occurred_at ON contribution_ledger_entries (contribution_id, occurred_at);
CREATE INDEX IF NOT EXISTS ix_contribution_ledger_entries_project_id_entry_type_occurred_at ON contribution_ledger_entries (project_id, entry_type, occurred_at);
CREATE INDEX IF NOT EXISTS ix_contribution_ledger_entries_source_reference ON contribution_ledger_entries (source_reference);
CREATE INDEX IF NOT EXISTS ix_contribution_ledger_corrections_project_id_created_at ON contribution_ledger_corrections (project_id, created_at);
CREATE INDEX IF NOT EXISTS ix_governance_policies_project_id_status_valid_from ON governance_policies (project_id, status, valid_from);
CREATE INDEX IF NOT EXISTS ix_governance_decisions_project_id_status_voting_deadline ON governance_decisions (project_id, status, voting_deadline);
CREATE INDEX IF NOT EXISTS ix_governance_decisions_governance_policy_id ON governance_decisions (governance_policy_id);
CREATE INDEX IF NOT EXISTS ix_governance_decisions_created_by_user_id_opened_at ON governance_decisions (created_by_user_id, opened_at);
CREATE INDEX IF NOT EXISTS ix_governance_electorate_entries_governance_decision_id_eligibility_status ON governance_electorate_entries (governance_decision_id, eligibility_status);
CREATE INDEX IF NOT EXISTS ix_governance_electorate_entries_project_participant_id ON governance_electorate_entries (project_participant_id);

CREATE UNIQUE INDEX IF NOT EXISTS ux_contribution_input_profile_assignment_current ON contribution_input_profile_assignments (contribution_input_id) WHERE valid_to IS NULL;


-- Append-only / immutable records explicitly required by the physical model.
-- State-bearing entities with permitted lifecycle transitions are intentionally
-- excluded (for example GovernanceVote, MeasurementRecord and WorkLogCorrection).
CREATE TRIGGER IF NOT EXISTS trg_governance_policy_transition_guard
BEFORE UPDATE ON governance_policies
WHEN
  (OLD.status='DRAFT' AND NEW.status NOT IN ('DRAFT','APPROVED','REJECTED','WITHDRAWN'))
  OR (OLD.status='DRAFT' AND NEW.status='APPROVED'
      AND (NEW.valid_from IS NULL OR NEW.approved_by_decision_id IS NULL))
  OR (OLD.status='APPROVED' AND NEW.status='PUBLISHED'
      AND (OLD.valid_from IS NULL OR OLD.approved_by_decision_id IS NULL))
  OR (OLD.status='APPROVED' AND NEW.status NOT IN ('APPROVED','PUBLISHED'))
  OR (OLD.status IN ('PUBLISHED','REJECTED','WITHDRAWN') AND NEW.status<>OLD.status)
BEGIN
  SELECT RAISE(ABORT, 'invalid governance policy status transition');
END;

-- GovernancePolicy lifecycle: draft can be prepared freely; approval and publication are
-- explicit command transitions. Published policy content is immutable; valid_to may
-- be set once to close the prior interval when a successor is published.
CREATE TRIGGER IF NOT EXISTS trg_governance_decision_lifecycle_guard
BEFORE UPDATE ON governance_decisions
WHEN
  (NEW.status<>OLD.status AND NOT (
    (OLD.status='DRAFT' AND NEW.status='OPEN')
    OR (OLD.status='OPEN' AND NEW.status='CLOSED')
  ))
  OR (OLD.opened_at IS NOT NULL AND NEW.opened_at IS NOT OLD.opened_at)
  OR (OLD.overall_voting_deadline IS NOT NULL AND NEW.overall_voting_deadline IS NOT OLD.overall_voting_deadline)
  OR (OLD.voting_deadline IS NOT NULL AND NEW.voting_deadline IS NOT OLD.voting_deadline
      AND NOT (OLD.status='OPEN' AND NEW.status='OPEN'
        AND NEW.current_round_no=OLD.current_round_no+1
        AND NEW.voting_deadline>OLD.voting_deadline
        AND NEW.voting_deadline<=OLD.overall_voting_deadline))
  OR (NEW.current_round_no<>OLD.current_round_no
      AND NOT (OLD.status='OPEN' AND NEW.status='OPEN'
        AND NEW.current_round_no=OLD.current_round_no+1
        AND NEW.voting_deadline>OLD.voting_deadline
        AND NEW.voting_deadline<=OLD.overall_voting_deadline))
  OR (OLD.status='CLOSED' AND (
    NEW.closed_at IS NOT OLD.closed_at OR NEW.result IS NOT OLD.result
    OR NEW.close_reason IS NOT OLD.close_reason
    OR NEW.closed_by_user_id IS NOT OLD.closed_by_user_id
  ))
BEGIN
  SELECT RAISE(ABORT, 'governance decision lifecycle fields are immutable or transition is invalid');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_decision_options_guard_insert
BEFORE INSERT ON governance_decisions
BEGIN
  SELECT CASE WHEN EXISTS (
    SELECT 1 FROM json_each(NEW.options,'$.options') AS item
    WHERE CASE WHEN item.type='object' THEN
      json_type(item.value,'$.key') IS NOT 'text'
      OR length(json_extract(item.value,'$.key'))=0
      OR json_type(item.value,'$.label') IS NOT 'text'
      OR length(json_extract(item.value,'$.label'))=0
    ELSE 1 END
  ) THEN RAISE(ABORT, 'governance decision options require non-empty key and label') END;
  SELECT CASE WHEN (
    SELECT COUNT(*) FROM json_each(NEW.options,'$.options')
  ) <> (
    SELECT COUNT(DISTINCT json_extract(value,'$.key'))
    FROM json_each(NEW.options,'$.options')
  ) THEN RAISE(ABORT, 'governance decision option keys must be unique') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_decision_options_guard_update
BEFORE UPDATE OF options ON governance_decisions
BEGIN
  SELECT RAISE(ABORT, 'governance decision original options are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_policy_approved_immutable
BEFORE UPDATE ON governance_policies
WHEN OLD.status IN ('APPROVED','PUBLISHED','REJECTED','WITHDRAWN')
 AND NOT (
   OLD.status='APPROVED' AND NEW.status='PUBLISHED'
   AND NEW.governance_policy_id=OLD.governance_policy_id
   AND NEW.project_id=OLD.project_id AND NEW.version_no=OLD.version_no
   AND NEW.valid_from=OLD.valid_from AND NEW.valid_to IS OLD.valid_to
   AND NEW.decision_rules=OLD.decision_rules AND NEW.created_at=OLD.created_at
   AND NEW.created_by_user_id=OLD.created_by_user_id
   AND NEW.approved_by_decision_id=OLD.approved_by_decision_id
 )
 AND NOT (
   OLD.status='PUBLISHED' AND NEW.status='PUBLISHED'
   AND NEW.governance_policy_id=OLD.governance_policy_id
   AND NEW.project_id=OLD.project_id AND NEW.version_no=OLD.version_no
   AND NEW.valid_from=OLD.valid_from
   AND NEW.valid_to IS NOT NULL AND OLD.valid_to IS NULL
   AND NEW.valid_to>OLD.valid_from
   AND NEW.decision_rules=OLD.decision_rules AND NEW.created_at=OLD.created_at
   AND NEW.created_by_user_id=OLD.created_by_user_id
   AND NEW.approved_by_decision_id=OLD.approved_by_decision_id
 )
BEGIN
  SELECT RAISE(ABORT, 'governance policy approved/published content is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_policy_terminal_delete
BEFORE DELETE ON governance_policies
WHEN OLD.status<>'DRAFT'
BEGIN
  SELECT RAISE(ABORT, 'governance policy cannot be deleted after draft');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update
BEFORE UPDATE ON audit_events
BEGIN
  SELECT RAISE(ABORT, 'audit_events is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete
BEFORE DELETE ON audit_events
BEGIN
  SELECT RAISE(ABORT, 'audit_events is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_ledger_entries_no_update
BEFORE UPDATE ON contribution_ledger_entries
BEGIN
  SELECT RAISE(ABORT, 'contribution_ledger_entries is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_ledger_entries_no_delete
BEFORE DELETE ON contribution_ledger_entries
BEGIN
  SELECT RAISE(ABORT, 'contribution_ledger_entries is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_work_log_revisions_no_update
BEFORE UPDATE ON work_log_revisions
BEGIN
  SELECT RAISE(ABORT, 'work_log_revisions is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_work_log_revisions_no_delete
BEFORE DELETE ON work_log_revisions
BEGIN
  SELECT RAISE(ABORT, 'work_log_revisions is append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_random_draws_no_update
BEFORE UPDATE ON governance_random_draws
BEGIN
  SELECT RAISE(ABORT, 'governance_random_draws is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_random_draws_no_delete
BEFORE DELETE ON governance_random_draws
BEGIN
  SELECT RAISE(ABORT, 'governance_random_draws is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_electorate_entries_no_update
BEFORE UPDATE ON governance_electorate_entries
BEGIN
  SELECT RAISE(ABORT, 'governance_electorate_entries snapshot is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_governance_electorate_entries_no_delete
BEFORE DELETE ON governance_electorate_entries
BEGIN
  SELECT RAISE(ABORT, 'governance_electorate_entries snapshot is immutable');
END;



-- Canonical contract economics: project income, obligations and repayments.
-- Decimal values remain canonical TEXT; application/domain code performs exact
-- Decimal arithmetic and SQLite constraints guard shape, scope and lifecycle.
CREATE TABLE IF NOT EXISTS project_income_events (
  income_event_id BLOB NOT NULL CHECK(typeof(income_event_id)='blob' AND length(income_event_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  income_amount TEXT NOT NULL CHECK(length(income_amount) BETWEEN 1 AND 40 AND CAST(income_amount AS NUMERIC)>=0),
  eligible_expenses TEXT NOT NULL CHECK(length(eligible_expenses) BETWEEN 1 AND 40 AND CAST(eligible_expenses AS NUMERIC)>=0),
  occurred_at TEXT NOT NULL,
  source_reference TEXT NOT NULL CHECK(length(trim(source_reference)) BETWEEN 1 AND 200),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  PRIMARY KEY(income_event_id),
  UNIQUE(project_id,currency,income_event_id),
  UNIQUE(project_id,source_reference),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS compensation_obligations (
  obligation_id BLOB NOT NULL CHECK(typeof(obligation_id)='blob' AND length(obligation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  executor_participant_id BLOB NOT NULL CHECK(typeof(executor_participant_id)='blob' AND length(executor_participant_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  principal TEXT NOT NULL CHECK(length(principal) BETWEEN 1 AND 40 AND CAST(principal AS NUMERIC)>0),
  paid TEXT NOT NULL DEFAULT '0.00' CHECK(length(paid) BETWEEN 1 AND 40 AND CAST(paid AS NUMERIC)>=0 AND CAST(paid AS NUMERIC)<=CAST(principal AS NUMERIC)),
  created_at TEXT NOT NULL DEFAULT '1970-01-01T00:00:00.000000Z',
  PRIMARY KEY(obligation_id),
  UNIQUE(project_id,currency,obligation_id),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(project_id,executor_participant_id) REFERENCES project_participants(project_id,project_participant_id)
);

CREATE TABLE IF NOT EXISTS repayment_policies (
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  principal TEXT NOT NULL CHECK(length(principal) BETWEEN 1 AND 40 AND CAST(principal AS NUMERIC)>0),
  configured_by_user_id BLOB NOT NULL CHECK(typeof(configured_by_user_id)='blob' AND length(configured_by_user_id)=16),
  configured_at TEXT NOT NULL,
  PRIMARY KEY(agreement_version_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(configured_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS project_repayment_policy_versions (
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  policy_version INTEGER NOT NULL CHECK(policy_version>0),
  allocation_rate TEXT NOT NULL CHECK(length(allocation_rate) BETWEEN 1 AND 16 AND CAST(allocation_rate AS NUMERIC)>=0 AND CAST(allocation_rate AS NUMERIC)<=1),
  configured_by_user_id BLOB NOT NULL CHECK(typeof(configured_by_user_id)='blob' AND length(configured_by_user_id)=16),
  configured_at TEXT NOT NULL,
  PRIMARY KEY(project_id,currency,policy_version),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(configured_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS income_event_repayment_policy_snapshots (
  income_event_id BLOB NOT NULL CHECK(typeof(income_event_id)='blob' AND length(income_event_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  policy_version INTEGER NOT NULL CHECK(policy_version>0),
  allocation_rate TEXT NOT NULL CHECK(length(allocation_rate) BETWEEN 1 AND 16 AND CAST(allocation_rate AS NUMERIC)>=0 AND CAST(allocation_rate AS NUMERIC)<=1),
  PRIMARY KEY(income_event_id),
  FOREIGN KEY(project_id,currency,income_event_id)
    REFERENCES project_income_events(project_id,currency,income_event_id),
  FOREIGN KEY(project_id,currency,policy_version)
    REFERENCES project_repayment_policy_versions(project_id,currency,policy_version)
);
CREATE TRIGGER IF NOT EXISTS trg_project_repayment_policy_versions_no_update
BEFORE UPDATE ON project_repayment_policy_versions
BEGIN SELECT RAISE(ABORT,'project repayment policy history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_repayment_policy_versions_no_delete
BEFORE DELETE ON project_repayment_policy_versions
BEGIN SELECT RAISE(ABORT,'project repayment policy history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_income_event_repayment_policy_snapshot_no_update
BEFORE UPDATE ON income_event_repayment_policy_snapshots
BEGIN SELECT RAISE(ABORT,'income event repayment policy snapshot is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_income_event_repayment_policy_snapshot_no_delete
BEFORE DELETE ON income_event_repayment_policy_snapshots
BEGIN SELECT RAISE(ABORT,'income event repayment policy snapshot is immutable'); END;

CREATE TABLE IF NOT EXISTS repayment_allocations (
  allocation_id BLOB NOT NULL CHECK(typeof(allocation_id)='blob' AND length(allocation_id)=16),
  income_event_id BLOB NOT NULL CHECK(typeof(income_event_id)='blob' AND length(income_event_id)=16),
  obligation_id BLOB NOT NULL CHECK(typeof(obligation_id)='blob' AND length(obligation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  PRIMARY KEY(allocation_id),
  UNIQUE(income_event_id,obligation_id),
  UNIQUE(allocation_id,obligation_id,currency),
  FOREIGN KEY(project_id,currency,income_event_id)
    REFERENCES project_income_events(project_id,currency,income_event_id),
  FOREIGN KEY(project_id,currency,obligation_id)
    REFERENCES compensation_obligations(project_id,currency,obligation_id)
);

CREATE TABLE IF NOT EXISTS settlements (
  settlement_id BLOB NOT NULL CHECK(typeof(settlement_id)='blob' AND length(settlement_id)=16),
  allocation_id BLOB NOT NULL UNIQUE CHECK(typeof(allocation_id)='blob' AND length(allocation_id)=16),
  obligation_id BLOB NOT NULL CHECK(typeof(obligation_id)='blob' AND length(obligation_id)=16),
  currency TEXT NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  status TEXT NOT NULL CHECK(status IN ('PENDING','PAID','CANCELLED')),
  PRIMARY KEY(settlement_id),
  FOREIGN KEY(allocation_id,obligation_id,currency)
    REFERENCES repayment_allocations(allocation_id,obligation_id,currency)
);

CREATE TABLE IF NOT EXISTS settlement_confirmations (
  settlement_id BLOB NOT NULL CHECK(typeof(settlement_id)='blob' AND length(settlement_id)=16),
  party_role TEXT NOT NULL CHECK(party_role IN ('FOUNDER','EXECUTOR')),
  confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
  confirmed_at TEXT NOT NULL,
  PRIMARY KEY(settlement_id,party_role),
  FOREIGN KEY(settlement_id) REFERENCES settlements(settlement_id),
  FOREIGN KEY(confirmed_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS settlement_cancellations (
  settlement_id BLOB NOT NULL CHECK(typeof(settlement_id)='blob' AND length(settlement_id)=16),
  cancelled_by_user_id BLOB NOT NULL CHECK(typeof(cancelled_by_user_id)='blob' AND length(cancelled_by_user_id)=16),
  cancelled_at TEXT NOT NULL CHECK(length(cancelled_at)=27),
  reason TEXT NOT NULL CHECK(length(trim(reason)) BETWEEN 1 AND 2000),
  PRIMARY KEY(settlement_id),
  FOREIGN KEY(settlement_id) REFERENCES settlements(settlement_id),
  FOREIGN KEY(cancelled_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS agreement_version_confirmations (
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  agreement_party_id BLOB NOT NULL CHECK(typeof(agreement_party_id)='blob' AND length(agreement_party_id)=16),
  party_role TEXT NOT NULL CHECK(party_role IN ('FOUNDER','EXECUTOR')),
  raw_text_hash BLOB NOT NULL CHECK(typeof(raw_text_hash)='blob' AND length(raw_text_hash)=32),
  parameterized_text_hash BLOB NOT NULL CHECK(typeof(parameterized_text_hash)='blob' AND length(parameterized_text_hash)=32),
  confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
  confirmed_at TEXT NOT NULL,
  PRIMARY KEY(agreement_version_id,agreement_party_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(agreement_party_id) REFERENCES agreement_parties(agreement_party_id),
  FOREIGN KEY(confirmed_by_user_id) REFERENCES users(user_id)
);

-- Explicit re-consent for legacy confirmations whose old hash covered only text.
-- The original row remains immutable; the new row records acceptance of the full
-- structured economic/accounting snapshot after the SQLite application upgrade.
CREATE TABLE IF NOT EXISTS agreement_version_reconfirmations (
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  agreement_party_id BLOB NOT NULL CHECK(typeof(agreement_party_id)='blob' AND length(agreement_party_id)=16),
  party_role TEXT NOT NULL CHECK(party_role IN ('FOUNDER','EXECUTOR')),
  raw_text_hash BLOB NOT NULL CHECK(typeof(raw_text_hash)='blob' AND length(raw_text_hash)=32),
  parameterized_text_hash BLOB NOT NULL CHECK(typeof(parameterized_text_hash)='blob' AND length(parameterized_text_hash)=32),
  confirmed_by_user_id BLOB NOT NULL CHECK(typeof(confirmed_by_user_id)='blob' AND length(confirmed_by_user_id)=16),
  confirmed_at TEXT NOT NULL,
  PRIMARY KEY(agreement_version_id,agreement_party_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(agreement_party_id) REFERENCES agreement_parties(agreement_party_id),
  FOREIGN KEY(confirmed_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS work_item_agreements (
  work_item_id BLOB NOT NULL CHECK(typeof(work_item_id)='blob' AND length(work_item_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  PRIMARY KEY(work_item_id),
  FOREIGN KEY(work_item_id) REFERENCES work_items(work_item_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id)
);

CREATE TABLE IF NOT EXISTS obligation_sources (
  obligation_id BLOB NOT NULL CHECK(typeof(obligation_id)='blob' AND length(obligation_id)=16),
  contribution_input_id BLOB NOT NULL CHECK(typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  PRIMARY KEY(obligation_id,contribution_input_id),
  UNIQUE(contribution_input_id),
  FOREIGN KEY(obligation_id) REFERENCES compensation_obligations(obligation_id),
  FOREIGN KEY(contribution_input_id) REFERENCES contribution_inputs(contribution_input_id)
);

CREATE INDEX IF NOT EXISTS ix_income_events_project_time
  ON project_income_events(project_id,occurred_at,income_event_id);
CREATE INDEX IF NOT EXISTS ix_obligations_project_agreement
  ON compensation_obligations(project_id,agreement_version_id);
CREATE INDEX IF NOT EXISTS ix_obligations_project_fifo
  ON compensation_obligations(project_id,currency,created_at,obligation_id);
CREATE INDEX IF NOT EXISTS ix_allocations_obligation
  ON repayment_allocations(obligation_id,allocation_id);
CREATE INDEX IF NOT EXISTS ix_settlements_obligation_status
  ON settlements(obligation_id,status,settlement_id);

CREATE TRIGGER IF NOT EXISTS trg_compensation_obligation_created_at_immutable
BEFORE UPDATE OF created_at ON compensation_obligations
WHEN NEW.created_at<>OLD.created_at
BEGIN
  SELECT RAISE(ABORT,'CompensationObligation creation timestamp is immutable');
END;

-- The AgreementVersion principal is the current total Agreement ceiling, not a
-- separate allowance per version. Existing obligations under every version
-- consume the newest published Agreement total; supersession never deletes them.
CREATE TRIGGER IF NOT EXISTS trg_compensation_obligation_agreement_principal_cap
BEFORE INSERT ON compensation_obligations
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM repayment_policies p
    WHERE p.agreement_version_id=NEW.agreement_version_id
      AND p.currency=NEW.currency
  ) THEN RAISE(ABORT,'CompensationObligation requires matching AgreementVersion principal terms') END;
  SELECT CASE WHEN (CASE WHEN instr(NEW.principal,'.')=0
    THEN CAST(NEW.principal AS INTEGER)*100
    ELSE CAST(substr(NEW.principal,1,instr(NEW.principal,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(NEW.principal,instr(NEW.principal,'.')+1)||'00',1,2) AS INTEGER) END) +
    COALESCE((
      SELECT SUM((CASE WHEN instr(o.principal,'.')=0
    THEN CAST(o.principal AS INTEGER)*100
    ELSE CAST(substr(o.principal,1,instr(o.principal,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(o.principal,instr(o.principal,'.')+1)||'00',1,2) AS INTEGER) END))
      FROM compensation_obligations o
      JOIN agreement_versions ov ON ov.agreement_version_id=o.agreement_version_id
      WHERE ov.agreement_id=(
        SELECT agreement_id FROM agreement_versions
        WHERE agreement_version_id=NEW.agreement_version_id
      )
      AND o.project_id=NEW.project_id AND o.currency=NEW.currency
    ),0) >
    (
      SELECT (CASE WHEN instr(p.principal,'.')=0
    THEN CAST(p.principal AS INTEGER)*100
    ELSE CAST(substr(p.principal,1,instr(p.principal,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(p.principal,instr(p.principal,'.')+1)||'00',1,2) AS INTEGER) END)
      FROM repayment_policies p
      JOIN agreement_versions v ON v.agreement_version_id=p.agreement_version_id
      WHERE v.agreement_id=(
        SELECT agreement_id FROM agreement_versions
        WHERE agreement_version_id=NEW.agreement_version_id
      )
        AND v.status='PUBLISHED'
        AND p.currency=NEW.currency
      ORDER BY v.version_no DESC
      LIMIT 1
    )
    THEN RAISE(ABORT,'aggregate obligation principal exceeds current Agreement principal') END;
END;

-- A repayment allocation must fit the unreserved outstanding principal.
CREATE TRIGGER IF NOT EXISTS trg_repayment_allocation_principal_cap
BEFORE INSERT ON repayment_allocations
BEGIN
  SELECT CASE WHEN NEW.amount IS NULL OR CAST(NEW.amount AS NUMERIC) <= 0
    THEN RAISE(ABORT,'repayment allocation must be positive') END;
  SELECT CASE WHEN (CASE WHEN instr(NEW.amount,'.')=0
    THEN CAST(NEW.amount AS INTEGER)*100
    ELSE CAST(substr(NEW.amount,1,instr(NEW.amount,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(NEW.amount,instr(NEW.amount,'.')+1)||'00',1,2) AS INTEGER) END) >
    (SELECT (CASE WHEN instr(o.principal,'.')=0
    THEN CAST(o.principal AS INTEGER)*100
    ELSE CAST(substr(o.principal,1,instr(o.principal,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(o.principal,instr(o.principal,'.')+1)||'00',1,2) AS INTEGER) END)-(CASE WHEN instr(o.paid,'.')=0
    THEN CAST(o.paid AS INTEGER)*100
    ELSE CAST(substr(o.paid,1,instr(o.paid,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(o.paid,instr(o.paid,'.')+1)||'00',1,2) AS INTEGER) END)
       - COALESCE((SELECT SUM((CASE WHEN instr(a.amount,'.')=0
    THEN CAST(a.amount AS INTEGER)*100
    ELSE CAST(substr(a.amount,1,instr(a.amount,'.')-1) AS INTEGER)*100
      + CAST(substr(substr(a.amount,instr(a.amount,'.')+1)||'00',1,2) AS INTEGER) END))
                     FROM repayment_allocations a
                     LEFT JOIN settlements s ON s.allocation_id=a.allocation_id
                    WHERE a.obligation_id=o.obligation_id
                      AND (s.settlement_id IS NULL OR s.status='PENDING')),0)
       FROM compensation_obligations o WHERE o.obligation_id=NEW.obligation_id)
    THEN RAISE(ABORT,'repayment allocation exceeds unreserved outstanding principal') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_settlement_amount_within_allocation
BEFORE INSERT ON settlements
BEGIN
  SELECT CASE WHEN CAST(NEW.amount AS NUMERIC) >
    (SELECT CAST(a.amount AS NUMERIC) FROM repayment_allocations a
      WHERE a.allocation_id=NEW.allocation_id AND a.obligation_id=NEW.obligation_id)
    THEN RAISE(ABORT,'settlement exceeds its repayment allocation') END;
  SELECT CASE WHEN NEW.status<>'PENDING'
    THEN RAISE(ABORT,'settlement must start pending') END;
END;

-- A party may confirm only when its identity is the matching Agreement party.
CREATE TRIGGER IF NOT EXISTS trg_settlement_confirmation_party
BEFORE INSERT ON settlement_confirmations
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1
      FROM settlements s
      JOIN compensation_obligations o ON o.obligation_id=s.obligation_id
      JOIN agreement_versions av ON av.agreement_version_id=o.agreement_version_id
      JOIN agreements ag ON ag.agreement_id=av.agreement_id
      JOIN agreement_parties ap ON ap.agreement_id=ag.agreement_id
      JOIN project_participants pp
        ON pp.project_id=ag.project_id
       AND pp.project_participant_id=ap.project_participant_id
        AND pp.status='ACTIVE' AND pp.left_at IS NULL
     WHERE s.settlement_id=NEW.settlement_id
       AND s.status='PENDING'
       AND ap.party_role=NEW.party_role
       AND pp.user_id=NEW.confirmed_by_user_id
  ) THEN RAISE(ABORT,'settlement confirmation actor is not the matching agreement party') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_settlement_paid_requires_bilateral_confirmation
BEFORE UPDATE OF status ON settlements
WHEN NEW.status='PAID' AND OLD.status='PENDING'
BEGIN
  SELECT CASE WHEN (
    SELECT COUNT(*) FROM settlement_confirmations c
     WHERE c.settlement_id=NEW.settlement_id
       AND c.party_role IN ('FOUNDER','EXECUTOR')
  )<>2 THEN RAISE(ABORT,'settlement requires both party confirmations') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_settlement_cancel_requires_founder
BEFORE INSERT ON settlement_cancellations
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM settlements s
      JOIN compensation_obligations o ON o.obligation_id=s.obligation_id
      JOIN agreement_versions av ON av.agreement_version_id=o.agreement_version_id
      JOIN agreement_parties ap ON ap.agreement_id=av.agreement_id AND ap.party_role='FOUNDER'
      JOIN project_participants pp ON pp.project_id=o.project_id
        AND pp.project_participant_id=ap.project_participant_id
     WHERE s.settlement_id=NEW.settlement_id
       AND s.status='PENDING' AND pp.user_id=NEW.cancelled_by_user_id
  ) THEN RAISE(ABORT,'only the matching Founder may cancel a pending settlement') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_settlement_status_one_way
BEFORE UPDATE OF status ON settlements
WHEN NOT (OLD.status='PENDING' AND NEW.status IN ('PAID','CANCELLED'))
BEGIN SELECT RAISE(ABORT,'settlement terminal status is immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_settlement_cancel_requires_record
BEFORE UPDATE OF status ON settlements
WHEN NEW.status='CANCELLED'
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM settlement_cancellations c WHERE c.settlement_id=NEW.settlement_id
  ) THEN RAISE(ABORT,'cancelled settlement requires an audit record') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_settlement_cancellations_no_update
BEFORE UPDATE ON settlement_cancellations
BEGIN SELECT RAISE(ABORT,'settlement cancellation records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_settlement_cancellations_no_delete
BEFORE DELETE ON settlement_cancellations
BEGIN SELECT RAISE(ABORT,'settlement cancellation records are append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_income_events_no_update
BEFORE UPDATE ON project_income_events BEGIN
  SELECT RAISE(ABORT,'project income events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_income_events_no_delete
BEFORE DELETE ON project_income_events BEGIN
  SELECT RAISE(ABORT,'project income events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_repayment_allocations_no_update
BEFORE UPDATE ON repayment_allocations BEGIN
  SELECT RAISE(ABORT,'repayment allocations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_repayment_allocations_no_delete
BEFORE DELETE ON repayment_allocations BEGIN
  SELECT RAISE(ABORT,'repayment allocations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_settlement_confirmations_no_update
BEFORE UPDATE ON settlement_confirmations BEGIN
  SELECT RAISE(ABORT,'settlement confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_settlement_confirmations_no_delete
BEFORE DELETE ON settlement_confirmations BEGIN
  SELECT RAISE(ABORT,'settlement confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_agreement_version_confirmations_no_update
BEFORE UPDATE ON agreement_version_confirmations BEGIN
  SELECT RAISE(ABORT,'agreement version confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_agreement_version_confirmations_no_delete
BEFORE DELETE ON agreement_version_confirmations BEGIN
  SELECT RAISE(ABORT,'agreement version confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_agreement_version_reconfirmations_no_update
BEFORE UPDATE ON agreement_version_reconfirmations BEGIN
  SELECT RAISE(ABORT,'agreement version re-confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_agreement_version_reconfirmations_no_delete
BEFORE DELETE ON agreement_version_reconfirmations BEGIN
  SELECT RAISE(ABORT,'agreement version re-confirmations are append-only');
END;
CREATE TRIGGER IF NOT EXISTS trg_agreement_version_reconfirmation_party
BEFORE INSERT ON agreement_version_reconfirmations
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM agreement_versions av
      JOIN agreement_parties ap ON ap.agreement_id=av.agreement_id
      JOIN project_participants pp ON pp.project_participant_id=ap.project_participant_id
     WHERE av.agreement_version_id=NEW.agreement_version_id
       AND ap.agreement_party_id=NEW.agreement_party_id
       AND ap.party_role=NEW.party_role
       AND pp.user_id=NEW.confirmed_by_user_id
  ) THEN RAISE(ABORT,'agreement re-consent actor is not the matching agreement party') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_repayment_policies_no_update
BEFORE UPDATE ON repayment_policies BEGIN
  SELECT RAISE(ABORT,'repayment policy is immutable; create a new agreement version');
END;
CREATE TRIGGER IF NOT EXISTS trg_repayment_policies_no_delete
BEFORE DELETE ON repayment_policies BEGIN
  SELECT RAISE(ABORT,'repayment policy is immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_agreement_version_confirmation_party
BEFORE INSERT ON agreement_version_confirmations
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM agreement_versions av
      JOIN agreement_parties ap ON ap.agreement_id=av.agreement_id
      JOIN project_participants pp ON pp.project_participant_id=ap.project_participant_id
     WHERE av.agreement_version_id=NEW.agreement_version_id
       AND ap.agreement_party_id=NEW.agreement_party_id
       AND ap.party_role=NEW.party_role
       AND pp.user_id=NEW.confirmed_by_user_id
  ) THEN RAISE(ABORT,'agreement confirmation actor is not the matching agreement party') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_work_item_agreement_project
BEFORE INSERT ON work_item_agreements
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM work_items wi
      JOIN agreements ag ON ag.project_id=wi.project_id
      JOIN agreement_versions av ON av.agreement_id=ag.agreement_id
     WHERE wi.work_item_id=NEW.work_item_id
       AND av.agreement_version_id=NEW.agreement_version_id
  ) THEN RAISE(ABORT,'WorkItem and AgreementVersion must belong to the same project') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_obligation_agreement_project
BEFORE INSERT ON compensation_obligations
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM agreement_versions av
      JOIN agreements ag ON ag.agreement_id=av.agreement_id
     WHERE av.agreement_version_id=NEW.agreement_version_id
       AND ag.project_id=NEW.project_id
  ) THEN RAISE(ABORT,'obligation AgreementVersion must belong to its project') END;
END;

-- Project onboarding and Agreement execution handoff lifecycle (SQLite CI scope).
CREATE TABLE IF NOT EXISTS project_candidates (
  candidate_id BLOB NOT NULL CHECK(typeof(candidate_id)='blob' AND length(candidate_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  display_label TEXT NOT NULL CHECK(length(trim(display_label)) BETWEEN 1 AND 200),
  contact_reference TEXT,
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('OPEN','LINKED','WITHDRAWN','REJECTED')),
  linked_user_id BLOB CHECK(linked_user_id IS NULL OR (typeof(linked_user_id)='blob' AND length(linked_user_id)=16)),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL,
  linked_at TEXT,
  PRIMARY KEY(candidate_id),
  UNIQUE(project_id,candidate_id),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(linked_user_id) REFERENCES users(user_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  CHECK((status IN ('LINKED','WITHDRAWN') AND linked_user_id IS NOT NULL AND linked_at IS NOT NULL)
     OR (status IN ('OPEN','REJECTED') AND linked_user_id IS NULL AND linked_at IS NULL))
);

CREATE TABLE IF NOT EXISTS onboarding_cases (
  onboarding_case_id BLOB NOT NULL CHECK(typeof(onboarding_case_id)='blob' AND length(onboarding_case_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  candidate_id BLOB NOT NULL CHECK(typeof(candidate_id)='blob' AND length(candidate_id)=16),
  agreement_id BLOB CHECK(agreement_id IS NULL OR (typeof(agreement_id)='blob' AND length(agreement_id)=16)),
  current_version_id BLOB CHECK(current_version_id IS NULL OR (typeof(current_version_id)='blob' AND length(current_version_id)=16)),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('OPEN','NEGOTIATING','TERMS_READY','AWAITING_ACCEPTANCE','ACTIVATION_READY','ACTIVATED','REJECTED','WITHDRAWN','EXPIRED','CANCELLED','TERMINATION_PENDING','TERMINATED','CLOSED')),
  expires_at TEXT CHECK(expires_at IS NULL OR (length(expires_at)=27 AND expires_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  initiated_by_user_id BLOB NOT NULL CHECK(typeof(initiated_by_user_id)='blob' AND length(initiated_by_user_id)=16),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  terminal_reason TEXT,
  PRIMARY KEY(onboarding_case_id),
  UNIQUE(project_id,onboarding_case_id),
  FOREIGN KEY(project_id,candidate_id) REFERENCES project_candidates(project_id,candidate_id),
  FOREIGN KEY(project_id,agreement_id) REFERENCES agreements(project_id,agreement_id),
  FOREIGN KEY(agreement_id,current_version_id) REFERENCES agreement_versions(agreement_id,agreement_version_id),
  FOREIGN KEY(initiated_by_user_id) REFERENCES users(user_id),
  CHECK(current_version_id IS NULL OR agreement_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS onboarding_case_events (
  onboarding_case_event_id BLOB NOT NULL CHECK(typeof(onboarding_case_event_id)='blob' AND length(onboarding_case_event_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  onboarding_case_id BLOB NOT NULL CHECK(typeof(onboarding_case_id)='blob' AND length(onboarding_case_id)=16),
  from_status TEXT,
  to_status TEXT NOT NULL,
  event_type TEXT COLLATE BINARY NOT NULL,
  actor_user_id BLOB NOT NULL CHECK(typeof(actor_user_id)='blob' AND length(actor_user_id)=16),
  occurred_at TEXT NOT NULL,
  reason TEXT,
  payload_json TEXT CHECK(payload_json IS NULL OR (json_valid(payload_json) AND json_type(payload_json)='object')),
  PRIMARY KEY(onboarding_case_event_id),
  FOREIGN KEY(project_id,onboarding_case_id) REFERENCES onboarding_cases(project_id,onboarding_case_id),
  FOREIGN KEY(actor_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS execution_handoffs (
  execution_handoff_id BLOB NOT NULL CHECK(typeof(execution_handoff_id)='blob' AND length(execution_handoff_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  onboarding_case_id BLOB NOT NULL CHECK(typeof(onboarding_case_id)='blob' AND length(onboarding_case_id)=16),
  agreement_id BLOB NOT NULL CHECK(typeof(agreement_id)='blob' AND length(agreement_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('READY','ACCEPTED','CANCELLED')),
  created_at TEXT NOT NULL,
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  PRIMARY KEY(execution_handoff_id),
  UNIQUE(agreement_version_id),
  FOREIGN KEY(project_id,onboarding_case_id) REFERENCES onboarding_cases(project_id,onboarding_case_id),
  FOREIGN KEY(project_id,agreement_id) REFERENCES agreements(project_id,agreement_id),
  FOREIGN KEY(agreement_id,agreement_version_id) REFERENCES agreement_versions(agreement_id,agreement_version_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id)
);

CREATE TRIGGER IF NOT EXISTS trg_onboarding_case_events_no_update
BEFORE UPDATE ON onboarding_case_events BEGIN
  SELECT RAISE(ABORT,'onboarding case events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_onboarding_case_events_no_delete
BEFORE DELETE ON onboarding_case_events BEGIN
  SELECT RAISE(ABORT,'onboarding case events are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_accepted_agreement_version_terms_immutable
BEFORE UPDATE ON agreement_versions
WHEN (OLD.status<>'DRAFT'
      OR EXISTS (SELECT 1 FROM agreement_version_confirmations c
                 WHERE c.agreement_version_id=OLD.agreement_version_id))
 AND (NEW.agreement_id IS NOT OLD.agreement_id
   OR NEW.version_no IS NOT OLD.version_no
   OR NEW.valid_from IS NOT OLD.valid_from
   OR NEW.valid_to IS NOT OLD.valid_to
   OR NEW.raw_agreed_text IS NOT OLD.raw_agreed_text
   OR NEW.parameterized_agreed_text IS NOT OLD.parameterized_agreed_text
   OR NEW.raw_text_hash IS NOT OLD.raw_text_hash
   OR NEW.parameterized_text_hash IS NOT OLD.parameterized_text_hash
   OR NEW.created_at IS NOT OLD.created_at
   OR NEW.created_by_user_id IS NOT OLD.created_by_user_id
   OR NEW.change_reason IS NOT OLD.change_reason)
BEGIN
  SELECT RAISE(ABORT,'confirmed AgreementVersion terms are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_confirmed_agreement_version_no_delete
BEFORE DELETE ON agreement_versions
WHEN OLD.status<>'DRAFT'
  OR EXISTS (SELECT 1 FROM agreement_version_confirmations c
             WHERE c.agreement_version_id=OLD.agreement_version_id)
BEGIN
  SELECT RAISE(ABORT,'proposed or confirmed AgreementVersion cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS trg_agreement_version_status_transition
BEFORE UPDATE OF status ON agreement_versions
WHEN NOT (
  (OLD.status='DRAFT' AND NEW.status IN ('DRAFT','PROPOSED','PUBLISHED','WITHDRAWN'))
  OR (OLD.status='PROPOSED' AND NEW.status IN ('PROPOSED','PUBLISHED','WITHDRAWN'))
  OR (OLD.status='PUBLISHED' AND NEW.status IN ('PUBLISHED','SUPERSEDED'))
  OR (OLD.status='SUPERSEDED' AND NEW.status='SUPERSEDED')
  OR (OLD.status='WITHDRAWN' AND NEW.status='WITHDRAWN')
)
BEGIN
  SELECT RAISE(ABORT,'invalid AgreementVersion status transition');
END;

CREATE TRIGGER IF NOT EXISTS trg_agreement_version_confirmations_no_update
BEFORE UPDATE ON agreement_version_confirmations BEGIN
  SELECT RAISE(ABORT,'AgreementVersion confirmation evidence is immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_agreement_version_confirmations_no_delete
BEFORE DELETE ON agreement_version_confirmations BEGIN
  SELECT RAISE(ABORT,'AgreementVersion confirmation evidence is immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_execution_handoff_identity_immutable
BEFORE UPDATE ON execution_handoffs
WHEN NEW.project_id IS NOT OLD.project_id
  OR NEW.onboarding_case_id IS NOT OLD.onboarding_case_id
  OR NEW.agreement_id IS NOT OLD.agreement_id
  OR NEW.agreement_version_id IS NOT OLD.agreement_version_id
  OR NEW.created_at IS NOT OLD.created_at
  OR NEW.created_by_user_id IS NOT OLD.created_by_user_id
BEGIN
  SELECT RAISE(ABORT,'ExecutionHandoff identity is immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_execution_handoff_no_delete
BEFORE DELETE ON execution_handoffs BEGIN
  SELECT RAISE(ABORT,'ExecutionHandoff cannot be deleted');
END;


-- Labor Compensation Lifecycle (SQLite CI reference only).
CREATE TABLE IF NOT EXISTS compensation_scope_terms (
  compensation_scope_id BLOB NOT NULL CHECK(typeof(compensation_scope_id)='blob' AND length(compensation_scope_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  scope_type TEXT COLLATE BINARY NOT NULL CHECK(scope_type IN ('PARTICIPANT','WORK_GROUP','PARTICIPATION_TYPE')),
  scope_key TEXT COLLATE BINARY NOT NULL CHECK(length(trim(scope_key)) BETWEEN 1 AND 128),
  project_participant_id BLOB CHECK(project_participant_id IS NULL OR (typeof(project_participant_id)='blob' AND length(project_participant_id)=16)),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  hourly_rate TEXT NOT NULL CHECK(length(hourly_rate) BETWEEN 1 AND 40 AND CAST(hourly_rate AS NUMERIC)>0),
  risk_coefficient TEXT NOT NULL CHECK(length(risk_coefficient) BETWEEN 1 AND 40 AND CAST(risk_coefficient AS NUMERIC)>0),
  cash_base_percent TEXT NOT NULL CHECK(length(cash_base_percent) BETWEEN 1 AND 16 AND CAST(cash_base_percent AS NUMERIC)>=0 AND CAST(cash_base_percent AS NUMERIC)<=100),
  created_at TEXT NOT NULL,
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  PRIMARY KEY(compensation_scope_id),
  UNIQUE(project_id,compensation_scope_id),
  UNIQUE(project_id,currency,compensation_scope_id),
  UNIQUE(agreement_version_id,scope_type,scope_key),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  CHECK((scope_type='PARTICIPANT' AND project_participant_id IS NOT NULL)
     OR (scope_type IN ('WORK_GROUP','PARTICIPATION_TYPE') AND project_participant_id IS NULL))
);

-- Immutable participant shares snapshot for collective compensation scopes.
-- Individual PARTICIPANT scopes have an implicit 100% share and no rows here.
CREATE TABLE IF NOT EXISTS compensation_scope_participant_shares (
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  compensation_scope_id BLOB NOT NULL CHECK(typeof(compensation_scope_id)='blob' AND length(compensation_scope_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  share_percent TEXT NOT NULL CHECK(length(share_percent) BETWEEN 1 AND 20 AND CAST(share_percent AS NUMERIC)>0 AND CAST(share_percent AS NUMERIC)<=100),
  created_at TEXT NOT NULL,
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  PRIMARY KEY(compensation_scope_id,project_participant_id),
  FOREIGN KEY(project_id,compensation_scope_id) REFERENCES compensation_scope_terms(project_id,compensation_scope_id),
  FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS cash_contributions (
  cash_contribution_id BLOB NOT NULL CHECK(typeof(cash_contribution_id)='blob' AND length(cash_contribution_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  received_at TEXT NOT NULL CHECK(length(received_at)=27 AND received_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(received_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(received_at,1,19))=substr(received_at,1,19)),
  source_reference TEXT NOT NULL CHECK(length(trim(source_reference)) BETWEEN 1 AND 200),
  recorded_at TEXT NOT NULL,
  recorded_by_user_id BLOB NOT NULL CHECK(typeof(recorded_by_user_id)='blob' AND length(recorded_by_user_id)=16),
  PRIMARY KEY(cash_contribution_id),
  UNIQUE(project_id,currency,cash_contribution_id),
  UNIQUE(project_id,source_reference),
  FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS cash_base_allocations (
  cash_base_allocation_id BLOB NOT NULL CHECK(typeof(cash_base_allocation_id)='blob' AND length(cash_base_allocation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  cash_contribution_id BLOB NOT NULL CHECK(typeof(cash_contribution_id)='blob' AND length(cash_contribution_id)=16),
  compensation_scope_id BLOB NOT NULL CHECK(typeof(compensation_scope_id)='blob' AND length(compensation_scope_id)=16),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  allocated_at TEXT NOT NULL,
  allocated_by_user_id BLOB NOT NULL CHECK(typeof(allocated_by_user_id)='blob' AND length(allocated_by_user_id)=16),
  PRIMARY KEY(cash_base_allocation_id),
  UNIQUE(project_id,cash_base_allocation_id),
  FOREIGN KEY(project_id,currency,cash_contribution_id) REFERENCES cash_contributions(project_id,currency,cash_contribution_id),
  FOREIGN KEY(project_id,currency,compensation_scope_id) REFERENCES compensation_scope_terms(project_id,currency,compensation_scope_id),
  FOREIGN KEY(allocated_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS cash_base_refunds (
  cash_base_refund_id BLOB NOT NULL CHECK(typeof(cash_base_refund_id)='blob' AND length(cash_base_refund_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  cash_contribution_id BLOB NOT NULL CHECK(typeof(cash_contribution_id)='blob' AND length(cash_contribution_id)=16),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  refunded_at TEXT NOT NULL,
  source_reference TEXT NOT NULL CHECK(length(trim(source_reference)) BETWEEN 1 AND 200),
  recorded_at TEXT NOT NULL,
  recorded_by_user_id BLOB NOT NULL CHECK(typeof(recorded_by_user_id)='blob' AND length(recorded_by_user_id)=16),
  PRIMARY KEY(cash_base_refund_id),
  UNIQUE(project_id,cash_base_refund_id),
  UNIQUE(project_id,source_reference),
  FOREIGN KEY(project_id,currency,cash_contribution_id) REFERENCES cash_contributions(project_id,currency,cash_contribution_id),
  FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS cash_base_refund_allocations (
  cash_base_refund_allocation_id BLOB NOT NULL CHECK(typeof(cash_base_refund_allocation_id)='blob' AND length(cash_base_refund_allocation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  cash_base_refund_id BLOB NOT NULL CHECK(typeof(cash_base_refund_id)='blob' AND length(cash_base_refund_id)=16),
  cash_base_allocation_id BLOB NOT NULL CHECK(typeof(cash_base_allocation_id)='blob' AND length(cash_base_allocation_id)=16),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  allocated_at TEXT NOT NULL,
  allocated_by_user_id BLOB NOT NULL CHECK(typeof(allocated_by_user_id)='blob' AND length(allocated_by_user_id)=16),
  PRIMARY KEY(cash_base_refund_allocation_id),
  FOREIGN KEY(project_id,cash_base_refund_id) REFERENCES cash_base_refunds(project_id,cash_base_refund_id),
  FOREIGN KEY(project_id,cash_base_allocation_id) REFERENCES cash_base_allocations(project_id,cash_base_allocation_id),
  FOREIGN KEY(allocated_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS labor_accruals (
  labor_accrual_id BLOB NOT NULL CHECK(typeof(labor_accrual_id)='blob' AND length(labor_accrual_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  contribution_id BLOB NOT NULL CHECK(typeof(contribution_id)='blob' AND length(contribution_id)=16),
  contribution_input_id BLOB NOT NULL CHECK(typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  compensation_scope_id BLOB NOT NULL CHECK(typeof(compensation_scope_id)='blob' AND length(compensation_scope_id)=16),
  measurement_record_id BLOB NOT NULL CHECK(typeof(measurement_record_id)='blob' AND length(measurement_record_id)=16),
  acceptance_id BLOB NOT NULL CHECK(typeof(acceptance_id)='blob' AND length(acceptance_id)=16),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  accepted_norm_hours TEXT NOT NULL CHECK(length(accepted_norm_hours) BETWEEN 1 AND 40 AND CAST(accepted_norm_hours AS NUMERIC)>0),
  hourly_rate_snapshot TEXT NOT NULL CHECK(length(hourly_rate_snapshot) BETWEEN 1 AND 40 AND CAST(hourly_rate_snapshot AS NUMERIC)>0),
  risk_coefficient_snapshot TEXT NOT NULL CHECK(length(risk_coefficient_snapshot) BETWEEN 1 AND 40 AND CAST(risk_coefficient_snapshot AS NUMERIC)>0),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  accrued_at TEXT NOT NULL,
  accrued_by_user_id BLOB NOT NULL CHECK(typeof(accrued_by_user_id)='blob' AND length(accrued_by_user_id)=16),
  PRIMARY KEY(labor_accrual_id),
  UNIQUE(project_id,contribution_id),
  FOREIGN KEY(project_id,contribution_id) REFERENCES contributions(project_id,contribution_id),
  FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(project_id,currency,compensation_scope_id) REFERENCES compensation_scope_terms(project_id,currency,compensation_scope_id),
  FOREIGN KEY(measurement_record_id) REFERENCES measurement_records(measurement_record_id),
  FOREIGN KEY(acceptance_id) REFERENCES acceptances(acceptance_id),
  FOREIGN KEY(accrued_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS compensation_payout_requests (
  payout_request_id BLOB NOT NULL CHECK(typeof(payout_request_id)='blob' AND length(payout_request_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  labor_accrual_id BLOB NOT NULL CHECK(typeof(labor_accrual_id)='blob' AND length(labor_accrual_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  confirmed_at TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY(payout_request_id),
  FOREIGN KEY(labor_accrual_id) REFERENCES labor_accruals(labor_accrual_id),
  FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id)
);

CREATE TABLE IF NOT EXISTS compensation_payout_executions (
  payout_execution_id BLOB NOT NULL CHECK(typeof(payout_execution_id)='blob' AND length(payout_execution_id)=16),
  payout_request_id BLOB NOT NULL CHECK(typeof(payout_request_id)='blob' AND length(payout_request_id)=16),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  executed_at TEXT NOT NULL,
  evidence_reference TEXT NOT NULL CHECK(length(trim(evidence_reference)) BETWEEN 1 AND 500),
  recorded_by_user_id BLOB NOT NULL CHECK(typeof(recorded_by_user_id)='blob' AND length(recorded_by_user_id)=16),
  PRIMARY KEY(payout_execution_id),
  FOREIGN KEY(payout_request_id) REFERENCES compensation_payout_requests(payout_request_id),
  FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS compensation_payout_cancellations (
  payout_cancellation_id BLOB NOT NULL CHECK(typeof(payout_cancellation_id)='blob' AND length(payout_cancellation_id)=16),
  payout_request_id BLOB NOT NULL CHECK(typeof(payout_request_id)='blob' AND length(payout_request_id)=16),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  cancelled_at TEXT NOT NULL,
  reason TEXT NOT NULL CHECK(length(trim(reason)) BETWEEN 1 AND 1000),
  recorded_by_user_id BLOB NOT NULL CHECK(typeof(recorded_by_user_id)='blob' AND length(recorded_by_user_id)=16),
  PRIMARY KEY(payout_cancellation_id),
  FOREIGN KEY(payout_request_id) REFERENCES compensation_payout_requests(payout_request_id),
  FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS compensation_reinvestments (
  reinvestment_id BLOB NOT NULL CHECK(typeof(reinvestment_id)='blob' AND length(reinvestment_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  labor_accrual_id BLOB NOT NULL CHECK(typeof(labor_accrual_id)='blob' AND length(labor_accrual_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  agreement_version_id BLOB NOT NULL CHECK(typeof(agreement_version_id)='blob' AND length(agreement_version_id)=16),
  currency TEXT COLLATE BINARY NOT NULL CHECK(length(currency)=3 AND currency GLOB '[A-Z][A-Z][A-Z]'),
  amount TEXT NOT NULL CHECK(length(amount) BETWEEN 1 AND 40 AND CAST(amount AS NUMERIC)>0),
  decision_reference TEXT NOT NULL CHECK(length(trim(decision_reference)) BETWEEN 1 AND 500),
  status TEXT COLLATE BINARY NOT NULL CHECK(status='ACCOUNTING_ONLY'),
  recorded_at TEXT NOT NULL,
  recorded_by_user_id BLOB NOT NULL CHECK(typeof(recorded_by_user_id)='blob' AND length(recorded_by_user_id)=16),
  PRIMARY KEY(reinvestment_id),
  FOREIGN KEY(labor_accrual_id) REFERENCES labor_accruals(labor_accrual_id),
  FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id),
  FOREIGN KEY(agreement_version_id) REFERENCES agreement_versions(agreement_version_id),
  FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS ix_cash_base_allocations_scope ON cash_base_allocations(project_id,compensation_scope_id,allocated_at,cash_base_allocation_id);
CREATE INDEX IF NOT EXISTS ix_compensation_scope_shares_participant ON compensation_scope_participant_shares(project_id,project_participant_id,compensation_scope_id);
CREATE INDEX IF NOT EXISTS ix_cash_refunds_contribution ON cash_base_refunds(project_id,cash_contribution_id,refunded_at,cash_base_refund_id);
CREATE INDEX IF NOT EXISTS ix_labor_accruals_participant ON labor_accruals(project_id,project_participant_id,accrued_at,labor_accrual_id);
CREATE INDEX IF NOT EXISTS ix_payout_queue ON compensation_payout_requests(project_id,confirmed_at,payout_request_id);

-- Economic history is append-only. Corrections are separate compensating events.
CREATE TRIGGER IF NOT EXISTS trg_cash_contributions_no_update BEFORE UPDATE ON cash_contributions BEGIN SELECT RAISE(ABORT,'cash contribution history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_contributions_no_delete BEFORE DELETE ON cash_contributions BEGIN SELECT RAISE(ABORT,'cash contribution history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_allocations_no_update BEFORE UPDATE ON cash_base_allocations BEGIN SELECT RAISE(ABORT,'cash base allocation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_allocations_no_delete BEFORE DELETE ON cash_base_allocations BEGIN SELECT RAISE(ABORT,'cash base allocation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_refunds_no_update BEFORE UPDATE ON cash_base_refunds BEGIN SELECT RAISE(ABORT,'cash refund history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_refunds_no_delete BEFORE DELETE ON cash_base_refunds BEGIN SELECT RAISE(ABORT,'cash refund history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_refund_allocations_no_update BEFORE UPDATE ON cash_base_refund_allocations BEGIN SELECT RAISE(ABORT,'cash refund allocation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_cash_refund_allocations_no_delete BEFORE DELETE ON cash_base_refund_allocations BEGIN SELECT RAISE(ABORT,'cash refund allocation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_labor_accruals_no_update BEFORE UPDATE ON labor_accruals BEGIN SELECT RAISE(ABORT,'labor accrual history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_labor_accruals_no_delete BEFORE DELETE ON labor_accruals BEGIN SELECT RAISE(ABORT,'labor accrual history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_payout_requests_no_update BEFORE UPDATE ON compensation_payout_requests BEGIN SELECT RAISE(ABORT,'payout request history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_payout_requests_no_delete BEFORE DELETE ON compensation_payout_requests BEGIN SELECT RAISE(ABORT,'payout request history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_payout_executions_no_update BEFORE UPDATE ON compensation_payout_executions BEGIN SELECT RAISE(ABORT,'payout execution history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_payout_executions_no_delete BEFORE DELETE ON compensation_payout_executions BEGIN SELECT RAISE(ABORT,'payout execution history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_payout_cancellations_no_update BEFORE UPDATE ON compensation_payout_cancellations BEGIN SELECT RAISE(ABORT,'payout cancellation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_payout_cancellations_no_delete BEFORE DELETE ON compensation_payout_cancellations BEGIN SELECT RAISE(ABORT,'payout cancellation history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_reinvestments_no_update BEFORE UPDATE ON compensation_reinvestments BEGIN SELECT RAISE(ABORT,'reinvestment history is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_reinvestments_no_delete BEFORE DELETE ON compensation_reinvestments BEGIN SELECT RAISE(ABORT,'reinvestment history is immutable'); END;


-- Labor-compensation facts are append-only. Corrections are new events, never edits.
CREATE INDEX IF NOT EXISTS ix_compensation_scope_project_currency
  ON compensation_scope_terms(project_id,currency,compensation_scope_id);
CREATE INDEX IF NOT EXISTS ix_cash_base_allocation_project_scope
  ON cash_base_allocations(project_id,compensation_scope_id,cash_base_allocation_id);
CREATE INDEX IF NOT EXISTS ix_cash_base_refund_contribution
  ON cash_base_refunds(project_id,cash_contribution_id,cash_base_refund_id);
CREATE INDEX IF NOT EXISTS ix_cash_base_refund_allocation_slice
  ON cash_base_refund_allocations(project_id,cash_base_allocation_id);
CREATE INDEX IF NOT EXISTS ix_labor_accrual_participant_currency
  ON labor_accruals(project_id,project_participant_id,currency,labor_accrual_id);
CREATE INDEX IF NOT EXISTS ix_labor_accrual_scope
  ON labor_accruals(project_id,compensation_scope_id,labor_accrual_id);
CREATE INDEX IF NOT EXISTS ix_payout_request_fifo
  ON compensation_payout_requests(project_id,labor_accrual_id,confirmed_at,payout_request_id);
CREATE INDEX IF NOT EXISTS ix_payout_execution_request
  ON compensation_payout_executions(payout_request_id,payout_execution_id);
CREATE INDEX IF NOT EXISTS ix_payout_cancellation_request
  ON compensation_payout_cancellations(payout_request_id,payout_cancellation_id);
CREATE INDEX IF NOT EXISTS ix_reinvestment_accrual
  ON compensation_reinvestments(project_id,labor_accrual_id,reinvestment_id);

CREATE TRIGGER IF NOT EXISTS trg_compensation_scope_terms_immutable_update
BEFORE UPDATE ON compensation_scope_terms BEGIN
  SELECT RAISE(ABORT,'compensation scope terms are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_compensation_scope_terms_immutable_delete
BEFORE DELETE ON compensation_scope_terms BEGIN
  SELECT RAISE(ABORT,'compensation scope terms are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_compensation_scope_shares_immutable_update
BEFORE UPDATE ON compensation_scope_participant_shares BEGIN
  SELECT RAISE(ABORT,'compensation scope participant shares are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_compensation_scope_shares_immutable_delete
BEFORE DELETE ON compensation_scope_participant_shares BEGIN
  SELECT RAISE(ABORT,'compensation scope participant shares are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_cash_contributions_immutable_update
BEFORE UPDATE ON cash_contributions BEGIN
  SELECT RAISE(ABORT,'cash contributions are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_cash_contributions_immutable_delete
BEFORE DELETE ON cash_contributions BEGIN
  SELECT RAISE(ABORT,'cash contributions are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_cash_base_allocations_immutable_update
BEFORE UPDATE ON cash_base_allocations BEGIN
  SELECT RAISE(ABORT,'cash base allocations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_allocations_immutable_delete
BEFORE DELETE ON cash_base_allocations BEGIN
  SELECT RAISE(ABORT,'cash base allocations are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_cash_base_refunds_immutable_update
BEFORE UPDATE ON cash_base_refunds BEGIN
  SELECT RAISE(ABORT,'cash base refunds are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_refunds_immutable_delete
BEFORE DELETE ON cash_base_refunds BEGIN
  SELECT RAISE(ABORT,'cash base refunds are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_cash_base_refund_allocations_immutable_update
BEFORE UPDATE ON cash_base_refund_allocations BEGIN
  SELECT RAISE(ABORT,'cash base refund allocations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_cash_base_refund_allocations_immutable_delete
BEFORE DELETE ON cash_base_refund_allocations BEGIN
  SELECT RAISE(ABORT,'cash base refund allocations are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_labor_accruals_immutable_update
BEFORE UPDATE ON labor_accruals BEGIN
  SELECT RAISE(ABORT,'labor accruals are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_labor_accruals_immutable_delete
BEFORE DELETE ON labor_accruals BEGIN
  SELECT RAISE(ABORT,'labor accruals are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_compensation_payout_requests_immutable_update
BEFORE UPDATE ON compensation_payout_requests BEGIN
  SELECT RAISE(ABORT,'payout requests are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_compensation_payout_requests_immutable_delete
BEFORE DELETE ON compensation_payout_requests BEGIN
  SELECT RAISE(ABORT,'payout requests are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_compensation_payout_executions_immutable_update
BEFORE UPDATE ON compensation_payout_executions BEGIN
  SELECT RAISE(ABORT,'payout executions are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_compensation_payout_executions_immutable_delete
BEFORE DELETE ON compensation_payout_executions BEGIN
  SELECT RAISE(ABORT,'payout executions are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_compensation_payout_cancellations_immutable_update
BEFORE UPDATE ON compensation_payout_cancellations BEGIN
  SELECT RAISE(ABORT,'payout cancellations are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_compensation_payout_cancellations_immutable_delete
BEFORE DELETE ON compensation_payout_cancellations BEGIN
  SELECT RAISE(ABORT,'payout cancellations are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_compensation_reinvestments_immutable_update
BEFORE UPDATE ON compensation_reinvestments BEGIN
  SELECT RAISE(ABORT,'compensation reinvestments are immutable');
END;
CREATE TRIGGER IF NOT EXISTS trg_compensation_reinvestments_immutable_delete
BEFORE DELETE ON compensation_reinvestments BEGIN
  SELECT RAISE(ABORT,'compensation reinvestments are immutable');
END;


-- Project-scoped compensation classification and source-level accrual evidence.
CREATE TABLE IF NOT EXISTS project_work_groups (work_group_id BLOB PRIMARY KEY, project_id BLOB NOT NULL, group_key TEXT NOT NULL, display_name TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('ACTIVE','ARCHIVED')), created_at TEXT NOT NULL, created_by_user_id BLOB NOT NULL, UNIQUE(project_id,work_group_id), UNIQUE(project_id,group_key), FOREIGN KEY(project_id) REFERENCES projects(project_id), FOREIGN KEY(created_by_user_id) REFERENCES users(user_id), CHECK(typeof(work_group_id)='blob' AND length(work_group_id)=16), CHECK(typeof(project_id)='blob' AND length(project_id)=16), CHECK(length(trim(group_key)) BETWEEN 1 AND 128), CHECK(length(trim(display_name)) BETWEEN 1 AND 200));
CREATE TABLE IF NOT EXISTS project_participation_types (participation_type_id BLOB PRIMARY KEY, project_id BLOB NOT NULL, type_key TEXT NOT NULL, display_name TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('ACTIVE','ARCHIVED')), created_at TEXT NOT NULL, created_by_user_id BLOB NOT NULL, UNIQUE(project_id,participation_type_id), UNIQUE(project_id,type_key), FOREIGN KEY(project_id) REFERENCES projects(project_id), FOREIGN KEY(created_by_user_id) REFERENCES users(user_id), CHECK(typeof(participation_type_id)='blob' AND length(participation_type_id)=16), CHECK(typeof(project_id)='blob' AND length(project_id)=16), CHECK(length(trim(type_key)) BETWEEN 1 AND 128), CHECK(length(trim(display_name)) BETWEEN 1 AND 200));
CREATE TABLE IF NOT EXISTS project_work_group_membership_events (membership_event_id BLOB PRIMARY KEY, project_id BLOB NOT NULL, work_group_id BLOB NOT NULL, project_participant_id BLOB NOT NULL, event_type TEXT NOT NULL CHECK(event_type IN ('JOIN','LEAVE')), occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL, recorded_by_user_id BLOB NOT NULL, FOREIGN KEY(project_id,work_group_id) REFERENCES project_work_groups(project_id,work_group_id), FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id), FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id), CHECK(typeof(membership_event_id)='blob' AND length(membership_event_id)=16));
CREATE TABLE IF NOT EXISTS project_participation_type_membership_events (membership_event_id BLOB PRIMARY KEY, project_id BLOB NOT NULL, participation_type_id BLOB NOT NULL, project_participant_id BLOB NOT NULL, event_type TEXT NOT NULL CHECK(event_type IN ('JOIN','LEAVE')), occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL, recorded_by_user_id BLOB NOT NULL, FOREIGN KEY(project_id,participation_type_id) REFERENCES project_participation_types(project_id,participation_type_id), FOREIGN KEY(project_id,project_participant_id) REFERENCES project_participants(project_id,project_participant_id), FOREIGN KEY(recorded_by_user_id) REFERENCES users(user_id), CHECK(typeof(membership_event_id)='blob' AND length(membership_event_id)=16));
CREATE TABLE IF NOT EXISTS labor_accrual_sources (labor_accrual_source_id BLOB PRIMARY KEY, project_id BLOB NOT NULL, labor_accrual_id BLOB NOT NULL, contribution_input_id BLOB NOT NULL, measurement_record_id BLOB NOT NULL, acceptance_id BLOB NOT NULL, accepted_norm_hours TEXT NOT NULL CHECK(CAST(accepted_norm_hours AS NUMERIC)>0), recorded_at TEXT NOT NULL, UNIQUE(labor_accrual_id,contribution_input_id), FOREIGN KEY(labor_accrual_id) REFERENCES labor_accruals(labor_accrual_id), FOREIGN KEY(contribution_input_id) REFERENCES contribution_inputs(contribution_input_id), FOREIGN KEY(measurement_record_id) REFERENCES measurement_records(measurement_record_id), FOREIGN KEY(acceptance_id) REFERENCES acceptances(acceptance_id));
CREATE INDEX IF NOT EXISTS ix_work_group_membership_timeline ON project_work_group_membership_events(project_id,work_group_id,project_participant_id,occurred_at,membership_event_id);
CREATE INDEX IF NOT EXISTS ix_participation_type_membership_timeline ON project_participation_type_membership_events(project_id,participation_type_id,project_participant_id,occurred_at,membership_event_id);
CREATE TRIGGER IF NOT EXISTS trg_project_work_group_membership_events_no_update BEFORE UPDATE ON project_work_group_membership_events BEGIN SELECT RAISE(ABORT,'membership events are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_work_group_membership_events_no_delete BEFORE DELETE ON project_work_group_membership_events BEGIN SELECT RAISE(ABORT,'membership events are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_participation_type_membership_events_no_update BEFORE UPDATE ON project_participation_type_membership_events BEGIN SELECT RAISE(ABORT,'membership events are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_participation_type_membership_events_no_delete BEFORE DELETE ON project_participation_type_membership_events BEGIN SELECT RAISE(ABORT,'membership events are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_labor_accrual_sources_no_update BEFORE UPDATE ON labor_accrual_sources BEGIN SELECT RAISE(ABORT,'accrual source evidence is immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_labor_accrual_sources_no_delete BEFORE DELETE ON labor_accrual_sources BEGIN SELECT RAISE(ABORT,'accrual source evidence is immutable'); END;


-- Participant Matching: stable global/project property identities and immutable semantic versions.
CREATE TABLE IF NOT EXISTS property_definitions (
  property_definition_id BLOB NOT NULL CHECK(typeof(property_definition_id)='blob' AND length(property_definition_id)=16),
  scope TEXT NOT NULL CHECK(scope IN ('GLOBAL','PROJECT')),
  owner_project_id BLOB CHECK(owner_project_id IS NULL OR (typeof(owner_project_id)='blob' AND length(owner_project_id)=16)),
  property_code TEXT NOT NULL CHECK(length(property_code) BETWEEN 1 AND 64 AND property_code GLOB '[a-z]*' AND property_code NOT GLOB '*[^a-z0-9_]*'),
  lifecycle_status TEXT NOT NULL CHECK(lifecycle_status IN ('ACTIVE','RETIRED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  PRIMARY KEY(property_definition_id),
  UNIQUE(scope,owner_project_id,property_definition_id),
  FOREIGN KEY(owner_project_id) REFERENCES projects(project_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  CHECK((scope='GLOBAL' AND owner_project_id IS NULL) OR (scope='PROJECT' AND owner_project_id IS NOT NULL))
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_property_definitions_global_code
  ON property_definitions(property_code) WHERE scope='GLOBAL';
CREATE UNIQUE INDEX IF NOT EXISTS ux_property_definitions_project_code
  ON property_definitions(owner_project_id,property_code) WHERE scope='PROJECT';

CREATE TABLE IF NOT EXISTS property_definition_versions (
  property_definition_version_id BLOB NOT NULL CHECK(typeof(property_definition_version_id)='blob' AND length(property_definition_version_id)=16),
  property_definition_id BLOB NOT NULL CHECK(typeof(property_definition_id)='blob' AND length(property_definition_id)=16),
  version_no INTEGER CHECK(version_no IS NULL OR version_no>0),
  status TEXT NOT NULL CHECK(status IN ('DRAFT','PUBLISHED')),
  display_name TEXT NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 120),
  description TEXT NOT NULL CHECK(length(trim(description)) BETWEEN 1 AND 2000),
  semantic_meaning TEXT NOT NULL CHECK(length(trim(semantic_meaning)) BETWEEN 1 AND 4000),
  value_type TEXT NOT NULL CHECK(value_type IN ('BOOLEAN','INTEGER','DECIMAL','STRING','DATE','DATETIME','ENUM')),
  cardinality TEXT NOT NULL CHECK(cardinality IN ('SINGLE','COLLECTION')),
  unit_code TEXT CHECK(unit_code IS NULL OR length(trim(unit_code))>0),
  enum_values_json TEXT NOT NULL CHECK(json_valid(enum_values_json) AND json_type(enum_values_json)='array'),
  allow_empty_collection INTEGER NOT NULL CHECK(allow_empty_collection IN (0,1)),
  candidate_declaration_allowed INTEGER NOT NULL CHECK(candidate_declaration_allowed IN (0,1)),
  input_value_allowed INTEGER NOT NULL CHECK(input_value_allowed IN (0,1)),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z'),
  published_by_user_id BLOB CHECK(published_by_user_id IS NULL OR (typeof(published_by_user_id)='blob' AND length(published_by_user_id)=16)),
  published_at TEXT CHECK(published_at IS NULL OR (length(published_at)=27 AND published_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z')),
  publication_reason TEXT,
  PRIMARY KEY(property_definition_version_id),
  UNIQUE(property_definition_id,version_no),
  UNIQUE(property_definition_id,property_definition_version_id),
  FOREIGN KEY(property_definition_id) REFERENCES property_definitions(property_definition_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(published_by_user_id) REFERENCES users(user_id),
  CHECK((value_type IN ('INTEGER','DECIMAL') AND unit_code IS NULL OR value_type IN ('INTEGER','DECIMAL'))
     OR (value_type NOT IN ('INTEGER','DECIMAL') AND unit_code IS NULL)),
  CHECK((value_type='ENUM' AND json_array_length(enum_values_json)>0)
     OR (value_type<>'ENUM' AND json_array_length(enum_values_json)=0)),
  CHECK((cardinality='COLLECTION' OR allow_empty_collection=0)),
  CHECK(
    (status='DRAFT' AND version_no IS NULL AND published_by_user_id IS NULL
      AND published_at IS NULL AND publication_reason IS NULL)
    OR
    (status='PUBLISHED' AND version_no IS NOT NULL AND published_by_user_id IS NOT NULL
      AND published_at IS NOT NULL AND length(trim(publication_reason))>0)
  )
);

CREATE INDEX IF NOT EXISTS ix_property_definition_versions_parent
  ON property_definition_versions(property_definition_id,status,version_no);

CREATE TRIGGER IF NOT EXISTS trg_property_definitions_no_delete
BEFORE DELETE ON property_definitions
BEGIN
  SELECT RAISE(ABORT,'property definition identity cannot be deleted; retire it instead');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definitions_identity_immutable
BEFORE UPDATE ON property_definitions
WHEN NEW.property_definition_id<>OLD.property_definition_id
  OR NEW.scope<>OLD.scope
  OR NEW.owner_project_id IS NOT OLD.owner_project_id
  OR NEW.property_code<>OLD.property_code
  OR NEW.created_by_user_id<>OLD.created_by_user_id
  OR NEW.created_at<>OLD.created_at
  OR NOT (OLD.lifecycle_status='ACTIVE' AND NEW.lifecycle_status='RETIRED')
BEGIN
  SELECT RAISE(ABORT,'property definition identity is immutable; only ACTIVE to RETIRED is allowed');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definitions_no_global_shadow
BEFORE INSERT ON property_definitions
WHEN (NEW.scope='GLOBAL' AND EXISTS(
       SELECT 1 FROM property_definitions p WHERE p.scope='PROJECT' AND p.property_code=NEW.property_code
     ))
  OR (NEW.scope='PROJECT' AND EXISTS(
       SELECT 1 FROM property_definitions p WHERE p.scope='GLOBAL' AND p.property_code=NEW.property_code
     ))
BEGIN
  SELECT RAISE(ABORT,'project extensions cannot shadow global property codes');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_parent_active
BEFORE INSERT ON property_definition_versions
WHEN NOT EXISTS(
  SELECT 1 FROM property_definitions p
   WHERE p.property_definition_id=NEW.property_definition_id AND p.lifecycle_status='ACTIVE'
)
BEGIN
  SELECT RAISE(ABORT,'new property versions require an active definition');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_published_immutable
BEFORE UPDATE ON property_definition_versions
WHEN OLD.status='PUBLISHED'
BEGIN
  SELECT RAISE(ABORT,'published property definition versions are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_published_no_delete
BEFORE DELETE ON property_definition_versions
WHEN OLD.status='PUBLISHED'
BEGIN
  SELECT RAISE(ABORT,'published property definition versions cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_draft_identity_immutable
BEFORE UPDATE ON property_definition_versions
WHEN OLD.status='DRAFT' AND (
  NEW.property_definition_version_id<>OLD.property_definition_version_id
  OR NEW.property_definition_id<>OLD.property_definition_id
  OR NEW.created_by_user_id<>OLD.created_by_user_id
  OR NEW.created_at<>OLD.created_at
  OR (NEW.status NOT IN ('DRAFT','PUBLISHED'))
)
BEGIN
  SELECT RAISE(ABORT,'property definition draft identity and creator are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_publish_sequence
BEFORE UPDATE ON property_definition_versions
WHEN OLD.status='DRAFT' AND NEW.status='PUBLISHED'
BEGIN
  SELECT CASE WHEN NEW.version_no<>(
    SELECT COALESCE(MAX(version_no),0)+1
      FROM property_definition_versions
     WHERE property_definition_id=OLD.property_definition_id AND status='PUBLISHED'
  ) THEN RAISE(ABORT,'property definition version number must be the next sequential number') END;
  SELECT CASE WHEN (
    SELECT scope FROM property_definitions
     WHERE property_definition_id=OLD.property_definition_id
  )='GLOBAL' AND NEW.created_by_user_id=NEW.published_by_user_id
    THEN RAISE(ABORT,'global property catalogue author cannot publish own version') END;
END;


CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_no_direct_publish
BEFORE INSERT ON property_definition_versions
WHEN NEW.status='PUBLISHED'
BEGIN
  SELECT RAISE(ABORT,'property definition versions must be created as drafts and published through the authorized transition');
END;


CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_enum_domain_insert
BEFORE INSERT ON property_definition_versions
WHEN NEW.value_type='ENUM' AND (
  EXISTS(
    SELECT 1 FROM json_each(NEW.enum_values_json)
     WHERE type<>'text' OR length(trim(value))=0
  )
  OR (SELECT COUNT(*) FROM json_each(NEW.enum_values_json))
     <> (SELECT COUNT(DISTINCT value) FROM json_each(NEW.enum_values_json))
)
BEGIN
  SELECT RAISE(ABORT,'ENUM property values must be non-empty distinct text codes');
END;

CREATE TRIGGER IF NOT EXISTS trg_property_definition_versions_enum_domain_update
BEFORE UPDATE ON property_definition_versions
WHEN OLD.status='DRAFT' AND NEW.value_type='ENUM' AND (
  EXISTS(
    SELECT 1 FROM json_each(NEW.enum_values_json)
     WHERE type<>'text' OR length(trim(value))=0
  )
  OR (SELECT COUNT(*) FROM json_each(NEW.enum_values_json))
     <> (SELECT COUNT(DISTINCT value) FROM json_each(NEW.enum_values_json))
)
BEGIN
  SELECT RAISE(ABORT,'ENUM property values must be non-empty distinct text codes');
END;


-- Participant Matching final persistence block: versioned catalogues, requirements, and candidate snapshots.

CREATE TABLE IF NOT EXISTS role_templates (
  role_template_id BLOB NOT NULL CHECK(typeof(role_template_id)='blob' AND length(role_template_id)=16),
  role_template_code TEXT COLLATE BINARY NOT NULL CHECK(length(trim(role_template_code)) BETWEEN 1 AND 64),
  display_name TEXT NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 160),
  lifecycle_status TEXT COLLATE BINARY NOT NULL CHECK(lifecycle_status IN ('ACTIVE','RETIRED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  PRIMARY KEY(role_template_id),
  UNIQUE(role_template_code),
  UNIQUE(role_template_id,role_template_code),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS role_template_versions (
  role_template_version_id BLOB NOT NULL CHECK(typeof(role_template_version_id)='blob' AND length(role_template_version_id)=16),
  role_template_id BLOB NOT NULL CHECK(typeof(role_template_id)='blob' AND length(role_template_id)=16),
  version_no INTEGER CHECK(version_no IS NULL OR version_no>0),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('DRAFT','PUBLISHED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  published_by_user_id BLOB CHECK(published_by_user_id IS NULL OR (typeof(published_by_user_id)='blob' AND length(published_by_user_id)=16)),
  published_at TEXT CHECK(published_at IS NULL OR length(published_at)=27),
  publication_reason TEXT,
  PRIMARY KEY(role_template_version_id),
  UNIQUE(role_template_id,role_template_version_id),
  UNIQUE(role_template_id,version_no),
  FOREIGN KEY(role_template_id) REFERENCES role_templates(role_template_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(published_by_user_id) REFERENCES users(user_id),
  CHECK((status='DRAFT' AND version_no IS NULL AND published_by_user_id IS NULL AND published_at IS NULL AND publication_reason IS NULL)
     OR (status='PUBLISHED' AND version_no IS NOT NULL AND published_by_user_id IS NOT NULL AND published_at IS NOT NULL
         AND length(trim(publication_reason))>0 AND created_by_user_id<>published_by_user_id))
);

CREATE TABLE IF NOT EXISTS role_template_version_properties (
  role_template_version_id BLOB NOT NULL CHECK(typeof(role_template_version_id)='blob' AND length(role_template_version_id)=16),
  property_definition_version_id BLOB NOT NULL CHECK(typeof(property_definition_version_id)='blob' AND length(property_definition_version_id)=16),
  recommended_requirement_level TEXT COLLATE BINARY NOT NULL
    CHECK(recommended_requirement_level IN ('MANDATORY','CONTRACTUAL','PREFERRED','OPTIONAL','INFORMATIONAL')),
  recommendation_rationale TEXT CHECK(recommendation_rationale IS NULL OR length(recommendation_rationale)<=2000),
  display_order INTEGER NOT NULL DEFAULT 0 CHECK(display_order>=0),
  PRIMARY KEY(role_template_version_id,property_definition_version_id),
  UNIQUE(role_template_version_id,display_order),
  FOREIGN KEY(role_template_version_id) REFERENCES role_template_versions(role_template_version_id),
  FOREIGN KEY(property_definition_version_id) REFERENCES property_definition_versions(property_definition_version_id)
);

CREATE TABLE IF NOT EXISTS project_requirement_sets (
  project_requirement_set_id BLOB NOT NULL CHECK(typeof(project_requirement_set_id)='blob' AND length(project_requirement_set_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  role_template_id BLOB NOT NULL CHECK(typeof(role_template_id)='blob' AND length(role_template_id)=16),
  lifecycle_status TEXT COLLATE BINARY NOT NULL CHECK(lifecycle_status IN ('ACTIVE','RETIRED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  PRIMARY KEY(project_requirement_set_id),
  UNIQUE(project_id,role_template_id),
  UNIQUE(project_requirement_set_id,project_id,role_template_id),
  FOREIGN KEY(project_id) REFERENCES projects(project_id),
  FOREIGN KEY(role_template_id) REFERENCES role_templates(role_template_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id)
);

CREATE TABLE IF NOT EXISTS requirement_versions (
  requirement_version_id BLOB NOT NULL CHECK(typeof(requirement_version_id)='blob' AND length(requirement_version_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  project_requirement_set_id BLOB NOT NULL CHECK(typeof(project_requirement_set_id)='blob' AND length(project_requirement_set_id)=16),
  role_template_id BLOB NOT NULL CHECK(typeof(role_template_id)='blob' AND length(role_template_id)=16),
  role_template_version_id BLOB NOT NULL CHECK(typeof(role_template_version_id)='blob' AND length(role_template_version_id)=16),
  version_no INTEGER CHECK(version_no IS NULL OR version_no>0),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('DRAFT','PUBLISHED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  published_by_user_id BLOB CHECK(published_by_user_id IS NULL OR (typeof(published_by_user_id)='blob' AND length(published_by_user_id)=16)),
  published_at TEXT CHECK(published_at IS NULL OR length(published_at)=27),
  publication_reason TEXT,
  PRIMARY KEY(requirement_version_id),
  UNIQUE(project_id,requirement_version_id),
  UNIQUE(project_id,requirement_version_id,role_template_version_id),
  UNIQUE(project_requirement_set_id,version_no),
  FOREIGN KEY(project_requirement_set_id,project_id,role_template_id)
    REFERENCES project_requirement_sets(project_requirement_set_id,project_id,role_template_id),
  FOREIGN KEY(role_template_id,role_template_version_id)
    REFERENCES role_template_versions(role_template_id,role_template_version_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(published_by_user_id) REFERENCES users(user_id),
  CHECK((status='DRAFT' AND version_no IS NULL AND published_by_user_id IS NULL AND published_at IS NULL AND publication_reason IS NULL)
     OR (status='PUBLISHED' AND version_no IS NOT NULL AND published_by_user_id IS NOT NULL AND published_at IS NOT NULL
         AND length(trim(publication_reason))>0))
);

CREATE TABLE IF NOT EXISTS requirement_items (
  requirement_item_id BLOB NOT NULL CHECK(typeof(requirement_item_id)='blob' AND length(requirement_item_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  requirement_version_id BLOB NOT NULL CHECK(typeof(requirement_version_id)='blob' AND length(requirement_version_id)=16),
  property_definition_version_id BLOB NOT NULL CHECK(typeof(property_definition_version_id)='blob' AND length(property_definition_version_id)=16),
  requirement_level TEXT COLLATE BINARY NOT NULL CHECK(requirement_level IN ('MANDATORY','CONTRACTUAL','PREFERRED','OPTIONAL','INFORMATIONAL')),
  comparison_operator TEXT COLLATE BINARY NOT NULL CHECK(comparison_operator IN ('ANY','ALL','EXACT','MIN','MAX')),
  accepted_value_json TEXT NOT NULL CHECK(json_valid(accepted_value_json)),
  evidence_policy TEXT COLLATE BINARY NOT NULL CHECK(evidence_policy IN ('NONE','ATTACHED','VERIFIED_INPUT','ATTACHED_AND_VERIFIED')),
  negotiable INTEGER NOT NULL CHECK(negotiable IN (0,1)),
  applicability_state TEXT COLLATE BINARY NOT NULL CHECK(length(trim(applicability_state)) BETWEEN 1 AND 32),
  source_marker TEXT COLLATE BINARY NOT NULL CHECK(source_marker IN ('ROLE_TEMPLATE_DEFAULT','PROJECT_OVERRIDE','PROJECT_ADDITION')),
  rationale TEXT CHECK(rationale IS NULL OR length(rationale)<=4000),
  PRIMARY KEY(requirement_item_id),
  UNIQUE(requirement_version_id,property_definition_version_id),
  FOREIGN KEY(project_id,requirement_version_id) REFERENCES requirement_versions(project_id,requirement_version_id),
  FOREIGN KEY(property_definition_version_id) REFERENCES property_definition_versions(property_definition_version_id),
  CHECK(requirement_level='CONTRACTUAL' OR negotiable=0)
);

CREATE TABLE IF NOT EXISTS candidate_profile_versions (
  candidate_profile_version_id BLOB NOT NULL CHECK(typeof(candidate_profile_version_id)='blob' AND length(candidate_profile_version_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  candidate_profile_id BLOB NOT NULL CHECK(typeof(candidate_profile_id)='blob' AND length(candidate_profile_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  owner_user_id BLOB NOT NULL CHECK(typeof(owner_user_id)='blob' AND length(owner_user_id)=16),
  version_no INTEGER CHECK(version_no IS NULL OR version_no>0),
  status TEXT COLLATE BINARY NOT NULL CHECK(status IN ('DRAFT','PUBLISHED')),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  published_by_user_id BLOB CHECK(published_by_user_id IS NULL OR (typeof(published_by_user_id)='blob' AND length(published_by_user_id)=16)),
  published_at TEXT CHECK(published_at IS NULL OR length(published_at)=27),
  publication_reason TEXT,
  PRIMARY KEY(candidate_profile_version_id),
  UNIQUE(project_id,candidate_profile_version_id),
  UNIQUE(project_id,candidate_profile_version_id,project_participant_id),
  UNIQUE(candidate_profile_id,version_no),
  FOREIGN KEY(project_id,candidate_profile_id,project_participant_id,owner_user_id)
    REFERENCES candidate_profiles(project_id,candidate_profile_id,project_participant_id,owner_user_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  FOREIGN KEY(published_by_user_id) REFERENCES users(user_id),
  CHECK(created_by_user_id=owner_user_id),
  CHECK((status='DRAFT' AND version_no IS NULL AND published_by_user_id IS NULL AND published_at IS NULL AND publication_reason IS NULL)
     OR (status='PUBLISHED' AND version_no IS NOT NULL AND published_by_user_id=owner_user_id
         AND published_at IS NOT NULL AND length(trim(publication_reason))>0))
);

CREATE TABLE IF NOT EXISTS candidate_profile_values (
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  candidate_profile_version_id BLOB NOT NULL CHECK(typeof(candidate_profile_version_id)='blob' AND length(candidate_profile_version_id)=16),
  property_definition_version_id BLOB NOT NULL CHECK(typeof(property_definition_version_id)='blob' AND length(property_definition_version_id)=16),
  value_state TEXT COLLATE BINARY NOT NULL CHECK(value_state IN ('NOT_PROVIDED','DECLARED')),
  value_json TEXT CHECK(value_json IS NULL OR json_valid(value_json)),
  provenance TEXT COLLATE BINARY CHECK(provenance IS NULL OR provenance IN ('DIRECT_DECLARATION','CONTRIBUTION_INPUT')),
  PRIMARY KEY(candidate_profile_version_id,property_definition_version_id),
  FOREIGN KEY(project_id,candidate_profile_version_id) REFERENCES candidate_profile_versions(project_id,candidate_profile_version_id),
  FOREIGN KEY(property_definition_version_id) REFERENCES property_definition_versions(property_definition_version_id),
  CHECK((value_state='NOT_PROVIDED' AND value_json IS NULL AND provenance IS NULL)
     OR (value_state='DECLARED' AND value_json IS NOT NULL AND provenance IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS candidate_profile_source_bindings (
  candidate_profile_source_binding_id BLOB NOT NULL CHECK(typeof(candidate_profile_source_binding_id)='blob' AND length(candidate_profile_source_binding_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  candidate_profile_version_id BLOB NOT NULL CHECK(typeof(candidate_profile_version_id)='blob' AND length(candidate_profile_version_id)=16),
  project_participant_id BLOB NOT NULL CHECK(typeof(project_participant_id)='blob' AND length(project_participant_id)=16),
  property_definition_version_id BLOB NOT NULL CHECK(typeof(property_definition_version_id)='blob' AND length(property_definition_version_id)=16),
  source_role TEXT COLLATE BINARY NOT NULL CHECK(source_role IN ('DECLARATION','SUPPORTING_RECORD','MEASURED_FACT')),
  contribution_input_id BLOB NOT NULL CHECK(typeof(contribution_input_id)='blob' AND length(contribution_input_id)=16),
  contribution_input_value_id BLOB CHECK(contribution_input_value_id IS NULL OR (typeof(contribution_input_value_id)='blob' AND length(contribution_input_value_id)=16)),
  measurement_record_id BLOB CHECK(measurement_record_id IS NULL OR (typeof(measurement_record_id)='blob' AND length(measurement_record_id)=16)),
  method_version_id BLOB CHECK(method_version_id IS NULL OR (typeof(method_version_id)='blob' AND length(method_version_id)=16)),
  created_by_user_id BLOB NOT NULL CHECK(typeof(created_by_user_id)='blob' AND length(created_by_user_id)=16),
  created_at TEXT NOT NULL CHECK(length(created_at)=27),
  PRIMARY KEY(candidate_profile_source_binding_id),
  UNIQUE(candidate_profile_version_id,candidate_profile_source_binding_id),
  FOREIGN KEY(project_id,candidate_profile_version_id,project_participant_id)
    REFERENCES candidate_profile_versions(project_id,candidate_profile_version_id,project_participant_id),
  FOREIGN KEY(project_id,contribution_input_id,project_participant_id)
    REFERENCES contribution_inputs(project_id,contribution_input_id,project_participant_id),
  FOREIGN KEY(contribution_input_id,contribution_input_value_id)
    REFERENCES contribution_input_values(contribution_input_id,contribution_input_value_id),
  FOREIGN KEY(project_id,measurement_record_id)
    REFERENCES measurement_records(project_id,measurement_record_id),
  FOREIGN KEY(contribution_input_id,measurement_record_id)
    REFERENCES measurement_records(contribution_input_id,measurement_record_id),
  FOREIGN KEY(method_version_id) REFERENCES method_versions(method_version_id),
  FOREIGN KEY(created_by_user_id) REFERENCES users(user_id),
  CHECK(
    (source_role='SUPPORTING_RECORD' AND contribution_input_value_id IS NULL AND measurement_record_id IS NULL AND method_version_id IS NULL)
    OR (source_role='DECLARATION' AND contribution_input_value_id IS NOT NULL AND measurement_record_id IS NULL AND method_version_id IS NULL)
    OR (source_role='MEASURED_FACT' AND contribution_input_value_id IS NULL AND measurement_record_id IS NOT NULL AND method_version_id IS NOT NULL)
  )
);

CREATE INDEX IF NOT EXISTS ix_role_template_versions_parent
  ON role_template_versions(role_template_id,status,version_no);
CREATE INDEX IF NOT EXISTS ix_requirement_versions_project_set
  ON requirement_versions(project_id,project_requirement_set_id,status,version_no);
CREATE INDEX IF NOT EXISTS ix_requirement_items_version
  ON requirement_items(project_id,requirement_version_id);
CREATE INDEX IF NOT EXISTS ix_candidate_profile_versions_owner
  ON candidate_profile_versions(project_id,project_participant_id,status,version_no);
CREATE INDEX IF NOT EXISTS ix_candidate_profile_source_bindings_input
  ON candidate_profile_source_bindings(project_id,contribution_input_id,contribution_input_value_id,measurement_record_id);

CREATE TRIGGER IF NOT EXISTS trg_role_templates_identity_immutable
BEFORE UPDATE ON role_templates
WHEN NEW.role_template_id<>OLD.role_template_id OR NEW.role_template_code<>OLD.role_template_code
  OR NEW.created_by_user_id<>OLD.created_by_user_id OR NEW.created_at<>OLD.created_at
  OR NOT (OLD.lifecycle_status='ACTIVE' AND NEW.lifecycle_status='RETIRED')
BEGIN SELECT RAISE(ABORT,'RoleTemplate identity is immutable; only ACTIVE to RETIRED is allowed'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_templates_no_delete
BEFORE DELETE ON role_templates BEGIN SELECT RAISE(ABORT,'RoleTemplate identity cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_role_template_versions_parent_active
BEFORE INSERT ON role_template_versions
WHEN NOT EXISTS(SELECT 1 FROM role_templates t WHERE t.role_template_id=NEW.role_template_id AND t.lifecycle_status='ACTIVE')
BEGIN SELECT RAISE(ABORT,'new RoleTemplate versions require an active template'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_versions_no_direct_publish
BEFORE INSERT ON role_template_versions WHEN NEW.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'RoleTemplate versions must be created as drafts'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_versions_draft_identity_immutable
BEFORE UPDATE ON role_template_versions
WHEN OLD.status='DRAFT' AND (
  NEW.role_template_version_id<>OLD.role_template_version_id OR NEW.role_template_id<>OLD.role_template_id
  OR NEW.created_by_user_id<>OLD.created_by_user_id OR NEW.created_at<>OLD.created_at
  OR NEW.status NOT IN ('DRAFT','PUBLISHED')
)
BEGIN SELECT RAISE(ABORT,'RoleTemplate draft identity and creator are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_versions_publish_sequence
BEFORE UPDATE ON role_template_versions WHEN OLD.status='DRAFT' AND NEW.status='PUBLISHED'
BEGIN
  SELECT CASE WHEN NEW.version_no<>(SELECT COALESCE(MAX(version_no),0)+1 FROM role_template_versions
    WHERE role_template_id=OLD.role_template_id AND status='PUBLISHED')
    THEN RAISE(ABORT,'RoleTemplate version number must be sequential') END;
  SELECT CASE WHEN NEW.created_by_user_id=NEW.published_by_user_id
    THEN RAISE(ABORT,'catalogue author cannot publish own RoleTemplate version') END;
END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_versions_published_immutable
BEFORE UPDATE ON role_template_versions WHEN OLD.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published RoleTemplate versions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_versions_published_no_delete
BEFORE DELETE ON role_template_versions WHEN OLD.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published RoleTemplate versions cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_role_template_version_properties_insert_guard
BEFORE INSERT ON role_template_version_properties
WHEN NOT EXISTS(
  SELECT 1 FROM role_template_versions v
   WHERE v.role_template_version_id=NEW.role_template_version_id AND v.status='DRAFT'
) OR NOT EXISTS(
  SELECT 1 FROM property_definition_versions pv
  JOIN property_definitions p ON p.property_definition_id=pv.property_definition_id
   WHERE pv.property_definition_version_id=NEW.property_definition_version_id
     AND pv.status='PUBLISHED' AND p.scope='GLOBAL' AND p.lifecycle_status='ACTIVE'
)
BEGIN SELECT RAISE(ABORT,'RoleTemplate properties require a draft and published global property definitions'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_version_properties_update_guard
BEFORE UPDATE ON role_template_version_properties
WHEN NOT EXISTS(SELECT 1 FROM role_template_versions v WHERE v.role_template_version_id=OLD.role_template_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published RoleTemplate properties are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_role_template_version_properties_delete_guard
BEFORE DELETE ON role_template_version_properties
WHEN NOT EXISTS(SELECT 1 FROM role_template_versions v WHERE v.role_template_version_id=OLD.role_template_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published RoleTemplate properties cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_project_requirement_sets_identity_immutable
BEFORE UPDATE ON project_requirement_sets
WHEN NEW.project_requirement_set_id<>OLD.project_requirement_set_id OR NEW.project_id<>OLD.project_id
  OR NEW.role_template_id<>OLD.role_template_id OR NEW.created_by_user_id<>OLD.created_by_user_id
  OR NEW.created_at<>OLD.created_at OR NOT(OLD.lifecycle_status='ACTIVE' AND NEW.lifecycle_status='RETIRED')
BEGIN SELECT RAISE(ABORT,'RequirementSet identity is immutable; only ACTIVE to RETIRED is allowed'); END;
CREATE TRIGGER IF NOT EXISTS trg_project_requirement_sets_no_delete
BEFORE DELETE ON project_requirement_sets BEGIN SELECT RAISE(ABORT,'RequirementSet identity cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_requirement_versions_parent_active
BEFORE INSERT ON requirement_versions
WHEN NOT EXISTS(
  SELECT 1 FROM project_requirement_sets s
   WHERE s.project_requirement_set_id=NEW.project_requirement_set_id
     AND s.project_id=NEW.project_id AND s.role_template_id=NEW.role_template_id
     AND s.lifecycle_status='ACTIVE'
) OR NOT EXISTS(
  SELECT 1 FROM role_template_versions tv
   WHERE tv.role_template_id=NEW.role_template_id
     AND tv.role_template_version_id=NEW.role_template_version_id AND tv.status='PUBLISHED'
)
BEGIN SELECT RAISE(ABORT,'RequirementVersion requires an active RequirementSet and published RoleTemplateVersion'); END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_versions_no_direct_publish
BEFORE INSERT ON requirement_versions WHEN NEW.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'RequirementVersions must be created as drafts'); END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_versions_draft_identity_immutable
BEFORE UPDATE ON requirement_versions
WHEN OLD.status='DRAFT' AND (
  NEW.requirement_version_id<>OLD.requirement_version_id OR NEW.project_id<>OLD.project_id
  OR NEW.project_requirement_set_id<>OLD.project_requirement_set_id
  OR NEW.role_template_id<>OLD.role_template_id
  OR NEW.role_template_version_id<>OLD.role_template_version_id
  OR NEW.created_by_user_id<>OLD.created_by_user_id OR NEW.created_at<>OLD.created_at
  OR NEW.status NOT IN ('DRAFT','PUBLISHED')
)
BEGIN SELECT RAISE(ABORT,'RequirementVersion draft identity and creator are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_versions_publish_sequence
BEFORE UPDATE ON requirement_versions WHEN OLD.status='DRAFT' AND NEW.status='PUBLISHED'
BEGIN
  SELECT CASE WHEN NEW.version_no<>(SELECT COALESCE(MAX(version_no),0)+1 FROM requirement_versions
    WHERE project_requirement_set_id=OLD.project_requirement_set_id AND status='PUBLISHED')
    THEN RAISE(ABORT,'RequirementVersion number must be sequential within its RequirementSet') END;
  SELECT CASE WHEN NOT EXISTS(
    SELECT 1 FROM project_requirement_sets s
     WHERE s.project_requirement_set_id=OLD.project_requirement_set_id AND s.lifecycle_status='ACTIVE'
  ) THEN RAISE(ABORT,'RequirementSet must remain active at publication') END;
END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_versions_published_immutable
BEFORE UPDATE ON requirement_versions WHEN OLD.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published RequirementVersions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_versions_published_no_delete
BEFORE DELETE ON requirement_versions WHEN OLD.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published RequirementVersions cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_requirement_items_insert_guard
BEFORE INSERT ON requirement_items
WHEN NOT EXISTS(
  SELECT 1 FROM requirement_versions v
   WHERE v.project_id=NEW.project_id AND v.requirement_version_id=NEW.requirement_version_id AND v.status='DRAFT'
) OR NOT EXISTS(
  SELECT 1 FROM property_definition_versions pv
  JOIN property_definitions p ON p.property_definition_id=pv.property_definition_id
   WHERE pv.property_definition_version_id=NEW.property_definition_version_id
     AND pv.status='PUBLISHED'
     AND (p.scope='GLOBAL' OR (p.scope='PROJECT' AND p.owner_project_id=NEW.project_id))
)
BEGIN SELECT RAISE(ABORT,'Requirement item requires a draft and a published visible property definition'); END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_items_update_guard
BEFORE UPDATE ON requirement_items
WHEN NOT EXISTS(SELECT 1 FROM requirement_versions v WHERE v.project_id=OLD.project_id AND v.requirement_version_id=OLD.requirement_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published Requirement items are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_requirement_items_delete_guard
BEFORE DELETE ON requirement_items
WHEN NOT EXISTS(SELECT 1 FROM requirement_versions v WHERE v.project_id=OLD.project_id AND v.requirement_version_id=OLD.requirement_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published Requirement items cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_versions_insert_guard
BEFORE INSERT ON candidate_profile_versions
WHEN NEW.status<>'DRAFT' OR NEW.created_by_user_id<>NEW.owner_user_id
  OR NOT EXISTS(
    SELECT 1 FROM candidate_profiles cp
    JOIN project_participants pp ON pp.project_id=cp.project_id
      AND pp.project_participant_id=cp.project_participant_id AND pp.user_id=cp.owner_user_id
    JOIN users u ON u.user_id=pp.user_id
    WHERE cp.project_id=NEW.project_id AND cp.candidate_profile_id=NEW.candidate_profile_id
      AND cp.project_participant_id=NEW.project_participant_id AND cp.owner_user_id=NEW.owner_user_id
      AND cp.ownership_status='CONFIRMED'
      AND pp.status='ACTIVE' AND pp.left_at IS NULL AND u.status='ACTIVE'
  )
BEGIN SELECT RAISE(ABORT,'CandidateProfileVersion requires a confirmed active owner and must start as draft'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_versions_draft_identity_immutable
BEFORE UPDATE ON candidate_profile_versions
WHEN OLD.status='DRAFT' AND (
  NEW.candidate_profile_version_id<>OLD.candidate_profile_version_id OR NEW.project_id<>OLD.project_id
  OR NEW.candidate_profile_id<>OLD.candidate_profile_id OR NEW.project_participant_id<>OLD.project_participant_id
  OR NEW.owner_user_id<>OLD.owner_user_id OR NEW.created_by_user_id<>OLD.created_by_user_id
  OR NEW.created_at<>OLD.created_at OR NEW.status NOT IN ('DRAFT','PUBLISHED')
)
BEGIN SELECT RAISE(ABORT,'CandidateProfileVersion draft identity and owner are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_versions_publish_sequence
BEFORE UPDATE ON candidate_profile_versions WHEN OLD.status='DRAFT' AND NEW.status='PUBLISHED'
BEGIN
  SELECT CASE WHEN NEW.version_no<>(SELECT COALESCE(MAX(version_no),0)+1 FROM candidate_profile_versions
    WHERE candidate_profile_id=OLD.candidate_profile_id AND status='PUBLISHED')
    THEN RAISE(ABORT,'CandidateProfileVersion number must be sequential') END;
  SELECT CASE WHEN NEW.published_by_user_id<>OLD.owner_user_id
    THEN RAISE(ABORT,'only the CandidateProfile owner may publish until Delegation is implemented') END;
  SELECT CASE WHEN NOT EXISTS(
    SELECT 1 FROM candidate_profiles cp
    JOIN project_participants pp ON pp.project_id=cp.project_id
      AND pp.project_participant_id=cp.project_participant_id AND pp.user_id=cp.owner_user_id
    JOIN users u ON u.user_id=pp.user_id
    WHERE cp.project_id=OLD.project_id AND cp.candidate_profile_id=OLD.candidate_profile_id
      AND cp.ownership_status='CONFIRMED' AND pp.status='ACTIVE' AND pp.left_at IS NULL AND u.status='ACTIVE'
  ) THEN RAISE(ABORT,'CandidateProfile owner must remain active at publication') END;
END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_versions_published_immutable
BEFORE UPDATE ON candidate_profile_versions WHEN OLD.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published CandidateProfileVersions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_versions_published_no_delete
BEFORE DELETE ON candidate_profile_versions WHEN OLD.status='PUBLISHED'
BEGIN SELECT RAISE(ABORT,'published CandidateProfileVersions cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_values_insert_guard
BEFORE INSERT ON candidate_profile_values
WHEN NOT EXISTS(
  SELECT 1 FROM candidate_profile_versions v
   WHERE v.project_id=NEW.project_id AND v.candidate_profile_version_id=NEW.candidate_profile_version_id AND v.status='DRAFT'
) OR NOT EXISTS(
  SELECT 1 FROM property_definition_versions pv
  JOIN property_definitions p ON p.property_definition_id=pv.property_definition_id
   WHERE pv.property_definition_version_id=NEW.property_definition_version_id
     AND pv.status='PUBLISHED'
     AND (p.scope='GLOBAL' OR (p.scope='PROJECT' AND p.owner_project_id=NEW.project_id))
)
BEGIN SELECT RAISE(ABORT,'CandidateProfile value requires a draft and a published visible property definition'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_values_update_guard
BEFORE UPDATE ON candidate_profile_values
WHEN NOT EXISTS(SELECT 1 FROM candidate_profile_versions v WHERE v.project_id=OLD.project_id AND v.candidate_profile_version_id=OLD.candidate_profile_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published CandidateProfile values are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_values_delete_guard
BEFORE DELETE ON candidate_profile_values
WHEN NOT EXISTS(SELECT 1 FROM candidate_profile_versions v WHERE v.project_id=OLD.project_id AND v.candidate_profile_version_id=OLD.candidate_profile_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published CandidateProfile values cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_source_bindings_insert_guard
BEFORE INSERT ON candidate_profile_source_bindings
WHEN NOT EXISTS(
  SELECT 1 FROM candidate_profile_versions v
   WHERE v.project_id=NEW.project_id AND v.candidate_profile_version_id=NEW.candidate_profile_version_id
     AND v.project_participant_id=NEW.project_participant_id AND v.status='DRAFT'
) OR (
  NEW.source_role='MEASURED_FACT' AND NOT EXISTS(
    SELECT 1 FROM measurement_records m
     WHERE m.project_id=NEW.project_id AND m.contribution_input_id=NEW.contribution_input_id
       AND m.measurement_record_id=NEW.measurement_record_id
       AND m.method_version_id=NEW.method_version_id AND m.status='CURRENT'
  )
) OR NOT EXISTS(
  SELECT 1 FROM property_definition_versions pv
  JOIN property_definitions p ON p.property_definition_id=pv.property_definition_id
   WHERE pv.property_definition_version_id=NEW.property_definition_version_id
     AND pv.status='PUBLISHED'
     AND (p.scope='GLOBAL' OR (p.scope='PROJECT' AND p.owner_project_id=NEW.project_id))
)
BEGIN SELECT RAISE(ABORT,'CandidateProfile source binding scope, property, or measurement state is invalid'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_source_bindings_update_guard
BEFORE UPDATE ON candidate_profile_source_bindings
WHEN NOT EXISTS(SELECT 1 FROM candidate_profile_versions v WHERE v.project_id=OLD.project_id AND v.candidate_profile_version_id=OLD.candidate_profile_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published CandidateProfile source bindings are immutable'); END;
CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_source_bindings_delete_guard
BEFORE DELETE ON candidate_profile_source_bindings
WHEN NOT EXISTS(SELECT 1 FROM candidate_profile_versions v WHERE v.project_id=OLD.project_id AND v.candidate_profile_version_id=OLD.candidate_profile_version_id AND v.status='DRAFT')
BEGIN SELECT RAISE(ABORT,'published CandidateProfile source bindings cannot be deleted'); END;

CREATE TRIGGER IF NOT EXISTS trg_candidate_profile_versions_publish_bindings_complete
BEFORE UPDATE ON candidate_profile_versions WHEN OLD.status='DRAFT' AND NEW.status='PUBLISHED'
BEGIN
  SELECT CASE WHEN EXISTS(
    SELECT 1 FROM candidate_profile_values v
     WHERE v.project_id=OLD.project_id AND v.candidate_profile_version_id=OLD.candidate_profile_version_id
       AND ((v.value_state='NOT_PROVIDED' AND EXISTS(
         SELECT 1 FROM candidate_profile_source_bindings b
          WHERE b.project_id=v.project_id AND b.candidate_profile_version_id=v.candidate_profile_version_id
            AND b.property_definition_version_id=v.property_definition_version_id
            AND b.source_role IN ('DECLARATION','MEASURED_FACT')
       )) OR (v.value_state='DECLARED' AND v.provenance='DIRECT_DECLARATION' AND EXISTS(
         SELECT 1 FROM candidate_profile_source_bindings b
          WHERE b.project_id=v.project_id AND b.candidate_profile_version_id=v.candidate_profile_version_id
            AND b.property_definition_version_id=v.property_definition_version_id
            AND b.source_role IN ('DECLARATION','MEASURED_FACT')
       )) OR (v.value_state='DECLARED' AND v.provenance='CONTRIBUTION_INPUT' AND NOT EXISTS(
         SELECT 1 FROM candidate_profile_source_bindings b
          WHERE b.project_id=v.project_id AND b.candidate_profile_version_id=v.candidate_profile_version_id
            AND b.property_definition_version_id=v.property_definition_version_id
            AND b.source_role IN ('DECLARATION','MEASURED_FACT')
       )))
  ) THEN RAISE(ABORT,'CandidateProfile value provenance and source bindings disagree') END;
END;


-- Matching Session references are resolved against canonical, published version
-- aggregates. Opaque UUID pins are never accepted as proof of same-project ownership.
CREATE TRIGGER IF NOT EXISTS trg_matching_session_validate_version_pins
BEFORE INSERT ON matching_sessions
WHEN NOT EXISTS(
  SELECT 1
    FROM requirement_versions rv
    JOIN role_template_versions rtv
      ON rtv.role_template_id=rv.role_template_id
     AND rtv.role_template_version_id=rv.role_template_version_id
    JOIN candidate_profile_versions cpv
      ON cpv.project_id=rv.project_id
   WHERE rv.project_id=NEW.project_id
     AND rv.requirement_version_id=NEW.requirements_version_id
     AND rv.status='PUBLISHED'
     AND rtv.role_template_version_id=NEW.role_template_version_id
     AND rtv.status='PUBLISHED'
     AND cpv.candidate_profile_version_id=NEW.candidate_profile_version_id
     AND cpv.status='PUBLISHED'
)
BEGIN SELECT RAISE(ABORT,'Matching Session requires published same-project RequirementVersion, CandidateProfileVersion and RoleTemplateVersion pins'); END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_validate_successor
BEFORE INSERT ON matching_sessions
WHEN NEW.supersedes_session_id IS NOT NULL AND NOT EXISTS(
  SELECT 1
    FROM matching_sessions prior
    JOIN candidate_profile_versions prior_cpv
      ON prior_cpv.candidate_profile_version_id=prior.candidate_profile_version_id
    JOIN candidate_profile_versions next_cpv
      ON next_cpv.candidate_profile_version_id=NEW.candidate_profile_version_id
   WHERE prior.project_id=NEW.project_id
     AND prior.matching_session_id=NEW.supersedes_session_id
     AND prior.status IN ('STALE','COMPLETED')
     AND prior_cpv.project_participant_id=next_cpv.project_participant_id
     AND NOT (
       prior.status='STALE'
       AND prior.stale_source_type IN ('CONTRIBUTION_INPUT','CONTRIBUTION_INPUT_VALUE','MEASUREMENT_RECORD')
       AND prior.candidate_profile_version_id=NEW.candidate_profile_version_id
     )
)
BEGIN SELECT RAISE(ABORT,'Matching Session successor must follow a stale/completed predecessor for the same candidate participant and refresh changed source versions'); END;

CREATE TABLE IF NOT EXISTS matching_session_events (
  matching_session_event_id BLOB NOT NULL CHECK(typeof(matching_session_event_id)='blob' AND length(matching_session_event_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  matching_session_id BLOB NOT NULL CHECK(typeof(matching_session_id)='blob' AND length(matching_session_id)=16),
  sequence_no INTEGER NOT NULL CHECK(sequence_no>0),
  event_type TEXT COLLATE BINARY NOT NULL CHECK(event_type IN ('CREATED','STATUS_CHANGED','SOURCE_INVALIDATED','SUPERSEDED','EVALUATED')),
  source_type TEXT COLLATE BINARY CHECK(source_type IS NULL OR source_type IN
    ('CONTRIBUTION_INPUT','CONTRIBUTION_INPUT_VALUE','MEASUREMENT_RECORD','EVIDENCE_ATTACHMENT','VERIFICATION_RECORD')),
  source_id BLOB CHECK(source_id IS NULL OR (typeof(source_id)='blob' AND length(source_id)=16)),
  details_json TEXT NOT NULL DEFAULT '{}' CHECK(json_valid(details_json) AND json_type(details_json)='object'),
  created_at TEXT NOT NULL CHECK(length(created_at)=27 AND created_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(created_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(created_at,1,19))=substr(created_at,1,19)),
  PRIMARY KEY(matching_session_event_id),
  UNIQUE(project_id,matching_session_id,sequence_no),
  FOREIGN KEY(project_id,matching_session_id) REFERENCES matching_sessions(project_id,matching_session_id),
  CHECK((source_type IS NULL AND source_id IS NULL) OR (source_type IS NOT NULL AND source_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS ix_matching_session_events_order
  ON matching_session_events(project_id,matching_session_id,sequence_no);

CREATE TRIGGER IF NOT EXISTS trg_matching_session_events_no_update
BEFORE UPDATE ON matching_session_events
BEGIN SELECT RAISE(ABORT,'Matching Session events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS trg_matching_session_events_no_delete
BEFORE DELETE ON matching_session_events
BEGIN SELECT RAISE(ABORT,'Matching Session events are append-only'); END;

CREATE TABLE IF NOT EXISTS matching_session_evaluations (
  matching_session_evaluation_id BLOB NOT NULL CHECK(typeof(matching_session_evaluation_id)='blob' AND length(matching_session_evaluation_id)=16),
  project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
  matching_session_id BLOB NOT NULL CHECK(typeof(matching_session_id)='blob' AND length(matching_session_id)=16),
  evaluation_no INTEGER NOT NULL CHECK(evaluation_no>0),
  result_json TEXT NOT NULL CHECK(
    json_valid(result_json) AND json_type(result_json)='object'
    AND json_type(result_json,'$.properties')='array'
    AND json_type(result_json,'$.eligible') IN ('true','false')
    AND json_type(result_json,'$.contract_ready') IN ('true','false')
    AND json_type(result_json,'$.blocking_properties')='array'
    AND json_type(result_json,'$.unresolved_contractual_properties')='array'
    AND json_type(result_json,'$.unresolved_mandatory_properties')='array'
    AND json_type(result_json,'$.contractual_properties')='array'
  ),
  evaluated_by_user_id BLOB NOT NULL CHECK(typeof(evaluated_by_user_id)='blob' AND length(evaluated_by_user_id)=16),
  evaluated_at TEXT NOT NULL CHECK(length(evaluated_at)=27 AND evaluated_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9][0-9][0-9][0-9][0-9]Z' AND substr(evaluated_at,1,4)>='1000' AND strftime('%Y-%m-%dT%H:%M:%S',substr(evaluated_at,1,19))=substr(evaluated_at,1,19)),
  PRIMARY KEY(matching_session_evaluation_id),
  UNIQUE(project_id,matching_session_id,evaluation_no),
  FOREIGN KEY(project_id,matching_session_id) REFERENCES matching_sessions(project_id,matching_session_id),
  FOREIGN KEY(evaluated_by_user_id) REFERENCES users(user_id)
);

CREATE INDEX IF NOT EXISTS ix_matching_session_evaluations_order
  ON matching_session_evaluations(project_id,matching_session_id,evaluation_no);

CREATE TRIGGER IF NOT EXISTS trg_matching_session_evaluations_insert_guard
BEFORE INSERT ON matching_session_evaluations
WHEN NOT EXISTS(
  SELECT 1 FROM matching_sessions s
   WHERE s.project_id=NEW.project_id
     AND s.matching_session_id=NEW.matching_session_id
     AND s.status IN ('BLOCKED_EVIDENCE','ACTIVE')
     AND NEW.evaluated_at>=s.created_at
     AND NEW.evaluation_no=(
       SELECT COALESCE(MAX(e.evaluation_no),0)+1
         FROM matching_session_evaluations e
        WHERE e.project_id=NEW.project_id AND e.matching_session_id=NEW.matching_session_id
     )
)
BEGIN
  SELECT RAISE(ABORT,'evaluation snapshot requires a live session and the next per-session sequence');
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_evaluations_no_update
BEFORE UPDATE ON matching_session_evaluations
BEGIN SELECT RAISE(ABORT,'Matching Session evaluation snapshots are immutable'); END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_evaluations_no_delete
BEFORE DELETE ON matching_session_evaluations
BEGIN SELECT RAISE(ABORT,'Matching Session evaluation snapshots are append-only'); END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_evaluation_event
AFTER INSERT ON matching_session_evaluations
BEGIN
  INSERT INTO matching_session_events
    (matching_session_event_id,project_id,matching_session_id,sequence_no,event_type,details_json,created_at)
  VALUES(
    randomblob(16),NEW.project_id,NEW.matching_session_id,
    (SELECT COALESCE(MAX(sequence_no),0)+1 FROM matching_session_events
      WHERE project_id=NEW.project_id AND matching_session_id=NEW.matching_session_id),
    'EVALUATED',
    json_object('evaluation_id',hex(NEW.matching_session_evaluation_id),
                'evaluation_no',NEW.evaluation_no,
                'evaluated_by_user_id',hex(NEW.evaluated_by_user_id)),
    NEW.evaluated_at
  );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_event_created
AFTER INSERT ON matching_sessions
BEGIN
  INSERT INTO matching_session_events
    (matching_session_event_id,project_id,matching_session_id,sequence_no,event_type,details_json,created_at)
  VALUES(
    randomblob(16),NEW.project_id,NEW.matching_session_id,
    COALESCE((SELECT MAX(sequence_no)+1 FROM matching_session_events WHERE project_id=NEW.project_id AND matching_session_id=NEW.matching_session_id),1),'CREATED',
    json_object('requirements_version_id',hex(NEW.requirements_version_id),
                'candidate_profile_version_id',hex(NEW.candidate_profile_version_id),
                'role_template_version_id',hex(NEW.role_template_version_id)),
    NEW.created_at
  );
  INSERT INTO matching_session_events
    (matching_session_event_id,project_id,matching_session_id,sequence_no,event_type,details_json,created_at)
  SELECT randomblob(16),NEW.project_id,NEW.matching_session_id,
         (SELECT MAX(sequence_no)+1 FROM matching_session_events WHERE project_id=NEW.project_id AND matching_session_id=NEW.matching_session_id),'SUPERSEDED',
         json_object('supersedes_session_id',hex(NEW.supersedes_session_id)),NEW.created_at
   WHERE NEW.supersedes_session_id IS NOT NULL;
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_session_event_status
AFTER UPDATE OF status ON matching_sessions
WHEN OLD.status<>NEW.status
BEGIN
  INSERT INTO matching_session_events
    (matching_session_event_id,project_id,matching_session_id,sequence_no,event_type,source_type,source_id,details_json,created_at)
  VALUES(
    randomblob(16),NEW.project_id,NEW.matching_session_id,
    COALESCE((SELECT MAX(sequence_no)+1 FROM matching_session_events WHERE project_id=NEW.project_id AND matching_session_id=NEW.matching_session_id),1),
    CASE WHEN NEW.status='STALE' THEN 'SOURCE_INVALIDATED' ELSE 'STATUS_CHANGED' END,
    NEW.stale_source_type,NEW.stale_source_id,
    json_object('from',OLD.status,'to',NEW.status),
    NEW.updated_at
  );
END;

-- Source changes invalidate every active session whose immutable profile snapshot
-- is bound to the changed input/value/measurement. The UPDATE and event append
-- happen inside the same SQLite transaction as the source mutation.
CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_update
AFTER UPDATE OF project_id,project_participant_id,agreement_contribution_rule_id,contribution_type_id,
                input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json
ON contribution_inputs
WHEN OLD.project_id IS NOT NEW.project_id
  OR OLD.project_participant_id IS NOT NEW.project_participant_id
  OR OLD.agreement_contribution_rule_id IS NOT NEW.agreement_contribution_rule_id
  OR OLD.contribution_type_id IS NOT NEW.contribution_type_id
  OR OLD.input_kind IS NOT NEW.input_kind
  OR OLD.description IS NOT NEW.description
  OR OLD.occurred_at IS NOT NEW.occurred_at
  OR OLD.submitted_at IS NOT NEW.submitted_at
  OR OLD.submitted_by_user_id IS NOT NEW.submitted_by_user_id
  OR OLD.status IS NOT NEW.status
  OR OLD.parameters_json IS NOT NEW.parameters_json
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='CONTRIBUTION_INPUT',
         stale_source_id=NEW.contribution_input_id,updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=OLD.project_id
         AND b.contribution_input_id=OLD.contribution_input_id
         AND b.project_id=matching_sessions.project_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_delete
AFTER DELETE ON contribution_inputs
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='CONTRIBUTION_INPUT',
         stale_source_id=OLD.contribution_input_id,updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=OLD.project_id
         AND b.contribution_input_id=OLD.contribution_input_id
         AND b.project_id=matching_sessions.project_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_value_update
AFTER UPDATE OF contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code
ON contribution_input_values
WHEN OLD.contribution_input_value_id IS NOT NEW.contribution_input_value_id
  OR OLD.contribution_input_id IS NOT NEW.contribution_input_id
  OR OLD.value IS NOT NEW.value
  OR OLD.unit IS NOT NEW.unit
  OR OLD.value_role IS NOT NEW.value_role
  OR OLD.currency_code IS NOT NEW.currency_code
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='CONTRIBUTION_INPUT_VALUE',
         stale_source_id=NEW.contribution_input_value_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.contribution_input_id=OLD.contribution_input_id
         AND b.contribution_input_value_id=OLD.contribution_input_value_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_value_delete
AFTER DELETE ON contribution_input_values
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='CONTRIBUTION_INPUT_VALUE',
         stale_source_id=OLD.contribution_input_value_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.contribution_input_id=OLD.contribution_input_id
         AND b.contribution_input_value_id=OLD.contribution_input_value_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_measurement_update
AFTER UPDATE OF project_id,contribution_input_id,method_version_id,measured_value,unit,
                measured_at,recorded_at,status,created_by_user_id,supersedes_measurement_record_id
ON measurement_records
WHEN OLD.project_id IS NOT NEW.project_id
  OR OLD.contribution_input_id IS NOT NEW.contribution_input_id
  OR OLD.method_version_id IS NOT NEW.method_version_id
  OR OLD.measured_value IS NOT NEW.measured_value
  OR OLD.unit IS NOT NEW.unit
  OR OLD.measured_at IS NOT NEW.measured_at
  OR OLD.recorded_at IS NOT NEW.recorded_at
  OR OLD.status IS NOT NEW.status
  OR OLD.created_by_user_id IS NOT NEW.created_by_user_id
  OR OLD.supersedes_measurement_record_id IS NOT NEW.supersedes_measurement_record_id
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='MEASUREMENT_RECORD',
         stale_source_id=NEW.measurement_record_id,updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=OLD.project_id
         AND b.measurement_record_id=OLD.measurement_record_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_measurement_delete
AFTER DELETE ON measurement_records
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='MEASUREMENT_RECORD',
         stale_source_id=OLD.measurement_record_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=OLD.project_id
         AND b.measurement_record_id=OLD.measurement_record_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_evidence_insert
AFTER INSERT ON contribution_input_evidence
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='EVIDENCE_ATTACHMENT',
         stale_source_id=NEW.evidence_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=NEW.project_id
         AND b.contribution_input_id=NEW.contribution_input_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_evidence_delete
AFTER DELETE ON contribution_input_evidence
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='EVIDENCE_ATTACHMENT',
         stale_source_id=OLD.evidence_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=OLD.project_id
         AND b.contribution_input_id=OLD.contribution_input_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_input_evidence_update
AFTER UPDATE OF contribution_input_evidence_id,project_id,contribution_input_id,evidence_id,relation_description
ON contribution_input_evidence
WHEN OLD.contribution_input_evidence_id IS NOT NEW.contribution_input_evidence_id
  OR OLD.project_id IS NOT NEW.project_id
  OR OLD.contribution_input_id IS NOT NEW.contribution_input_id
  OR OLD.evidence_id IS NOT NEW.evidence_id
  OR OLD.relation_description IS NOT NEW.relation_description
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='EVIDENCE_ATTACHMENT',
         stale_source_id=CASE WHEN OLD.evidence_id IS NOT NEW.evidence_id
                              THEN OLD.evidence_id ELSE NEW.evidence_id END,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
         AND ((b.project_id=OLD.project_id AND b.contribution_input_id=OLD.contribution_input_id)
           OR (b.project_id=NEW.project_id AND b.contribution_input_id=NEW.contribution_input_id))
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_measurement_evidence_insert
AFTER INSERT ON measurement_evidence
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='EVIDENCE_ATTACHMENT',
         stale_source_id=NEW.evidence_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=NEW.project_id
         AND b.measurement_record_id=NEW.measurement_record_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_measurement_evidence_delete
AFTER DELETE ON measurement_evidence
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='EVIDENCE_ATTACHMENT',
         stale_source_id=OLD.evidence_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.project_id=OLD.project_id
         AND b.measurement_record_id=OLD.measurement_record_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_measurement_evidence_update
AFTER UPDATE OF measurement_evidence_id,project_id,measurement_record_id,evidence_id,relation_description
ON measurement_evidence
WHEN OLD.measurement_evidence_id IS NOT NEW.measurement_evidence_id
  OR OLD.project_id IS NOT NEW.project_id
  OR OLD.measurement_record_id IS NOT NEW.measurement_record_id
  OR OLD.evidence_id IS NOT NEW.evidence_id
  OR OLD.relation_description IS NOT NEW.relation_description
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='EVIDENCE_ATTACHMENT',
         stale_source_id=CASE WHEN OLD.evidence_id IS NOT NEW.evidence_id
                              THEN OLD.evidence_id ELSE NEW.evidence_id END,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM candidate_profile_source_bindings b
       WHERE b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
         AND ((b.project_id=OLD.project_id AND b.measurement_record_id=OLD.measurement_record_id)
           OR (b.project_id=NEW.project_id AND b.measurement_record_id=NEW.measurement_record_id))
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_verification_insert
AFTER INSERT ON verification_records
WHEN NEW.record_status='CURRENT'
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='VERIFICATION_RECORD',
         stale_source_id=NEW.verification_record_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM contribution_inputs i
       JOIN candidate_profile_source_bindings b
         ON b.project_id=i.project_id AND b.contribution_input_id=i.contribution_input_id
       WHERE i.contribution_input_id=NEW.contribution_input_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_verification_update
AFTER UPDATE OF verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment,supersedes_verification_id
ON verification_records
WHEN (NEW.record_status='CURRENT' OR OLD.record_status='CURRENT') AND (
     OLD.verification_record_id IS NOT NEW.verification_record_id
  OR OLD.contribution_input_id IS NOT NEW.contribution_input_id
  OR OLD.result IS NOT NEW.result
  OR OLD.record_status IS NOT NEW.record_status
  OR OLD.verified_by_participant_id IS NOT NEW.verified_by_participant_id
  OR OLD.verified_by_user_id IS NOT NEW.verified_by_user_id
  OR OLD.verified_at IS NOT NEW.verified_at
  OR OLD.comment IS NOT NEW.comment
  OR OLD.supersedes_verification_id IS NOT NEW.supersedes_verification_id
)
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='VERIFICATION_RECORD',
         stale_source_id=NEW.verification_record_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM contribution_inputs i
       JOIN candidate_profile_source_bindings b
         ON b.project_id=i.project_id AND b.contribution_input_id=i.contribution_input_id
       WHERE i.contribution_input_id=OLD.contribution_input_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

CREATE TRIGGER IF NOT EXISTS trg_matching_stale_on_verification_delete
AFTER DELETE ON verification_records
WHEN OLD.record_status='CURRENT'
BEGIN
  UPDATE matching_sessions
     SET status='STALE',stale_source_type='VERIFICATION_RECORD',
         stale_source_id=OLD.verification_record_id,
         updated_at=strftime('%Y-%m-%dT%H:%M:%f','now')||'000Z'
   WHERE status='ACTIVE'
     AND EXISTS(
       SELECT 1 FROM contribution_inputs i
       JOIN candidate_profile_source_bindings b
         ON b.project_id=i.project_id AND b.contribution_input_id=i.contribution_input_id
       WHERE i.contribution_input_id=OLD.contribution_input_id
         AND b.candidate_profile_version_id=matching_sessions.candidate_profile_version_id
         AND b.project_id=matching_sessions.project_id
     );
END;

