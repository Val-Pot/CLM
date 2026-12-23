"""CI contract tests for atomic Ledger Posting and append-only corrections."""
import unittest

from tests.contribution_recognition_command_contract_test import (
    RecognitionValuationTests, uid, NOW,
)
from tools.command_layer.core import CommandDefinition, CommandDispatcher, CommandRegistry, CommandError
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.contribution_recognition import RecognizeContribution
from tools.command_layer.ledger_posting import (
    EntryTypeDefinition, LedgerPostingConfig, LedgerPostingRule, LedgerPostingService,
    LedgerCorrectionResult, ledger_correction_lock_plan, write_ledger_correction_audit,
)


class LedgerPostingCorrectionTests(RecognitionValuationTests):
    def setUp(self):
        super().setUp()
        base_registry = self.registry
        self.balance_id = uid(360)
        self.db.execute(
            "INSERT INTO balance_types(balance_type_id,code,name,description,status) VALUES(?,?,?,?,?)",
            (self.balance_id, "LABOR", "Labor", "CI fixture", "ACTIVE"),
        )
        self.db.commit()
        self.ledger_ids = iter(uid(i) for i in range(400, 600))
        config = LedgerPostingConfig(
            version="ci-v1",
            rules=[
                LedgerPostingRule(
                    self.rule_id, "SOURCE", "LABOR", "EARNED",
                    "QUANTITY", "QUANTITY", "UNIT", value_scale=4,
                ),
                LedgerPostingRule(self.rule2_id, "NONE"),
            ],
            entry_types=[
                EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
            ],
        )
        self.posting = LedgerPostingService(
            config=config, id_factory=lambda: next(self.ledger_ids), clock=lambda: NOW,
        )
        registry = CommandRegistry()
        for definition in base_registry.definitions.values():
            if definition.name in ("contribution.recognize", "contribution.withdraw"):
                registry.register(CommandDefinition(
                    name=definition.name,
                    permission_code=definition.permission_code,
                    lock_plan_resolver=definition.lock_plan_resolver,
                    handler=RecognizeContribution(
                        id_factory=lambda: next(self.ids), clock=lambda: NOW,
                        posting_service=self.posting,
                    ),
                ))
            else:
                registry.register(definition)
        registry.register(CommandDefinition(
            name="ledger.adjust", permission_code="ledger.adjust",
            lock_plan_resolver=ledger_correction_lock_plan,
            handler=self.posting.correct,
        ))
        registry.freeze()

        def audit(context, result):
            if isinstance(result, LedgerCorrectionResult):
                write_ledger_correction_audit(
                    context, result, audit_event_id_factory=lambda: (
                        b"bad" if self.audit_failure else next(self.audit_ids)
                    ), clock=lambda: NOW,
                )
            elif result.__class__.__name__.startswith("Valuation"):
                from tools.command_layer.contribution_recognition import write_valuation_audit
                write_valuation_audit(
                    context, result, audit_event_id_factory=lambda: (
                        b"bad" if self.audit_failure else next(self.audit_ids)
                    ), clock=lambda: NOW,
                )
            else:
                from tools.command_layer.contribution_recognition import write_recognition_audit
                write_recognition_audit(
                    context, result, audit_event_id_factory=lambda: (
                        b"bad" if self.audit_failure else next(self.audit_ids)
                    ), clock=lambda: NOW,
                )

        self.dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=self.dispatcher.pipeline.unit_of_work_factory,
            authorization_resolver=self.dispatcher.authorization_resolver,
            lock_backend_factory=self.dispatcher.lock_backend_factory,
            audit_writer=audit,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )

    def ledger_rows(self, contribution_id):
        return self.db.execute(
            """SELECT ledger_entry_id,entry_type,quantity,unit,amount,currency
               FROM contribution_ledger_entries WHERE contribution_id=?
               ORDER BY recorded_at,ledger_entry_id""", (contribution_id,),
        ).fetchall()

    def test_recognition_posts_source_allocation_in_same_transaction(self):
        contribution = self.recognize()
        rows = self.ledger_rows(contribution.contribution_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0][1], rows[0][2], rows[0][3]), ("EARNED", "2.0000", "UNIT"))

    def test_compatible_sources_are_aggregated(self):
        contribution = self.recognize([
            self.source(self.input1, self.value1, "2.0000"),
            self.source(self.input2, self.value2, "3.0000"),
        ])
        rows = self.ledger_rows(contribution.contribution_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][2], "5.0000")

    def test_initial_valuation_and_ledger_post_are_atomic_with_recognition(self):
        self.posting.config = LedgerPostingConfig(
            version="ci-valuation-v1",
            rules=[
                LedgerPostingRule(
                    self.rule_id, "VALUATION", "LABOR", "EARNED",
                    "AMOUNT", None, "USD", value_scale=2,
                ),
                LedgerPostingRule(self.rule2_id, "NONE"),
            ],
            entry_types=[
                EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
            ],
        )
        contribution = self.recognize(
            initial_valuation={
                "amount": "125.50",
                "currency_or_unit": "USD",
                "valuation_basis": "agreed fixed value",
            },
        )
        valuation = self.db.execute(
            """SELECT amount,currency_or_unit,status
               FROM contribution_valuations WHERE contribution_id=?""",
            (contribution.contribution_id,),
        ).fetchone()
        self.assertEqual(valuation, ("125.50", "USD", "ACTIVE"))
        rows = self.ledger_rows(contribution.contribution_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0][1], rows[0][4], rows[0][5]), ("EARNED", "125.50", "USD"))
        actions = self.db.execute(
            "SELECT action_code,object_type FROM audit_events ORDER BY rowid"
        ).fetchall()
        self.assertEqual(actions, [
            ("CONTRIBUTION_RECOGNIZED", "Contribution"),
            ("CONTRIBUTION_VALUATION_CREATED", "ContributionValuation"),
        ])

    def test_valuation_posting_requires_initial_valuation_and_rolls_back_recognition(self):
        self.posting.config = LedgerPostingConfig(
            version="ci-valuation-v1",
            rules=[
                LedgerPostingRule(
                    self.rule_id, "VALUATION", "LABOR", "EARNED",
                    "AMOUNT", None, "USD", value_scale=2,
                ),
                LedgerPostingRule(self.rule2_id, "NONE"),
            ],
            entry_types=[
                EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
            ],
        )
        with self.assertRaises(CommandError) as failure:
            self.recognize()
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_valuations").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_ledger_entries").fetchone()[0], 0)

    def test_source_posting_rejects_excess_fractional_scale_without_rounding(self):
        with self.assertRaises(CommandError) as failure:
            self.recognize([self.source(allocation="1.23456")])
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_ledger_entries").fetchone()[0], 0)

    def test_trailing_zeroes_do_not_count_as_excess_fractional_precision(self):
        contribution = self.recognize([self.source(allocation="1.23000")])
        row = self.ledger_rows(contribution.contribution_id)[0]
        self.assertEqual(row[2], "1.2300")

    def test_correction_replacement_cannot_exceed_original_scale(self):
        contribution = self.recognize()
        source_id = self.ledger_rows(contribution.contribution_id)[0][0]
        with self.assertRaises(CommandError) as failure:
            self.dispatch("ledger.adjust", {
                "source_entry_id": source_id,
                "reason": "Excess scale",
                "replacement_value": "3.12345",
            })
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_entries WHERE contribution_id=?",
            (contribution.contribution_id,),
        ).fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_corrections",
        ).fetchone()[0], 0)

    def test_entry_type_balance_type_and_value_kind_compatibility_is_checked_at_config_load(self):
        with self.assertRaises(ValueError):
            LedgerPostingConfig(
                version="invalid-compatibility",
                rules=[LedgerPostingRule(
                    self.rule_id, "SOURCE", "MATERIAL", "EARNED",
                    "QUANTITY", "QUANTITY", "UNIT", value_scale=4,
                )],
                entry_types=[
                    EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY"})),
                    EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY"})),
                ],
            )

    def test_entry_type_value_kind_mismatch_is_rejected_at_config_load(self):
        with self.assertRaises(ValueError):
            LedgerPostingConfig(
                version="invalid-value-kind",
                rules=[LedgerPostingRule(
                    self.rule_id, "SOURCE", "LABOR", "EARNED",
                    "QUANTITY", "QUANTITY", "UNIT", value_scale=4,
                )],
                entry_types=[
                    EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"AMOUNT"})),
                    EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"AMOUNT"})),
                ],
            )

    def test_rule_can_explicitly_recognize_without_ledger_posting(self):
        contribution = self.recognize([self.source(self.input3, self.value3, "2.0000")])
        self.assertEqual(self.ledger_rows(contribution.contribution_id), [])

    def test_posting_replay_is_rejected_even_after_config_version_changes(self):
        contribution = self.recognize()
        before = len(self.ledger_rows(contribution.contribution_id))
        self.posting.config = LedgerPostingConfig(
            version="ci-v2",
            rules=[
                LedgerPostingRule(
                    self.rule_id, "SOURCE", "LABOR", "EARNED",
                    "QUANTITY", "QUANTITY", "UNIT", value_scale=4,
                ),
                LedgerPostingRule(self.rule2_id, "NONE"),
            ],
            entry_types=[
                EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
            ],
        )
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.pipeline.execute(
                actor=self.actor,
                project_id=self.project,
                permission_code="contribution.recognize",
                project_ids=[self.project],
                resources={"Contribution": [contribution.contribution_id]},
                authorization_resolver=self.dispatcher.authorization_resolver,
                lock_backend_factory=self.dispatcher.lock_backend_factory,
                handler=lambda context: self.posting.post_recognized(
                    context, contribution.contribution_id,
                ),
                audit_writer=lambda context, result: None,
            )
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
        self.assertEqual(len(self.ledger_rows(contribution.contribution_id)), before)

    def test_supersession_rejects_corrupt_foreign_source_before_reversing_ledger(self):
        previous = self.recognize([self.source(self.input1, self.value1, "2.0000")])
        original_entries = self.ledger_rows(previous.contribution_id)
        foreign_project, foreign_user, foreign_participant = uid(610), uid(611), uid(612)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign source project",NOW),
        )
        self.db.execute("INSERT INTO users VALUES(?,?,?)",(foreign_user,"ACTIVE",NOW))
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (foreign_participant,foreign_project,foreign_user,NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE contribution_inputs SET project_id=?,project_participant_id=? WHERE contribution_input_id=?",
            (foreign_project,foreign_participant,self.input1),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(CommandError) as failure:
            self.recognize(
                [self.source(self.input2, self.value2, "1.0000")],
                supersedes_contribution_id=previous.contribution_id,
            )
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute(
            "SELECT status FROM contributions WHERE contribution_id=?",(previous.contribution_id,),
        ).fetchone()[0],"ACTIVE")
        self.assertEqual(self.ledger_rows(previous.contribution_id),original_entries)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_ledger_corrections").fetchone()[0],0)

    def test_contribution_supersession_reverses_old_posting_and_posts_successor_atomically(self):
        previous = self.recognize()
        old_entry_id = self.ledger_rows(previous.contribution_id)[0][0]
        successor = self.recognize(
            [self.source()],
            supersedes_contribution_id=previous.contribution_id,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM contributions WHERE contribution_id=?",
                (previous.contribution_id,),
            ).fetchone()[0],
            "SUPERSEDED",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM contributions WHERE contribution_id=?",
                (successor.contribution_id,),
            ).fetchone()[0],
            "ACTIVE",
        )
        correction = self.db.execute(
            """SELECT source_entry_id,reversal_entry_id,replacement_entry_id
               FROM contribution_ledger_corrections WHERE source_entry_id=?""",
            (old_entry_id,),
        ).fetchone()
        self.assertIsNotNone(correction)
        self.assertEqual(correction[0], old_entry_id)
        self.assertIsNone(correction[2])
        self.assertEqual(
            self.db.execute(
                "SELECT quantity FROM contribution_ledger_entries WHERE ledger_entry_id=?",
                (correction[1],),
            ).fetchone()[0],
            "-2.0000",
        )
        self.assertEqual(len(self.ledger_rows(successor.contribution_id)), 1)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contribution_ledger_entries").fetchone()[0],
            3,
        )

    def test_supersession_reversal_rolls_back_when_audit_fails(self):
        previous = self.recognize()
        old_entry_id = self.ledger_rows(previous.contribution_id)[0][0]
        self.audit_failure = True
        with self.assertRaises(Exception):
            self.recognize(
                [self.source()],
                supersedes_contribution_id=previous.contribution_id,
            )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM contributions WHERE contribution_id=?",
                (previous.contribution_id,),
            ).fetchone()[0],
            "ACTIVE",
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contribution_ledger_corrections").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contribution_ledger_entries WHERE contribution_id=?",
                            (previous.contribution_id,)).fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0],
            1,
        )
        self.assertIsNotNone(old_entry_id)

    def test_supersession_rule_can_preserve_prior_ledger_posting(self):
        self.posting.config = LedgerPostingConfig(
            version="ci-keep-v1",
            rules=[
                LedgerPostingRule(
                    self.rule_id, "SOURCE", "LABOR", "EARNED",
                    "QUANTITY", "QUANTITY", "UNIT", "CARRY_FORWARD", 4,
                ),
                LedgerPostingRule(self.rule2_id, "NONE"),
            ],
            entry_types=[
                EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
            ],
        )
        previous = self.recognize()
        successor = self.recognize(
            [self.source()],
            supersedes_contribution_id=previous.contribution_id,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contribution_ledger_corrections").fetchone()[0],
            0,
        )
        self.assertEqual(len(self.ledger_rows(previous.contribution_id)), 1)
        self.assertEqual(self.ledger_rows(successor.contribution_id), [])

    def test_correction_full_reversal_and_optional_replacement_are_append_only(self):
        contribution = self.recognize()
        source_id = self.ledger_rows(contribution.contribution_id)[0][0]
        result = self.dispatch("ledger.adjust", {
            "source_entry_id": source_id, "reason": "Corrected allocation",
            "replacement_value": "3.0000",
        })
        self.assertIsNotNone(result.replacement_entry_id)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_corrections WHERE source_entry_id=?",
            (source_id,),
        ).fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT quantity FROM contribution_ledger_entries WHERE ledger_entry_id=?",
            (source_id,),
        ).fetchone()[0], "2.0000")
        self.assertEqual(self.db.execute(
            "SELECT quantity FROM contribution_ledger_entries WHERE ledger_entry_id=?",
            (result.reversal_entry_id,),
        ).fetchone()[0], "-2.0000")
        self.assertEqual(self.db.execute(
            "SELECT quantity FROM contribution_ledger_entries WHERE ledger_entry_id=?",
            (result.replacement_entry_id,),
        ).fetchone()[0], "3.0000")
        with self.assertRaises(CommandError) as failure:
            self.dispatch("ledger.adjust", {
                "source_entry_id": source_id, "reason": "Attempt to correct old leg",
            })
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
        second = self.dispatch("ledger.adjust", {
            "source_entry_id": result.replacement_entry_id, "reason": "Second correction",
            "replacement_value": "4.0000",
        })
        self.assertIsNotNone(second.replacement_entry_id)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_corrections",
        ).fetchone()[0], 2)

    def test_contribution_withdrawal_reverses_effective_posting_atomically(self):
        contribution = self.recognize()
        original = self.ledger_rows(contribution.contribution_id)[0][0]
        self.audit_failure = True
        with self.assertRaises(Exception):
            self.dispatch("contribution.withdraw", {
                "operation": "withdraw", "contribution_id": contribution.contribution_id,
                "reason": "Withdraw test",
            })
        self.assertEqual(self.db.execute(
            "SELECT status FROM contributions WHERE contribution_id=?",
            (contribution.contribution_id,),
        ).fetchone()[0], "ACTIVE")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_ledger_corrections").fetchone()[0], 0)
        self.audit_failure = False
        self.dispatch("contribution.withdraw", {
            "operation": "withdraw", "contribution_id": contribution.contribution_id,
            "reason": "Withdraw test",
        })
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_ledger_corrections").fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_entries WHERE contribution_id=?",
            (contribution.contribution_id,),
        ).fetchone()[0], 2)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_corrections WHERE source_entry_id=?",
            (original,),
        ).fetchone()[0], 1)


    def test_ledger_adjust_rolls_back_reversal_replacement_correction_and_audit_together(self):
        contribution = self.recognize()
        source_id = self.ledger_rows(contribution.contribution_id)[0][0]
        before_audit = self.db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        before_entries = self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_entries"
        ).fetchone()[0]
        self.audit_failure = True

        with self.assertRaises(CommandError):
            self.dispatch("ledger.adjust", {
                "source_entry_id": source_id,
                "reason": "Audit failure must roll back all correction legs",
                "replacement_value": "3.0000",
            })

        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_ledger_entries"
            ).fetchone()[0],
            before_entries,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_ledger_corrections"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],
            before_audit,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT quantity FROM contribution_ledger_entries WHERE ledger_entry_id=?",
                (source_id,),
            ).fetchone()[0],
            "2.0000",
        )

    def test_ledger_adjust_rejects_foreign_project_ledger_entry(self):
        other_project = uid(900)
        other_participant = uid(901)
        foreign_contribution = uid(902)
        foreign_entry = uid(903)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project, self.workspace, "Foreign", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (other_participant, other_project, self.owner_user, NOW),
        )
        self.db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (foreign_contribution, other_project, other_participant,
             self.type_id, NOW, NOW),
        )
        self.db.execute(
            """INSERT INTO contribution_ledger_entries
               (ledger_entry_id,project_id,project_participant_id,contribution_id,
                entry_type,balance_type_id,quantity,unit,amount,currency,
                occurred_at,recorded_at,source_reference,reason,created_by_user_id)
               VALUES(?,?,?,?,? ,?, ?, ?,NULL,NULL,?,?,?,NULL,?)""",
            (foreign_entry, other_project, other_participant, foreign_contribution,
             "EARNED", self.balance_id, "1.0000", "UNIT", NOW, NOW,
             "foreign-project-entry", self.owner_user),
        )
        self.db.commit()

        with self.assertRaises(CommandError) as failure:
            self.dispatch("ledger.adjust", {
                "source_entry_id": foreign_entry,
                "reason": "Attempt cross-project correction",
            })
        self.assertEqual(failure.exception.code, "NOT_FOUND")
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_ledger_corrections WHERE source_entry_id=?",
                (foreign_entry,),
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_ledger_entries WHERE source_reference LIKE 'CLMREV:%'"
            ).fetchone()[0],
            0,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
