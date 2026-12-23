"""SQLite CI contracts for Delegation list/detail visibility and isolation."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.delegation_query import build_delegation_query_definitions
from tools.command_layer.query import QueryDispatcher, QueryRegistry, QueryRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-21T12:00:00.000000Z"
LATER = "2027-01-01T00:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 15) | 112
    raw[8] = (raw[8] & 63) | 128
    return bytes(raw)


class DelegationQueryVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "delegation_query.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.owner_a, self.delegate_a = uid(3), uid(4)
        self.owner_b, self.delegate_b = uid(5), uid(6)
        self.participant_a, self.participant_b = uid(7), uid(8)
        self.delegation_a, self.delegation_b = uid(9), uid(10)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "CI", "ACTIVE", NOW),
        )
        for user in (self.owner_a, self.delegate_a, self.owner_b, self.delegate_b):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user, "ACTIVE", NOW),
            )
        for participant, owner in (
            (self.participant_a, self.owner_a), (self.participant_b, self.owner_b),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at)
                   VALUES(?,?,?,?,?)""",
                (participant, self.project, owner, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)",
            (uid(11), "contribution_input.create_for_other", "CI fixture", "PROJECT"),
        )
        for delegation_id, participant, delegate, owner in (
            (self.delegation_a, self.participant_a, self.delegate_a, self.owner_a),
            (self.delegation_b, self.participant_b, self.delegate_b, self.owner_b),
        ):
            self.db.execute(
                """INSERT INTO delegations
                   (delegation_id,project_id,delegator_participant_id,delegate_user_id,
                    permission_code,object_type,object_id,valid_from,valid_to,status,
                    created_at,revoked_at,reason,created_by_user_id)
                   VALUES(?,?,?,?,?,NULL,NULL,?,?, 'ACTIVE', ?,NULL,?,?)""",
                (delegation_id, self.project, participant, delegate,
                 "contribution_input.create_for_other", NOW, LATER, NOW,
                 "private reason", owner),
            )
        self.db.commit()
        self.db.close()
        self.factory = SQLiteReadOnlySessionFactory(self.path)
        self.bundles = SQLiteDomainRepositoryBundleFactory()

    def tearDown(self):
        self.temp.cleanup()

    def _read_repo(self):
        with self.factory.open() as session:
            return self.bundles.for_read(session)

    def test_repository_exposes_only_delegator_or_delegate_rows_by_default(self):
        with self.factory.open() as session:
            repo = self.bundles.for_read(session).delegations
            self.assertEqual(
                [row[0] for row in repo.list_visible_delegations(self.project, self.owner_a)],
                [self.delegation_a],
            )
            self.assertEqual(
                [row[0] for row in repo.list_visible_delegations(self.project, self.delegate_a)],
                [self.delegation_a],
            )
            self.assertEqual(repo.list_visible_delegations(self.project, uid(99)), ())
            self.assertTrue(repo.has_visible_delegation(self.project, self.delegate_a, self.delegation_a))
            self.assertFalse(repo.has_visible_delegation(self.project, self.delegate_a, self.delegation_b))

    def test_project_wide_visibility_is_explicit_and_project_scoped(self):
        with self.factory.open() as session:
            repo = self.bundles.for_read(session).delegations
            self.assertEqual(
                [row[0] for row in repo.list_visible_delegations(
                    self.project, self.delegate_a, include_project=True,
                )],
                [self.delegation_a, self.delegation_b],
            )
            self.assertIsNone(repo.get_visible_delegation(
                uid(98), self.delegation_a, self.delegate_a, include_project=True,
            ))

    def test_query_rejects_persisted_foreign_work_item_delegation_target(self):
        other_project = uid(98)
        foreign_work_item = uid(97)
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project,self.workspace,"Foreign","ACTIVE",NOW),
        )
        self.db.execute(
            """INSERT INTO work_items
               (work_item_id,project_id,title,description,status,created_at,created_by_user_id)
               VALUES(?,?,?,NULL,'OPEN',?,?)""",
            (foreign_work_item,other_project,"Foreign work",NOW,self.owner_b),
        )
        self.db.execute(
            """UPDATE delegations SET object_type='WORK_ITEM',object_id=?
               WHERE delegation_id=?""",
            (foreign_work_item,self.delegation_a),
        )
        self.db.commit()
        self.db.close()
        registry = QueryRegistry()
        for definition in build_delegation_query_definitions(
            read_only_session_factory=self.factory,
            read_repository_bundle_factory=self.bundles, clock=lambda: NOW,
        ):
            registry.register(definition)
        registry.freeze()
        dispatcher = QueryDispatcher(
            registry,self.factory,repository_bundle_factory=self.bundles,
        )
        with self.assertRaises(CommandError) as listed:
            dispatcher.dispatch(
                QueryRequest("delegation.list",self.project,{}),ActorContext(self.delegate_a),
            )
        self.assertEqual(listed.exception.code,"DOMAIN_INVARIANT")
        with self.assertRaises(CommandError) as detailed:
            dispatcher.dispatch(
                QueryRequest("delegation.get",self.project,{"delegation_id":str(__import__("uuid").UUID(bytes=self.delegation_a))}),
                ActorContext(self.delegate_a),
            )
        self.assertEqual(detailed.exception.code,"DOMAIN_INVARIANT")

    def test_query_dispatcher_lists_only_own_delegations_for_delegate(self):
        registry = QueryRegistry()
        for definition in build_delegation_query_definitions(
            read_only_session_factory=self.factory,
            read_repository_bundle_factory=self.bundles, clock=lambda: NOW,
        ):
            registry.register(definition)
        registry.freeze()
        dispatcher = QueryDispatcher(
            registry, self.factory, repository_bundle_factory=self.bundles,
        )
        result = dispatcher.dispatch(
            QueryRequest("delegation.list", self.project, {}),
            ActorContext(self.delegate_a),
        )
        self.assertEqual(
            [item["delegation_id"] for item in result.data["items"]],
            [self.delegation_a.hex()],
        )
        detail = dispatcher.dispatch(
            QueryRequest("delegation.get", self.project, {
                "delegation_id": str(__import__("uuid").UUID(bytes=self.delegation_a)),
            }),
            ActorContext(self.delegate_a),
        )
        self.assertEqual(detail.data["item"]["delegation_id"], self.delegation_a.hex())

    def test_unrelated_project_user_is_denied_before_query_handler(self):
        registry = QueryRegistry()
        definitions = build_delegation_query_definitions(
            read_only_session_factory=self.factory,
            read_repository_bundle_factory=self.bundles, clock=lambda: NOW,
        )
        registry.register(definitions[0])
        registry.freeze()
        dispatcher = QueryDispatcher(
            registry, self.factory, repository_bundle_factory=self.bundles,
        )
        with self.assertRaises(CommandError) as caught:
            dispatcher.dispatch(
                QueryRequest("delegation.list", self.project, {}),
                ActorContext(uid(99)),
            )
        self.assertEqual(caught.exception.code, "FORBIDDEN")

    def test_query_policy_uses_injected_repository_bundle_factory(self):
        class RecordingFactory:
            def __init__(self, delegate):
                self.delegate = delegate
                self.calls = 0

            def for_read(self, session):
                self.calls += 1
                return self.delegate.for_read(session)

        recording = RecordingFactory(self.bundles)
        definitions = build_delegation_query_definitions(
            read_only_session_factory=self.factory,
            read_repository_bundle_factory=recording,
            clock=lambda: NOW,
        )
        registry = QueryRegistry()
        registry.register(definitions[0])
        registry.freeze()
        dispatcher = QueryDispatcher(
            registry, self.factory, repository_bundle_factory=self.bundles,
        )
        result = dispatcher.dispatch(
            QueryRequest("delegation.list", self.project, {}),
            ActorContext(self.delegate_a),
        )
        self.assertEqual(len(result.data["items"]), 1)
        self.assertEqual(recording.calls, 1)

    def test_delegation_query_application_has_no_sqlite_adapter_dependency(self):
        source = (
            ROOT / "tools/command_layer/delegation_query.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("SQLiteDomainRepositoryBundleFactory", source)
        self.assertNotIn("sqlite_domain_repositories", source)

    def test_read_repository_has_no_mutation_surface(self):
        with self.factory.open() as session:
            repo = self.bundles.for_read(session).delegations
            self.assertFalse(hasattr(repo, "create_delegation"))
            self.assertFalse(hasattr(repo, "revoke_delegation"))


if __name__ == "__main__":
    unittest.main()
