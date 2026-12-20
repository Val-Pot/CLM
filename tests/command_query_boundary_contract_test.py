"""Cross-boundary CI tests for Command and Query interaction."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, CommandExecutionPipeline,
    LockBackend,
)
from tools.command_layer.query import (
    QueryAccessFacts, QueryDefinition, QueryDispatcher, QueryRegistry,
    QueryRequest, ReadModel,
)
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWork, SQLiteUnitOfWorkFactory
from tools.command_layer.repositories import WriteRepository


class ProjectStateReadRepository:
    def __init__(self, session):
        self._session = session

    def get_state(self, project_id):
        row = self._session.fetch_one(
            "SELECT version, value FROM project_state WHERE project_id = ?", (project_id,)
        )
        return {"version": row[0], "value": row[1]}


class BoundaryReadRepositoryBundleFactory:
    def for_read(self, session):
        class Bundle:
            def __init__(self, active_session):
                self.state = ProjectStateReadRepository(active_session)
        return Bundle(session)


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class CommandQueryBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "clm-boundary.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("""
            CREATE TABLE project_state (
                project_id BLOB PRIMARY KEY,
                version INTEGER NOT NULL,
                value TEXT NOT NULL
            )
        """)
        self.project = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")
        self.actor_id = bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f")
        self.participant = bytes.fromhex("01890f3e7c027cc398c4dc0c0c07398f")
        self.db.execute(
            "INSERT INTO project_state VALUES (?, 0, 'initial')", (self.project,)
        )
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.command_facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.participant,
            participant_user_id=self.actor_id,
            participant_project_id=self.project,
            direct_grant_valid=True,
            grant_project_id=self.project,
            grant_permission_code="sample.update",
        )
        self.query_registry = QueryRegistry()
        self.query_registry.register(QueryDefinition(
            name="project.state",
            access_resolver=lambda actor, project, filters: QueryAccessFacts(
                user_active=True, participant_active=True,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project, query_allowed=True,
            ),
            handler=lambda repo, actor, project, filters: ReadModel(
                repo.state.get_state(project)
            ),
        ))
        self.query_registry.freeze()
        self.query = QueryDispatcher(self.query_registry, SQLiteReadOnlySessionFactory(self.path), BoundaryReadRepositoryBundleFactory())

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def read_state(self):
        return self.query.dispatch(
            QueryRequest("project.state", self.project, {}), self.actor
        ).data

    def execute_command(self, handler):
        return CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db)).execute( actor=self.actor, project_id=self.project,
            permission_code="sample.update", project_ids=[self.project],
            resources={},
            authorization_resolver=lambda *args: self.command_facts,
            lock_backend_factory=lambda uow: NoopLocks(),
            handler=handler,
            audit_writer=lambda context, result: None,
        )

    def test_query_observes_committed_command_state(self):
        self.assertEqual(self.read_state(), {"version": 0, "value": "initial"})

        def update(context):
            repo = WriteRepository(context)
            repo.execute_write(
                "UPDATE project_state SET version = version + 1, value = ? WHERE project_id = ?",
                ("committed", self.project),
            )
            return "updated"

        self.assertEqual(self.execute_command(update), "updated")
        self.assertEqual(self.read_state(), {"version": 1, "value": "committed"})

    def test_query_does_not_observe_rolled_back_command_state(self):
        self.assertEqual(self.read_state(), {"version": 0, "value": "initial"})

        def update_then_fail(context):
            WriteRepository(context).execute_write(
                "UPDATE project_state SET version = 99, value = 'uncommitted' WHERE project_id = ?",
                (self.project,),
            )
            raise RuntimeError("force rollback")

        with self.assertRaises(CommandError) as failure:
            self.execute_command(update_then_fail)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(self.read_state(), {"version": 0, "value": "initial"})

    def test_query_handler_has_no_write_repository_capability(self):
        observed = []

        def handler(repo, actor, project, filters):
            observed.append(repo)
            self.assertFalse(hasattr(repo, "execute_write"))
            self.assertFalse(hasattr(repo, "executemany_write"))
            return ReadModel({"value": repo.state.get_state(project)["value"]})

        registry = QueryRegistry()
        registry.register(QueryDefinition("read.only", lambda a, p, f: QueryAccessFacts(
            True, True, a.actor_user_id, p, True
        ), handler))
        registry.freeze()
        result = QueryDispatcher(registry, SQLiteReadOnlySessionFactory(self.path), BoundaryReadRepositoryBundleFactory()).dispatch(
            QueryRequest("read.only", self.project, {}), self.actor
        )
        self.assertEqual(result.data["value"], "initial")
        self.assertEqual(len(observed), 1)

    def test_query_and_command_have_independent_access_decisions(self):
        # The Command grant is not reused as a Query permission. Query access is
        # independently resolved and denied before its handler is invoked.
        called = []
        registry = QueryRegistry()
        registry.register(QueryDefinition(
            "project.state",
            lambda actor, project, filters: QueryAccessFacts(
                True, True, actor.actor_user_id, project, False
            ),
            lambda *args: called.append(True) or ReadModel({}),
        ))
        registry.freeze()
        query = QueryDispatcher(registry, self.path)
        with self.assertRaises(CommandError) as failure:
            query.dispatch(QueryRequest("project.state", self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(called, [])

    def test_project_scope_mismatch_is_denied_even_when_command_grant_exists(self):
        other_project = bytes.fromhex("01890f3e7c037cc398c4dc0c0c07398f")
        registry = QueryRegistry()
        registry.register(QueryDefinition(
            "project.state",
            lambda actor, project, filters: QueryAccessFacts(
                True, True, actor.actor_user_id, other_project, True
            ),
            lambda *args: ReadModel({"leak": True}),
        ))
        registry.freeze()
        with self.assertRaises(CommandError) as failure:
            QueryDispatcher(registry, self.path).dispatch(
                QueryRequest("project.state", self.project, {}), self.actor
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
