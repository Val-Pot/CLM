-- CLM MySQL 8.4 Reviewer schema smoke fixture
-- TEST ONLY. This is not a production migration and is not a complete CLM schema.
-- Run against a disposable MySQL 8.4 LTS instance with InnoDB and strict SQL mode.
-- The script creates a dedicated schema and intentionally does not DROP anything.
-- To rerun from scratch, remove the disposable schema manually after preserving any evidence.
--
-- This fixture isolates the declarative same-Project FK chain:
-- Project -> ProjectParticipant / WorkItem -> WorkLog -> WorkLogCorrection
-- -> WorkLogCorrectionReviewerAssignment.
-- Nonessential business columns, ACL, AuditEvent, role history, ReviewItems,
-- lock registry, and domain-command checks are intentionally outside this fixture.

CREATE DATABASE IF NOT EXISTS clm_mysql84_reviewer_smoke
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

USE clm_mysql84_reviewer_smoke;

SET SESSION time_zone = '+00:00';
SET SESSION sql_mode = 'STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION';
SET SESSION foreign_key_checks = 1;

CREATE TABLE projects (
  project_id BINARY(16) NOT NULL,
  PRIMARY KEY (project_id)
) ENGINE = InnoDB;

CREATE TABLE project_participants (
  project_participant_id BINARY(16) NOT NULL,
  project_id BINARY(16) NOT NULL,
  PRIMARY KEY (project_participant_id),
  UNIQUE KEY uq_project_participants_scope_id
    (project_id, project_participant_id),
  CONSTRAINT fk_project_participants_project
    FOREIGN KEY (project_id) REFERENCES projects (project_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE = InnoDB;

CREATE TABLE work_items (
  work_item_id BINARY(16) NOT NULL,
  project_id BINARY(16) NOT NULL,
  PRIMARY KEY (work_item_id),
  UNIQUE KEY uq_work_items_scope_id (project_id, work_item_id),
  CONSTRAINT fk_work_items_project
    FOREIGN KEY (project_id) REFERENCES projects (project_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE = InnoDB;

CREATE TABLE work_logs (
  work_log_id BINARY(16) NOT NULL,
  project_id BINARY(16) NOT NULL,
  project_participant_id BINARY(16) NOT NULL,
  work_item_id BINARY(16) NULL,
  started_at DATETIME(6) NOT NULL,
  PRIMARY KEY (work_log_id),
  UNIQUE KEY uq_work_logs_scope_id (project_id, work_log_id),
  KEY ix_work_logs_participant (project_id, project_participant_id),
  KEY ix_work_logs_work_item (project_id, work_item_id),
  CONSTRAINT fk_work_logs_project
    FOREIGN KEY (project_id) REFERENCES projects (project_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_work_logs_participant
    FOREIGN KEY (project_id, project_participant_id)
    REFERENCES project_participants (project_id, project_participant_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_work_logs_work_item
    FOREIGN KEY (project_id, work_item_id)
    REFERENCES work_items (project_id, work_item_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE = InnoDB;

CREATE TABLE work_log_corrections (
  work_log_correction_id BINARY(16) NOT NULL,
  project_id BINARY(16) NOT NULL,
  source_work_log_id BINARY(16) NOT NULL,
  replacement_work_log_id BINARY(16) NULL,
  correction_type VARCHAR(16)
    CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  corrected_at DATETIME(6) NOT NULL,
  PRIMARY KEY (work_log_correction_id),
  UNIQUE KEY uq_work_log_corrections_scope_id
    (project_id, work_log_correction_id),
  UNIQUE KEY uq_work_log_corrections_source (source_work_log_id),
  UNIQUE KEY uq_work_log_corrections_replacement (replacement_work_log_id),
  KEY ix_work_log_corrections_source_scope (project_id, source_work_log_id),
  KEY ix_work_log_corrections_replacement_scope
    (project_id, replacement_work_log_id),
  CONSTRAINT chk_work_log_correction_type_replacement
    CHECK (
      (correction_type = 'REPLACE'
        AND replacement_work_log_id IS NOT NULL
        AND replacement_work_log_id <> source_work_log_id)
      OR
      (correction_type = 'CANCEL'
        AND replacement_work_log_id IS NULL)
    ),
  CONSTRAINT fk_work_log_corrections_project
    FOREIGN KEY (project_id) REFERENCES projects (project_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_work_log_corrections_source
    FOREIGN KEY (project_id, source_work_log_id)
    REFERENCES work_logs (project_id, work_log_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_work_log_corrections_replacement
    FOREIGN KEY (project_id, replacement_work_log_id)
    REFERENCES work_logs (project_id, work_log_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE = InnoDB;

CREATE TABLE work_log_correction_reviewer_assignments (
  work_log_correction_reviewer_assignment_id BINARY(16) NOT NULL,
  project_id BINARY(16) NOT NULL,
  work_log_correction_id BINARY(16) NOT NULL,
  reviewer_project_participant_id BINARY(16) NOT NULL,
  assigned_by_project_participant_id BINARY(16) NOT NULL,
  assigned_at DATETIME(6) NOT NULL,
  assignment_reason TEXT NOT NULL,
  revoked_at DATETIME(6) NULL,
  revoked_by_project_participant_id BINARY(16) NULL,
  revocation_reason TEXT NULL,
  active_correction_id BINARY(16)
    GENERATED ALWAYS AS (
      CASE
        WHEN revoked_at IS NULL THEN work_log_correction_id
        ELSE NULL
      END
    ) STORED,
  PRIMARY KEY (work_log_correction_reviewer_assignment_id),
  UNIQUE KEY uq_reviewer_assignments_scope_id
    (project_id, work_log_correction_reviewer_assignment_id),
  UNIQUE KEY uq_reviewer_assignment_active_correction
    (active_correction_id),
  KEY ix_reviewer_assignment_reviewer
    (reviewer_project_participant_id, revoked_at, assigned_at),
  KEY ix_reviewer_assignment_assigner
    (assigned_by_project_participant_id, assigned_at),
  KEY ix_reviewer_assignment_correction
    (work_log_correction_id, assigned_at),
  CONSTRAINT chk_reviewer_assignment_revocation_all_or_none
    CHECK (
      (revoked_at IS NULL
        AND revoked_by_project_participant_id IS NULL
        AND revocation_reason IS NULL)
      OR
      (revoked_at IS NOT NULL
        AND revoked_by_project_participant_id IS NOT NULL
        AND revocation_reason IS NOT NULL
        AND revoked_at > assigned_at)
    ),
  CONSTRAINT fk_reviewer_assignment_project
    FOREIGN KEY (project_id) REFERENCES projects (project_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_reviewer_assignment_correction
    FOREIGN KEY (project_id, work_log_correction_id)
    REFERENCES work_log_corrections
      (project_id, work_log_correction_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_reviewer_assignment_reviewer
    FOREIGN KEY (project_id, reviewer_project_participant_id)
    REFERENCES project_participants
      (project_id, project_participant_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_reviewer_assignment_assigner
    FOREIGN KEY (project_id, assigned_by_project_participant_id)
    REFERENCES project_participants
      (project_id, project_participant_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_reviewer_assignment_revoker
    FOREIGN KEY (project_id, revoked_by_project_participant_id)
    REFERENCES project_participants
      (project_id, project_participant_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE = InnoDB;

-- Fixture metadata: record the exact server patch used for the run.
SELECT VERSION() AS mysql_version,
       @@version_comment AS version_comment,
       @@sql_mode AS sql_mode,
       @@foreign_key_checks AS foreign_key_checks,
       @@session.time_zone AS session_time_zone;

-- Inspect actual definitions after successful creation.
SHOW CREATE TABLE project_participants;
SHOW CREATE TABLE work_items;
SHOW CREATE TABLE work_logs;
SHOW CREATE TABLE work_log_corrections;
SHOW CREATE TABLE work_log_correction_reviewer_assignments;

-- Verify CHECK enforcement state. Every returned CHECK row must have ENFORCED = 'YES'.
SELECT TABLE_NAME, CONSTRAINT_NAME, ENFORCED
FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND CONSTRAINT_TYPE = 'CHECK'
ORDER BY TABLE_NAME, CONSTRAINT_NAME;
