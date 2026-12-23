import unittest
from contextlib import contextmanager

from tools.command_layer.clm_contribution_lifecycle_application import (
    RULE_ASSIGN, VERIFY, ACCEPT, RECOGNIZE, VALUATION, EVIDENCE_ATTACH,
    MEASUREMENT_EVIDENCE_ATTACH, LEDGER_ADJUST, EVIDENCE_UPLOAD,
    REVIEW_QUERY, MEASUREMENT_QUERY, CONTRIBUTION_QUERY,
    LEDGER_OWN_QUERY, LEDGER_PROJECT_QUERY,
    BALANCE_OWN_QUERY, BALANCE_PROJECT_QUERY,
    build_clm_contribution_lifecycle_ci_application,
)
from tools.command_layer.contribution_input_application import CREATE_OWN, OWN_QUERY, PROJECT_QUERY
from tools.command_layer.ledger_posting import LedgerPostingConfig, LedgerPostingService, EntryTypeDefinition
from tools.command_layer.query import QueryAccessFacts


class _Uow:
    active = True
    def execute(self, sql, params=()):
        raise AssertionError("no command SQL expected during composition")


class _UowFactory:
    @contextmanager
    def begin(self):
        tx = _Uow()
        yield tx


class _Session:
    active = True
    def fetch_one(self, sql, params=()):
        raise AssertionError("no query SQL expected during composition")
    def fetch_all(self, sql, params=()):
        raise AssertionError("no query SQL expected during composition")
    def close(self):
        self.active = False


class _ReadFactory:
    @contextmanager
    def open(self):
        session = _Session()
        try:
            yield session
        finally:
            session.close()


class _Locks:
    def lock_project_anchor(self, project_id):
        pass
    def lock_resource(self, resource_type, resource_id):
        pass


class CLMContributionLifecycleCompositionTests(unittest.TestCase):
    def test_composes_all_implemented_contribution_lifecycle_commands(self):
        posting = LedgerPostingService(
            config=LedgerPostingConfig(version="ci-test-v1", rules=(), entry_types=()),
            id_factory=lambda: bytes.fromhex("00000000000070008000000000000009"),
            clock=lambda: "2026-12-20T09:00:00.000000Z",
        )
        app = build_clm_contribution_lifecycle_ci_application(
            unit_of_work_factory=_UowFactory(),
            read_only_session_factory=_ReadFactory(),
            authorization_resolver=lambda *args: None,
            query_access_resolver=lambda actor, project, permission: QueryAccessFacts(
                user_active=False,
                participant_active=False,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project,
                query_allowed=False,
            ),
            lock_backend_factory=lambda uow: _Locks(),
            audit_event_id_factory=lambda: bytes.fromhex("00000000000070008000000000000008"),
            id_factory=lambda: bytes.fromhex("00000000000070008000000000000007"),
            clock=lambda: "2026-12-20T09:00:00.000000Z",
            parent_visible=lambda *args: False,
            measurement_attachable=lambda *args: False,
            ledger_posting_service=posting,
            upload_receipt_validator=lambda receipt: False,
        )
        self.assertTrue(app.command_registry.frozen)
        self.assertEqual(
            set(app.command_registry.definitions),
            {CREATE_OWN, RULE_ASSIGN, VERIFY, ACCEPT, RECOGNIZE, VALUATION,
             EVIDENCE_ATTACH, EVIDENCE_UPLOAD, MEASUREMENT_EVIDENCE_ATTACH, LEDGER_ADJUST,
             "measurement.record"},
        )
        for query_name in (OWN_QUERY, PROJECT_QUERY, REVIEW_QUERY, MEASUREMENT_QUERY,
                           CONTRIBUTION_QUERY, LEDGER_OWN_QUERY, LEDGER_PROJECT_QUERY,
                           BALANCE_OWN_QUERY, BALANCE_PROJECT_QUERY):
            app.query_registry.get(query_name)

    def test_unregistered_command_families_remain_denied(self):
        posting = LedgerPostingService(
            config=LedgerPostingConfig(version="ci-test-v1", rules=(), entry_types=()),
            id_factory=lambda: bytes.fromhex("00000000000070008000000000000009"),
            clock=lambda: "2026-12-20T09:00:00.000000Z",
        )
        app = build_clm_contribution_lifecycle_ci_application(
            unit_of_work_factory=_UowFactory(),
            read_only_session_factory=_ReadFactory(),
            authorization_resolver=lambda *args: None,
            query_access_resolver=lambda actor, project, permission: QueryAccessFacts(
                user_active=False, participant_active=False,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project, query_allowed=False,
            ),
            lock_backend_factory=lambda uow: _Locks(),
            audit_event_id_factory=lambda: bytes.fromhex("00000000000070008000000000000008"),
            id_factory=lambda: bytes.fromhex("00000000000070008000000000000007"),
            clock=lambda: "2026-12-20T09:00:00.000000Z",
            parent_visible=lambda *args: False,
            measurement_attachable=lambda *args: False,
            ledger_posting_service=posting,
            upload_receipt_validator=lambda receipt: False,
        )
        with self.assertRaises(Exception):
            app.command_registry.get("agreement.create")
        with self.assertRaises(Exception):
            app.command_registry.get("work_item.create")
        with self.assertRaises(Exception):
            app.command_registry.get("delegation.create")

    def test_ledger_posting_catalog_is_immutable_after_composition(self):
        earn = EntryTypeDefinition(
            code="EARN", direction=1, reversal_code="REVERSAL",
            allowed_balance_type_codes=frozenset({"LABOR"}),
            allowed_value_kinds=frozenset({"QUANTITY"}),
        )
        reversal = EntryTypeDefinition(
            code="REVERSAL", direction=-1, reversal_code="EARN",
            allowed_balance_type_codes=frozenset({"LABOR"}),
            allowed_value_kinds=frozenset({"QUANTITY"}),
        )
        config = LedgerPostingConfig(
            version="immutable-v1", rules=(), entry_types=(earn, reversal),
        )
        with self.assertRaises(TypeError):
            config.entry_types["FAKE"] = earn
        with self.assertRaises(TypeError):
            config.rules[bytes.fromhex("00000000000070008000000000000001")] = object()


if __name__ == "__main__":
    unittest.main()
