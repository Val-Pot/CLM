-- CLM self-pilot bootstrap seed
-- Apply only after migrations 0001, 0002 and 0003.
-- Creates the confirmed initial entities only; does not create an Agreement or a contribution.
-- Idempotent for these fixed IDs. Review IDs before applying to a non-empty database.

PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

INSERT OR IGNORE INTO workspace (workspace_id, name)
VALUES ('ws-clm-self-pilot', 'CLM');

INSERT OR IGNORE INTO app_user (user_id, display_name)
VALUES ('user-val', 'Val');

INSERT OR IGNORE INTO project (project_id, workspace_id, name, description)
VALUES (
  'project-clm',
  'ws-clm-self-pilot',
  'CLM',
  'Разработка и проверка SaaS-платформы CLM на реальных проектах'
);

INSERT OR IGNORE INTO project_participant (
  project_participant_id, project_id, user_id
)
VALUES ('participant-val-clm', 'project-clm', 'user-val');

INSERT OR IGNORE INTO project_role_assignment (
  project_role_assignment_id, project_participant_id, project_role_id
)
VALUES ('role-assignment-val-founder', 'participant-val-clm', 'role-founder');

-- WorkspaceMember is intentionally not inserted:
-- WorkspaceMember and ProjectParticipant are independent relationships.
-- The self-pilot plan requires project participation and Founder role;
-- it does not establish workspace membership as an automatic prerequisite.

COMMIT;

-- Verify the resulting bootstrap records.
SELECT w.workspace_id, w.name AS workspace_name,
       p.project_id, p.name AS project_name,
       u.user_id, u.display_name,
       pp.project_participant_id,
       pr.code AS project_role
FROM workspace w
JOIN project p ON p.workspace_id = w.workspace_id
JOIN project_participant pp ON pp.project_id = p.project_id
JOIN app_user u ON u.user_id = pp.user_id
JOIN project_role_assignment pra ON pra.project_participant_id = pp.project_participant_id
JOIN project_role pr ON pr.project_role_id = pra.project_role_id
WHERE w.workspace_id = 'ws-clm-self-pilot'
  AND p.project_id = 'project-clm'
  AND u.user_id = 'user-val';
