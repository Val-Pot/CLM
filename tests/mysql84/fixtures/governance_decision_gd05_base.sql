-- Minimal MySQL 8.4 fixture for the GD-05 patch contract.
-- This is test-only scaffolding, not the production CLM schema.
CREATE TABLE governance_decisions (
  governance_decision_id BINARY(16) NOT NULL,
  status VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  current_round_no INT UNSIGNED NOT NULL DEFAULT 1,
  opened_at DATETIME(6) NULL,
  voting_deadline DATETIME(6) NULL,
  closed_at DATETIME(6) NULL,
  result JSON NULL,
  PRIMARY KEY (governance_decision_id)
) ENGINE=InnoDB;

CREATE TABLE governance_votes (
  governance_vote_id BINARY(16) NOT NULL,
  governance_decision_id BINARY(16) NOT NULL,
  round_no TINYINT UNSIGNED NOT NULL,
  participant_id BINARY(16) NOT NULL,
  version_no INT UNSIGNED NOT NULL,
  valid_from DATETIME(6) NOT NULL,
  valid_to DATETIME(6) NULL,
  vote_value VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  active_participant_id BINARY(16)
    GENERATED ALWAYS AS (
      CASE WHEN valid_to IS NULL THEN participant_id ELSE NULL END
    ) STORED,
  PRIMARY KEY (governance_vote_id),
  UNIQUE KEY ux_fixture_vote_version
    (governance_decision_id, round_no, participant_id, version_no),
  UNIQUE KEY ux_fixture_vote_active
    (governance_decision_id, round_no, active_participant_id),
  CONSTRAINT fk_fixture_vote_decision
    FOREIGN KEY (governance_decision_id)
    REFERENCES governance_decisions(governance_decision_id)
) ENGINE=InnoDB;

CREATE TABLE governance_audit_events (
  audit_event_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  governance_decision_id BINARY(16) NOT NULL,
  action_code VARCHAR(64) NOT NULL,
  occurred_at DATETIME(6) NOT NULL,
  PRIMARY KEY (audit_event_id),
  CONSTRAINT fk_fixture_audit_decision
    FOREIGN KEY (governance_decision_id)
    REFERENCES governance_decisions(governance_decision_id)
) ENGINE=InnoDB;
