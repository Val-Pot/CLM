"""Contracts for domain repository ports and explicit application runtime assembly."""
import unittest
from contextlib import contextmanager
from pathlib import Path

from tools.command_layer.domain_ports import PORT_CATALOGUE, RepositoryBundleFactory
from tools.command_layer.runtime import (
    RuntimeConfig, TrustedIdentityResolver, build_application_runtime,
)
from tools.command_layer.core import CommandDefinition, CommandError, CommandRequest, LockPlan
from tools.command_layer.query import QueryDefinition, QueryRequest, ReadModel
from tools.command_layer.persistence import UnitOfWorkFactory, ReadOnlySessionFactory


class _Transaction:
    active = True
    def execute(self, statement, parameters=()):
        raise AssertionError("not reached")
    def executemany(self, statement, parameters):
        raise AssertionError("not reached")
    def _commit(self):
        self.active = False
    def _rollback(self):
        self.active = False


class _UowFactory:
    @contextmanager
    def begin(self):
        tx = _Transaction()
        try:
            yield tx
        finally:
            if tx.active:
                tx._rollback()


class _ReadSession:
    active = True
    def fetch_one(self, statement, parameters=()):
        raise AssertionError("not reached")
    def fetch_all(self, statement, parameters=()):
        raise AssertionError("not reached")
    def close(self):
        self.active = False


class _ReadFactory:
    @contextmanager
    def open(self):
        session = _ReadSession()
        try:
            yield session
        finally:
            session.close()


class _IdentityResolver:
    def __init__(self, actor=None):
        self.actor = actor
        self.calls = 0
    def resolve(self, principal):
        self.calls += 1
        return self.actor


class _PortsFactory:
    def for_write(self, unit_of_work):
        return None
    def for_read(self, session):
        return None


class DomainRepositoryPortTests(unittest.TestCase):
    def test_port_catalogue_is_complete_and_uses_named_domain_capabilities(self):
        expected = {
            "project", "project_decisions", "membership", "contribution_input", "evidence", "review",
            "agreement", "onboarding", "measurement", "work", "project_income", "compensation", "labor_compensation", "settlements",
            "contribution", "valuation", "ledger", "audit", "authorization", "delegation", "locks",
            "candidate_profiles", "candidate_profile_versions", "matching_aggregates", "matching_sessions", "project_access", "onboarding_read",
        }
        self.assertEqual(set(PORT_CATALOGUE), expected)
        for name, methods in PORT_CATALOGUE.items():
            self.assertTrue(methods, name)
            self.assertEqual(len(methods), len(set(methods)), name)
            self.assertTrue(all(method.isidentifier() for method in methods), name)


    def test_contribution_input_port_catalogue_covers_read_and_write_surface(self):
        methods = set(PORT_CATALOGUE["contribution_input"])
        required = {
            "get_input_in_project", "list_own_inputs", "list_project_inputs",
            "list_input_values", "list_process_profile_versions",
            "list_process_profile_assignments", "get_active_contribution_type",
            "get_effective_process_profile_version", "get_value_role_and_unit_code",
            "create_input", "add_input_values", "assign_process_profile",
            "create_process_profile_version", "get_process_profile_version",
            "get_current_process_profile_assignment", "reassign_process_profile",
            "get_contract_input", "set_contract_input_rule", "set_contract_input_status",
            "get_own_input_owner", "list_current_rule_assignments",
            "get_rule_assignment_context", "get_profile_code_at_submission",
            "get_rule_assignment_flags", "has_rule_assignment_downstream",
            "create_rule_assignment",
        }
        self.assertEqual(methods, required)

    def test_contribution_input_read_port_exposes_process_profile_history(self):
        from tools.command_layer.domain_ports import ContributionInputReadRepository
        self.assertTrue(hasattr(ContributionInputReadRepository, "list_process_profile_versions"))
        self.assertTrue(hasattr(ContributionInputReadRepository, "list_process_profile_assignments"))

    def test_generic_contribution_input_composition_has_no_sqlite_adapter_dependency(self):
        import inspect
        from tools.command_layer.contribution_input_application import build_contribution_input_application
        source = inspect.getsource(build_contribution_input_application)
        self.assertNotIn("SQLite", source)
        self.assertNotIn("sqlite3", source)

    def test_sqlite_write_adapter_implements_every_inherited_contribution_input_read_method(self):
        from tools.command_layer.sqlite_domain_repositories import SQLiteContributionInputRepository
        required = (
            "get_input_in_project", "list_own_inputs", "list_project_inputs",
            "list_input_values", "list_process_profile_versions",
            "list_process_profile_assignments",
        )
        for method in required:
            self.assertIn(method, SQLiteContributionInputRepository.__dict__, method)

    def test_evidence_read_port_and_sqlite_adapter_include_measurement_projection(self):
        from tools.command_layer.domain_ports import EvidenceReadRepository
        from tools.command_layer.sqlite_domain_repositories import _ReadEvidenceRepository, SQLiteEvidenceRepository
        self.assertTrue(hasattr(EvidenceReadRepository, "list_evidence_for_measurement"))
        self.assertIn("list_evidence_for_measurement", SQLiteEvidenceRepository.__dict__)
        self.assertIn("list_evidence_for_measurement", _ReadEvidenceRepository.__dict__)
        self.assertIn("list_evidence_for_measurement", PORT_CATALOGUE["evidence"])

    def test_repository_bundle_factory_is_a_runtime_checkable_port(self):
        self.assertIsInstance(_PortsFactory(), RepositoryBundleFactory)

    def test_onboarding_read_port_is_complete_and_wired_to_read_bundle(self):
        from tools.command_layer.domain_ports import OnboardingReadRepository
        from tools.command_layer.sqlite_domain_repositories import SQLiteReadOnboardingRepository, SQLiteReadRepositoryBundle
        required = set(PORT_CATALOGUE["onboarding_read"])
        declared = {
            name for name, value in OnboardingReadRepository.__dict__.items()
            if callable(value) and not name.startswith("_")
        }
        implemented = {
            name for name, value in SQLiteReadOnboardingRepository.__dict__.items()
            if callable(value) and not name.startswith("_")
        }
        self.assertEqual(declared, required)
        self.assertTrue(required.issubset(implemented))
        self.assertIn("onboarding", SQLiteReadRepositoryBundle.__init__.__code__.co_names)

    def test_onboarding_query_handlers_contain_no_sql_or_session_access(self):
        import inspect
        from tools.command_layer import onboarding_queries
        source = inspect.getsource(onboarding_queries.SQLiteProjectOnboardingQueries)
        for marker in ("SELECT ", "FROM ", "JOIN ", ".fetch_one(", ".fetch_all("):
            self.assertNotIn(marker, source)

    def test_project_access_port_covers_complete_invitation_and_membership_lifecycle(self):
        from tools.command_layer.domain_ports import ProjectAccessRepository
        from tools.command_layer.sqlite_domain_repositories import SQLiteProjectAccessRepository
        required = set(PORT_CATALOGUE["project_access"])
        declared = {
            name for name, value in ProjectAccessRepository.__dict__.items()
            if callable(value) and not name.startswith("_")
        }
        implemented = {
            name for name, value in SQLiteProjectAccessRepository.__dict__.items()
            if callable(value) and not name.startswith("_")
        }
        self.assertEqual(declared, required)
        self.assertTrue(required.issubset(implemented))

    def test_project_onboarding_application_has_no_direct_unit_of_work_sql(self):
        import inspect
        from tools.command_layer import onboarding
        source = inspect.getsource(onboarding.SQLiteProjectOnboardingService)
        self.assertNotIn("unit_of_work.execute(", source)
        self.assertNotIn("uow.execute(", source)
        self.assertNotIn("fetchone(", source)
        self.assertNotIn("fetchall(", source)

    def test_project_access_repository_is_composed_in_write_bundle(self):
        from tools.command_layer.sqlite_domain_repositories import SQLiteWriteRepositoryBundle
        self.assertIn("project_access", SQLiteWriteRepositoryBundle.__init__.__code__.co_names)

    def test_ports_do_not_import_database_drivers_or_expose_raw_sql(self):
        import inspect
        from tools.command_layer import domain_ports
        source = inspect.getsource(domain_ports)
        self.assertNotIn("sqlite3", source)
        self.assertNotIn("mysql.connector", source)
        self.assertNotIn("def execute(", source)
        self.assertNotIn("def executemany(", source)

    def test_candidate_profile_domain_module_is_free_of_sqlite_persistence(self):
        import inspect
        from tools.command_layer import candidate_profile
        from tools.command_layer.sqlite_domain_repositories import SQLiteCandidateProfileRepository
        source = inspect.getsource(candidate_profile)
        for marker in ("sqlite3", ".execute(", "SELECT ", "INSERT INTO ", "UPDATE "):
            self.assertNotIn(marker, source)
        self.assertFalse(hasattr(candidate_profile, "SQLiteCandidateProfileRepository"))
        self.assertEqual(SQLiteCandidateProfileRepository.__module__,
                         "tools.command_layer.sqlite_domain_repositories")

    def test_application_handlers_and_queries_do_not_issue_sql_directly(self):
        root = Path(__file__).resolve().parents[1]
        modules = (
            "agreement_draft_application.py",
            "candidate_profile.py",
            "clm_contribution_lifecycle_application.py",
            "contract_lifecycle_application.py",
            "contribution_input.py",
            "contribution_input_application.py",
            "contribution_input_query.py",
            "contribution_input_rule_assignment.py",
            "contribution_recognition.py",
            "delegation_policy.py",
            "delegation_lifecycle_application.py",
            "delegation_query.py",
            "contribution_review.py",
            "evidence.py",
            "evidence_registration.py",
            "evidence_upload.py",
            "ledger_posting.py",
            "lifecycle_queries.py",
            "measurement_evidence.py",
            "project_decision_application.py",
            "labor_compensation_application.py",
            "project_lifecycle_application.py",
        )
        forbidden = (".execute(", ".executemany(", ".fetch_one(", ".fetch_all(")
        for filename in modules:
            source = (root / "tools" / "command_layer" / filename).read_text(encoding="utf-8")
            for marker in forbidden:
                self.assertNotIn(marker, source, f"{filename} must use domain repository ports instead of {marker}")


class ApplicationRuntimeContractTests(unittest.TestCase):
    def setUp(self):
        self.uow = _UowFactory()
        self.read = _ReadFactory()
        self.identity = _IdentityResolver()

    def config(self, commands=(), queries=(), command_allowlist=None, query_allowlist=None, repository_bundle_factory=None):
        return RuntimeConfig(
            command_definitions=tuple(commands),
            query_definitions=tuple(queries),
            command_allowlist=frozenset(command_allowlist if command_allowlist is not None else ()),
            query_allowlist=frozenset(query_allowlist if query_allowlist is not None else ()),
            unit_of_work_factory=self.uow,
            read_only_session_factory=self.read,
            identity_resolver=self.identity,
            authorization_resolver=lambda *args: None,
            lock_backend_factory=lambda *args: None,
            audit_writer=lambda *args: None,
            repository_bundle_factory=repository_bundle_factory,
        )

    def test_empty_allowlists_build_a_closed_runtime(self):
        runtime = build_application_runtime(self.config())
        self.assertEqual(runtime.command_allowlist, frozenset())
        self.assertEqual(runtime.query_allowlist, frozenset())
        self.assertEqual(dict(runtime.application.command_registry.definitions), {})

    def test_runtime_composition_preserves_domain_repository_bundle_factory(self):
        factory = _PortsFactory()
        runtime = build_application_runtime(
            self.config(repository_bundle_factory=factory)
        )
        self.assertIs(runtime.application.repository_bundle_factory, factory)

    def test_runtime_rejects_invalid_repository_bundle_factory(self):
        with self.assertRaises(CommandError):
            build_application_runtime(
                self.config(repository_bundle_factory=object())
            )

    def test_definitions_must_exactly_match_immutable_allowlists(self):
        command = CommandDefinition(
            name="demo.command", permission_code="demo.permission",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=lambda context, payload: {"ok": True},
        )
        with self.assertRaises(CommandError):
            build_application_runtime(self.config([command]))
        runtime = build_application_runtime(
            self.config([command], command_allowlist={"demo.command"})
        )
        self.assertEqual(runtime.command_allowlist, frozenset({"demo.command"}))
        with self.assertRaises(CommandError):
            runtime.application.command_registry.get("not.enabled")

    def test_query_definitions_must_exactly_match_allowlist(self):
        query = QueryDefinition(
            name="demo.query",
            access_resolver=lambda actor, project, filters: None,
            handler=lambda repo, actor, project, filters: ReadModel({"ok": True}),
        )
        with self.assertRaises(CommandError):
            build_application_runtime(self.config(queries=[query]))
        runtime = build_application_runtime(
            self.config(queries=[query], query_allowlist={"demo.query"})
        )
        self.assertEqual(runtime.query_allowlist, frozenset({"demo.query"}))

    def test_duplicate_definitions_fail_before_runtime_is_exposed(self):
        command = CommandDefinition(
            name="duplicate", permission_code="demo.permission",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=lambda context, payload: None,
        )
        with self.assertRaises(CommandError):
            build_application_runtime(
                self.config([command, command], command_allowlist={"duplicate"})
            )

    def test_unlisted_request_is_denied_before_identity_resolution(self):
        runtime = build_application_runtime(self.config())
        request = CommandRequest("not.enabled", bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f"), {})
        with self.assertRaises(CommandError) as failure:
            runtime.handle_command(request, object())
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.identity.calls, 0)

        query = QueryRequest("not.enabled", bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f"), {})
        with self.assertRaises(CommandError) as failure:
            runtime.handle_query(query, object())
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.identity.calls, 0)

    def test_untrusted_or_invalid_identity_resolver_is_rejected(self):
        config = self.config()
        bad = RuntimeConfig(
            command_definitions=config.command_definitions,
            query_definitions=config.query_definitions,
            command_allowlist=config.command_allowlist,
            query_allowlist=config.query_allowlist,
            unit_of_work_factory=config.unit_of_work_factory,
            read_only_session_factory=config.read_only_session_factory,
            identity_resolver=object(),
            authorization_resolver=config.authorization_resolver,
            lock_backend_factory=config.lock_backend_factory,
            audit_writer=config.audit_writer,
        )
        with self.assertRaises(CommandError):
            build_application_runtime(bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
