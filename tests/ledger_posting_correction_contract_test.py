"""CI contract tests for atomic Ledger Posting and append-only corrections."""
import unittest

from tests.contribution_recognition_command_contract_test import (
    RecognitionValuationTests, uid,
)
from tools.command_layer.core import CommandDefinition, CommandDispatcher, CommandRegistry, CommandError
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
                    "QUANTITY", "QUANTITY", "UNIT",
                ),
                LedgerPostingRule(self.rule2_id, "NONE"),
            ],
            entry_types=[
                EntryTypeDefinition("EARNED", 1, "REVERSED"),
                EntryTypeDefinition("REVERSED", -1, "EARNED"),
            ],
        )
        self.posting = LedgerPostingService(
            config=config, id_factory=lambda: next(self.ledger_ids), clock=lambda: NOW,
        )
        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="contribution.recognize", permission_code="contribution.recognize",
            lock_plan_resolver=base_registry.get("contribution.recognize").lock_plan_resolver,
            handler=RecognizeContribution(
                id_factory=lambda: next(self.ids), clock=lambda: NOW,
                posting_service=self.posting,
            ),
        ))
        registry.register(CommandDefinition(
            name="contribution.withdraw", permission_code="contribution.recognize",
            lock_plan_resolver=base_registry.get("contribution.withdraw").lock_plan_resolver,
            handler=RecognizeContribution(
                id_factory=lambda: next(self.ids), clock=lambda: NOW,
                posting_service=self.posting,
            ),
        ))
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

    def test_rule_can_explicitly_recognize_without_ledger_posting(self):
        contribution = self.recognize([self.source(self.input3, self.value3, "2.0000")])
        self.assertEqual(self.ledger_rows(contribution.contribution_id), [])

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
