#!/usr/bin/env bash
set -euo pipefail

MYSQL=(mysql --protocol=TCP -h 127.0.0.1 -P 3306 -uroot --batch --skip-column-names)
export MYSQL_PWD=root
TMP_DIR="$(mktemp -d)"
A_LOG="$TMP_DIR/session_a.log"
B_LOG="$TMP_DIR/session_b.log"
A_ID="0000000000000000000000000000A010"
B_ID="0000000000000000000000000000A011"
PROJECT_ID="00000000000000000000000000000002"
CORRECTION_ID="0000000000000000000000000000C003"
PARTICIPANT_ID="00000000000000000000000000000021"
READY_LOCK="clm_reviewer_active_unique_smoke"

cleanup() {
  if [[ -n "${A_PID:-}" ]]; then
    wait "$A_PID" 2>/dev/null || true
  fi
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

"${MYSQL[@]}" clm_mysql84_reviewer_smoke >"$A_LOG" 2>&1 <<SQL &
START TRANSACTION;
INSERT INTO work_log_correction_reviewer_assignments
  (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
   reviewer_project_participant_id, assigned_by_project_participant_id,
   assigned_at, assignment_reason)
VALUES
  (UNHEX('$A_ID'), UNHEX('$PROJECT_ID'), UNHEX('$CORRECTION_ID'),
   UNHEX('$PARTICIPANT_ID'), UNHEX('$PARTICIPANT_ID'),
   '2026-12-15 13:00:00.000000', 'Concurrent active assignment A');
SELECT GET_LOCK('$READY_LOCK', 10);
SELECT SLEEP(5);
COMMIT;
DO RELEASE_LOCK('$READY_LOCK');
SQL
A_PID=$!

ready=0
for _ in $(seq 1 100); do
  state="$("${MYSQL[@]}" -e "SELECT IS_USED_LOCK('$READY_LOCK') IS NOT NULL" 2>/dev/null || true)"
  if [[ "$state" == "1" ]]; then
    ready=1
    break
  fi
  if ! kill -0 "$A_PID" 2>/dev/null; then
    cat "$A_LOG"
    echo "Session A exited before acquiring the readiness lock" >&2
    exit 1
  fi
  sleep 0.1
done
if [[ "$ready" != "1" ]]; then
  cat "$A_LOG"
  echo "Session A did not reach the concurrent insert barrier" >&2
  exit 1
fi

if "${MYSQL[@]}" clm_mysql84_reviewer_smoke >"$B_LOG" 2>&1 <<SQL
START TRANSACTION;
INSERT INTO work_log_correction_reviewer_assignments
  (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
   reviewer_project_participant_id, assigned_by_project_participant_id,
   assigned_at, assignment_reason)
VALUES
  (UNHEX('$B_ID'), UNHEX('$PROJECT_ID'), UNHEX('$CORRECTION_ID'),
   UNHEX('$PARTICIPANT_ID'), UNHEX('$PARTICIPANT_ID'),
   '2026-12-15 13:01:00.000000', 'Concurrent active assignment B');
COMMIT;
SQL
then
  cat "$B_LOG"
  echo "Concurrent second active assignment unexpectedly committed" >&2
  exit 1
fi

if ! grep -Eq 'ERROR 1062|Duplicate entry' "$B_LOG"; then
  cat "$B_LOG"
  echo "Second transaction failed for a reason other than the expected unique-key conflict" >&2
  exit 1
fi

wait "$A_PID"
A_PID=""

result="$("${MYSQL[@]}" clm_mysql84_reviewer_smoke -e "
SELECT CONCAT(COUNT(*), ':', COALESCE(HEX(MIN(work_log_correction_reviewer_assignment_id)), ''))
FROM work_log_correction_reviewer_assignments
WHERE work_log_correction_id=UNHEX('$CORRECTION_ID')
  AND revoked_at IS NULL
")"
expected="1:$A_ID"
if [[ "$result" != "$expected" ]]; then
  echo "Expected exactly session A's active assignment; got '$result'" >&2
  exit 1
fi

# Simulate a Reviewer replacement transaction: revoke the old assignment,
# then force a CHECK failure while inserting the replacement. The command
# handler must roll back both effects, leaving the old assignment active.
"${MYSQL[@]}" clm_mysql84_reviewer_smoke <<'SQL'
DELIMITER $
CREATE PROCEDURE assert_reviewer_replacement_rollback()
BEGIN
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    SET @replacement_rollback_caught = 1;
  END;
  SET @replacement_rollback_caught = 0;
  START TRANSACTION;
  UPDATE work_log_correction_reviewer_assignments
  SET revoked_at='2026-12-15 13:20:00.000000',
      revoked_by_project_participant_id=UNHEX('00000000000000000000000000000021'),
      revocation_reason='Replacement attempt'
  WHERE work_log_correction_reviewer_assignment_id=UNHEX('0000000000000000000000000000A010');
  INSERT INTO work_log_correction_reviewer_assignments
    (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
     reviewer_project_participant_id, assigned_by_project_participant_id,
     assigned_at, assignment_reason, revoked_at, revoked_by_project_participant_id,
     revocation_reason)
  VALUES
    (UNHEX('0000000000000000000000000000A012'),
     UNHEX('00000000000000000000000000000002'),
     UNHEX('0000000000000000000000000000C003'),
     UNHEX('00000000000000000000000000000021'),
     UNHEX('00000000000000000000000000000021'),
     '2026-12-15 13:21:00.000000', 'Must fail: malformed replacement',
     '2026-12-15 13:22:00.000000', NULL, NULL);
  COMMIT;
END$
DELIMITER ;
CALL assert_reviewer_replacement_rollback();
SQL

rollback_result="$("\${MYSQL[@]}" clm_mysql84_reviewer_smoke <<'SQL'
DELIMITER $$
CREATE PROCEDURE assert_reviewer_replacement_rollback()
BEGIN
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    SET @replacement_rollback_caught = 1;
  END;
  SET @replacement_rollback_caught = 0;
  SET @replacement_rollback_updated = 0;
  START TRANSACTION;
  UPDATE work_log_correction_reviewer_assignments
  SET revoked_at='2026-12-15 13:20:00.000000',
      revoked_by_project_participant_id=UNHEX('00000000000000000000000000000021'),
      revocation_reason='Replacement attempt'
  WHERE work_log_correction_reviewer_assignment_id=UNHEX('0000000000000000000000000000A010');
  SET @replacement_rollback_updated = ROW_COUNT();
  INSERT INTO work_log_correction_reviewer_assignments
    (work_log_correction_reviewer_assignment_id, project_id, work_log_correction_id,
     reviewer_project_participant_id, assigned_by_project_participant_id,
     assigned_at, assignment_reason, revoked_at, revoked_by_project_participant_id,
     revocation_reason)
  VALUES
    (UNHEX('0000000000000000000000000000A012'),
     UNHEX('00000000000000000000000000000002'),
     UNHEX('0000000000000000000000000000C003'),
     UNHEX('00000000000000000000000000000021'),
     UNHEX('00000000000000000000000000000021'),
     '2026-12-15 13:21:00.000000', 'Must fail: malformed replacement',
     '2026-12-15 13:22:00.000000', NULL, NULL);
  COMMIT;
END$$
DELIMITER ;
CALL assert_reviewer_replacement_rollback();
SELECT IF(
  @replacement_rollback_caught=1
  AND @replacement_rollback_updated=1
  AND (SELECT revoked_at IS NULL
       FROM work_log_correction_reviewer_assignments
       WHERE work_log_correction_reviewer_assignment_id=UNHEX('0000000000000000000000000000A010'))
  AND (SELECT COUNT(*)=0
       FROM work_log_correction_reviewer_assignments
       WHERE work_log_correction_reviewer_assignment_id=UNHEX('0000000000000000000000000000A012')),
  'PASS','FAIL');
DROP PROCEDURE assert_reviewer_replacement_rollback;
SQL
)"
if [[ "$rollback_result" != "PASS" ]]; then
  echo "Reviewer replacement rollback was not atomic: $rollback_result" >&2
  exit 1
fi
echo "MYSQL84_REVIEWER_REPLACEMENT_ROLLBACK=PASS"
echo "MYSQL84_CONCURRENT_ACTIVE_ASSIGNMENT=PASS"
