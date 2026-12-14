PRAGMA foreign_keys = ON;

CREATE TABLE workspace (
  workspace_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE app_user (
  user_id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  email TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE workspace_member (
  workspace_member_id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspace(workspace_id),
  user_id TEXT NOT NULL REFERENCES app_user(user_id),
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','left')),
  joined_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  left_at TEXT,
  CHECK ((status='active' AND left_at IS NULL) OR status='left')
);
CREATE UNIQUE INDEX ux_workspace_member_active
  ON workspace_member(workspace_id,user_id) WHERE status='active';

CREATE TABLE project (
  project_id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspace(workspace_id),
  name TEXT NOT NULL,
  description TEXT,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','completed','archived')),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE project_participant (
  project_participant_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES project(project_id),
  user_id TEXT NOT NULL REFERENCES app_user(user_id),
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','left')),
  joined_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  left_at TEXT,
  CHECK ((status='active' AND left_at IS NULL) OR status='left')
);
CREATE UNIQUE INDEX ux_project_participant_active
  ON project_participant(project_id,user_id) WHERE status='active';

CREATE TABLE project_role (
  project_role_id TEXT PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL
);

CREATE TABLE project_role_assignment (
  project_role_assignment_id TEXT PRIMARY KEY,
  project_participant_id TEXT NOT NULL REFERENCES project_participant(project_participant_id),
  project_role_id TEXT NOT NULL REFERENCES project_role(project_role_id),
  valid_from TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  valid_to TEXT
);

CREATE TABLE audit_event (
  audit_event_id TEXT PRIMARY KEY,
  workspace_id TEXT REFERENCES workspace(workspace_id),
  project_id TEXT REFERENCES project(project_id),
  actor_user_id TEXT REFERENCES app_user(user_id),
  action_code TEXT NOT NULL,
  object_type TEXT NOT NULL,
  object_id TEXT,
  details_json TEXT,
  occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

INSERT INTO project_role(project_role_id,code,name) VALUES
 ('role-founder','FOUNDER','Founder'),
 ('role-contributor','CONTRIBUTOR','Contributor'),
 ('role-reviewer','REVIEWER','Reviewer');
