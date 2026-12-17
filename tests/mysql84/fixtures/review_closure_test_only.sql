-- TEST-ONLY fixture. Not canonical CLM MySQL DDL.
-- Mirrors only the dependency columns needed by the WorkLog review-closure query.
CREATE TABLE contribution_inputs (contribution_input_id BINARY(16) PRIMARY KEY) ENGINE=InnoDB;
CREATE TABLE contribution_input_values (contribution_input_value_id BINARY(16) PRIMARY KEY, contribution_input_id BINARY(16) NOT NULL, KEY ix_civ_input(contribution_input_id)) ENGINE=InnoDB;
CREATE TABLE work_logs (work_log_id BINARY(16) PRIMARY KEY, contribution_input_id BINARY(16), KEY ix_wl_input(contribution_input_id)) ENGINE=InnoDB;
CREATE TABLE measurement_records (measurement_record_id BINARY(16) PRIMARY KEY, contribution_input_id BINARY(16) NOT NULL, KEY ix_mr_input(contribution_input_id)) ENGINE=InnoDB;
CREATE TABLE verification_records (verification_record_id BINARY(16) PRIMARY KEY, contribution_input_id BINARY(16) NOT NULL, KEY ix_vr_input(contribution_input_id)) ENGINE=InnoDB;
CREATE TABLE acceptances (acceptance_id BINARY(16) PRIMARY KEY, contribution_input_id BINARY(16) NOT NULL, KEY ix_acc_input(contribution_input_id)) ENGINE=InnoDB;
CREATE TABLE contributions (contribution_id BINARY(16) PRIMARY KEY) ENGINE=InnoDB;
CREATE TABLE contribution_sources (contribution_source_id BINARY(16) PRIMARY KEY, contribution_id BINARY(16) NOT NULL, contribution_input_id BINARY(16) NOT NULL, KEY ix_cs_input(contribution_input_id), KEY ix_cs_contribution(contribution_id)) ENGINE=InnoDB;
CREATE TABLE contribution_valuations (contribution_valuation_id BINARY(16) PRIMARY KEY, contribution_id BINARY(16) NOT NULL, KEY ix_cv_contribution(contribution_id)) ENGINE=InnoDB;
CREATE TABLE contribution_ledger_entries (ledger_entry_id BINARY(16) PRIMARY KEY, contribution_id BINARY(16), KEY ix_le_contribution(contribution_id)) ENGINE=InnoDB;
CREATE TABLE contribution_ledger_corrections (ledger_correction_id BINARY(16) PRIMARY KEY, source_entry_id BINARY(16) NOT NULL, reversal_entry_id BINARY(16) NOT NULL, replacement_entry_id BINARY(16), KEY ix_lc_source(source_entry_id), KEY ix_lc_reversal(reversal_entry_id), KEY ix_lc_replacement(replacement_entry_id)) ENGINE=InnoDB;
CREATE TABLE work_log_measurements (work_log_measurement_id BINARY(16) PRIMARY KEY, work_log_id BINARY(16) NOT NULL, measurement_record_id BINARY(16) NOT NULL, KEY ix_wlm_worklog(work_log_id), KEY ix_wlm_measurement(measurement_record_id)) ENGINE=InnoDB;
