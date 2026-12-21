-- CLM MySQL 8.4 GD-05 patch candidate
-- Requires the canonical governance_decisions table to exist.
-- This is a one-time schema migration; MySQL DDL implicitly commits.
-- Apply only after the GovernanceDecision base-table DDL is finalized.
-- InnoDB is required for row-level locking and transactional command behavior.

ALTER TABLE governance_decisions
  ADD COLUMN overall_voting_deadline DATETIME(6) NULL
    COMMENT 'Hard deadline for the complete multi-round decision',
  MODIFY COLUMN current_round_no TINYINT UNSIGNED NOT NULL DEFAULT 1,
  ADD CONSTRAINT chk_gd05_round_no
    CHECK (current_round_no BETWEEN 1 AND 10),
  ADD CONSTRAINT chk_gd05_deadline_shape
    CHECK (
      (status = 'DRAFT'
        AND overall_voting_deadline IS NULL)
      OR
      (status = 'OPEN'
        AND opened_at IS NOT NULL
        AND voting_deadline IS NOT NULL
        AND overall_voting_deadline IS NOT NULL
        AND voting_deadline > opened_at
        AND overall_voting_deadline > opened_at
        AND voting_deadline <= overall_voting_deadline)
      OR
      (status = 'CLOSED'
        AND opened_at IS NOT NULL
        AND voting_deadline IS NOT NULL
        AND overall_voting_deadline IS NOT NULL
        AND closed_at IS NOT NULL
        AND voting_deadline > opened_at
        AND overall_voting_deadline > opened_at
        AND voting_deadline <= overall_voting_deadline)
    );

CREATE TABLE governance_decision_rounds (
  governance_decision_id BINARY(16) NOT NULL,
  round_no TINYINT UNSIGNED NOT NULL,
  opened_at DATETIME(6) NOT NULL,
  voting_deadline DATETIME(6) NOT NULL,
  closed_at DATETIME(6) NULL,
  round_status VARCHAR(16)
    CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  open_decision_id BINARY(16)
    GENERATED ALWAYS AS (
      CASE WHEN round_status = 'OPEN'
        THEN governance_decision_id
        ELSE NULL
      END
    ) STORED,
  PRIMARY KEY (governance_decision_id, round_no),
  UNIQUE KEY ux_gd_round_one_open (open_decision_id),
  KEY ix_gd_round_deadline (round_status, voting_deadline),
  CONSTRAINT fk_gd_round_decision
    FOREIGN KEY (governance_decision_id)
    REFERENCES governance_decisions (governance_decision_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT chk_gd_round_no
    CHECK (round_no BETWEEN 1 AND 10),
  CONSTRAINT chk_gd_round_deadline
    CHECK (voting_deadline > opened_at),
  CONSTRAINT chk_gd_round_closed_at
    CHECK (closed_at IS NULL OR closed_at >= opened_at),
  CONSTRAINT chk_gd_round_status
    CHECK (
      (round_status = 'OPEN' AND closed_at IS NULL)
      OR
      (round_status = 'CLOSED' AND closed_at IS NOT NULL)
    )
) ENGINE=InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

DELIMITER $$

CREATE TRIGGER trg_gd_round_bi_open_only
BEFORE INSERT ON governance_decision_rounds
FOR EACH ROW
BEGIN
  IF NEW.round_status <> 'OPEN' OR NEW.closed_at IS NOT NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'GovernanceDecisionRound must be created OPEN';
  END IF;
END$$

CREATE TRIGGER trg_gd_round_bu_immutable
BEFORE UPDATE ON governance_decision_rounds
FOR EACH ROW
BEGIN
  IF NOT (NEW.governance_decision_id <=> OLD.governance_decision_id)
     OR NOT (NEW.round_no <=> OLD.round_no)
     OR NOT (NEW.opened_at <=> OLD.opened_at)
     OR NOT (NEW.voting_deadline <=> OLD.voting_deadline) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'GovernanceDecisionRound identity and dates are immutable';
  END IF;

  IF NOT (
    OLD.round_status = 'OPEN'
    AND NEW.round_status = 'CLOSED'
    AND OLD.closed_at IS NULL
    AND NEW.closed_at IS NOT NULL
    AND NEW.closed_at >= OLD.opened_at
  ) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'GovernanceDecisionRound permits only one OPEN to CLOSED transition';
  END IF;
END$$

CREATE TRIGGER trg_gd_round_bd_no_delete
BEFORE DELETE ON governance_decision_rounds
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000'
    SET MESSAGE_TEXT = 'GovernanceDecisionRound history cannot be deleted';
END$$

DELIMITER ;
