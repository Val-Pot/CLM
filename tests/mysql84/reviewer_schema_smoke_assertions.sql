-- Negative assertions for reviewer_schema_smoke_fixture.sql + reviewer_schema_smoke_seed.sql.
-- TEST ONLY. Run against the disposable clm_mysql84_reviewer_smoke schema.
USE clm_mysql84_reviewer_smoke;
SET SESSION time_zone = '+00:00';
SET SESSION sql_mode = 'STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION';
SET SESSION foreign_key_checks = 1;

DELIMITER $$

CREATE PROCEDURE assert_reviewer_smoke_metadata()
BEGIN
  DECLARE n INT DEFAULT 0;
  DECLARE generated_extra VARCHAR(255);
  SELECT COUNT(*) INTO n
  FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
  WHERE CONSTRAINT_SCHEMA = DATABASE()
    AND CONSTRAINT_TYPE = 'CHECK'
    AND ENFORCED <> 'YES';
  IF n <> 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'A CHECK constraint is not enforced';
  END IF;

  SELECT EXTRA INTO generated_extra
  FROM INFORMATION_SCHEMA.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'work_log_correction_reviewer_assignments'
    AND COLUMN_NAME = 'active_correction_id';
  IF generated_extra NOT LIKE '%STORED GENERATED%' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'active_correction_id is not STORED GENERATED';
  END IF;

  SELECT COUNT(*) INTO n
  FROM INFORMATION_SCHEMA.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'work_log_correction_reviewer_assignments'
    AND INDEX_NAME = 'uq_reviewer_assignment_active_correction'
    AND NON_UNIQUE = 0;
  IF n = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Active correction unique key is missing';
  END IF;

  SELECT COUNT(*) INTO n FROM projects;
  IF n <> 2 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected project fixture count'; END IF;
  SELECT COUNT(*) INTO n FROM project_participants;
  IF n <> 4 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected participant fixture count'; END IF;
  SELECT COUNT(*) INTO n FROM work_logs;
  IF n <> 4 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected WorkLog fixture count'; END IF;
  SELECT COUNT(*) INTO n FROM work_log_corrections;
  IF n <> 3 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected correction fixture count'; END IF;
  SELECT COUNT(*) INTO n FROM work_log_correction_reviewer_assignments;
  IF n <> 4 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected assignment fixture count'; END IF;
  SELECT COUNT(*) INTO n FROM work_log_correction_reviewer_assignments WHERE revoked_at IS NULL;
  IF n <> 2 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Expected two active reviewer assignments'; END IF;
END$$

CREATE PROCEDURE expect_duplicate_active_assignment()
BEGIN
  DECLARE caught BOOL DEFAULT FALSE;
  DECLARE CONTINUE HANDLER FOR 1062 SET caught = TRUE;
  INSERT INTO work_log_correction_reviewer_assignments
    (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
     reviewer_project_participant_id, assigned_by_project_participant_id,
     assigned_at, assignment_reason)
  VALUES
    (UNHEX('0000000000000000000000000000A005'),
     UNHEX('00000000000000000000000000000001'),
     UNHEX('0000000000000000000000000000C001'),
     UNHEX('00000000000000000000000000000011'),
     UNHEX('00000000000000000000000000000012'),
     '2026-12-15 13:00:00.000000', 'Must fail: duplicate active assignment');
  IF NOT caught THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Duplicate active assignment was accepted';
  END IF;
END$$

CREATE PROCEDURE expect_partial_revocation_rejected()
BEGIN
  DECLARE caught BOOL DEFAULT FALSE;
  DECLARE CONTINUE HANDLER FOR 3819 SET caught = TRUE;
  INSERT INTO work_log_correction_reviewer_assignments
    (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
     reviewer_project_participant_id, assigned_by_project_participant_id,
     assigned_at, assignment_reason, revoked_at, revoked_by_project_participant_id,
     revocation_reason)
  VALUES
    (UNHEX('0000000000000000000000000000A006'),
     UNHEX('00000000000000000000000000000002'),
     UNHEX('0000000000000000000000000000C003'),
     UNHEX('00000000000000000000000000000021'),
     UNHEX('00000000000000000000000000000021'),
     '2026-12-15 13:00:00.000000', 'Must fail: partial revocation',
     '2026-12-15 13:10:00.000000', NULL, NULL);
  IF NOT caught THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Partial revocation metadata was accepted';
  END IF;
END$$

CREATE PROCEDURE expect_non_increasing_revocation_rejected()
BEGIN
  DECLARE caught BOOL DEFAULT FALSE;
  DECLARE CONTINUE HANDLER FOR 3819 SET caught = TRUE;
  INSERT INTO work_log_correction_reviewer_assignments
    (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
     reviewer_project_participant_id, assigned_by_project_participant_id,
     assigned_at, assignment_reason, revoked_at, revoked_by_project_participant_id,
     revocation_reason)
  VALUES
    (UNHEX('0000000000000000000000000000A007'),
     UNHEX('00000000000000000000000000000002'),
     UNHEX('0000000000000000000000000000C003'),
     UNHEX('00000000000000000000000000000021'),
     UNHEX('00000000000000000000000000000021'),
     '2026-12-15 13:00:00.000000', 'Must fail: invalid revocation order',
     '2026-12-15 12:59:59.999999',
     UNHEX('00000000000000000000000000000021'), 'Too early');
  IF NOT caught THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Non-increasing revocation timestamp was accepted';
  END IF;
END$$

CREATE PROCEDURE expect_cross_project_reviewer_rejected()
BEGIN
  DECLARE caught BOOL DEFAULT FALSE;
  DECLARE CONTINUE HANDLER FOR 1452 SET caught = TRUE;
  INSERT INTO work_log_correction_reviewer_assignments
    (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
     reviewer_project_participant_id, assigned_by_project_participant_id,
     assigned_at, assignment_reason)
  VALUES
    (UNHEX('0000000000000000000000000000A008'),
     UNHEX('00000000000000000000000000000001'),
     UNHEX('0000000000000000000000000000C003'),
     UNHEX('00000000000000000000000000000011'),
     UNHEX('00000000000000000000000000000012'),
     '2026-12-15 13:00:00.000000', 'Must fail: correction belongs to another Project');
  IF NOT caught THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Cross-Project ReviewerAssignment was accepted';
  END IF;
END$$

CREATE PROCEDURE expect_cross_project_replacement_rejected()
BEGIN
  DECLARE caught BOOL DEFAULT FALSE;
  DECLARE CONTINUE HANDLER FOR 1452 SET caught = TRUE;
  INSERT INTO work_log_corrections
    (work_log_correction_id, project_id, source_work_log_id,
     replacement_work_log_id, correction_type, corrected_at)
  VALUES
    (UNHEX('0000000000000000000000000000C004'),
     UNHEX('00000000000000000000000000000001'),
     UNHEX('00000000000000000000000000001002'),
     UNHEX('00000000000000000000000000002001'),
     'REPLACE', '2026-12-15 13:00:00.000000');
  IF NOT caught THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Cross-Project WorkLog replacement was accepted';
  END IF;
END$$

DELIMITER ;

CALL assert_reviewer_smoke_metadata();
CALL expect_duplicate_active_assignment();
CALL expect_partial_revocation_rejected();
CALL expect_non_increasing_revocation_rejected();
CALL expect_cross_project_reviewer_rejected();
CALL expect_cross_project_replacement_rejected();
CALL assert_reviewer_smoke_metadata();

DROP PROCEDURE assert_reviewer_smoke_metadata;
DROP PROCEDURE expect_duplicate_active_assignment;
DROP PROCEDURE expect_partial_revocation_rejected;
DROP PROCEDURE expect_non_increasing_revocation_rejected;
DROP PROCEDURE expect_cross_project_reviewer_rejected;
DROP PROCEDURE expect_cross_project_replacement_rejected;

SELECT VERSION() AS mysql_version,
       'MYSQL84_REVIEWER_SCHEMA_SMOKE=PASS' AS result,
       'CHECKS=ENFORCED,GENERATED_STORED,ACTIVE_UNIQUE,REVOCATION_ALL_OR_NONE,REVOCATION_ORDER,PROJECT_SCOPE' AS coverage;
