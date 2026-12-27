"""CI contracts for ContributionInput own/project visibility and nested values."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.query import (
    QueryAccessFacts, QueryDefinition, QueryDispatcher, QueryRegistry, QueryRequest,
)
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.contribution_input_query import (
    read_own_contribution_inputs, read_project_contribution_inputs,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class ContributionInputQueryContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "contribution-input-query.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.user_a, self.user_b, self.outsider = uid(3), uid(4), uid(5)
        self.pp_a, self.pp_b = uid(6), uid(7)
        self.type_id = uid(8)
        self.input_a, self.input_b = uid(9), uid(10)
        self.value_a, self.value_b = uid(11), uid(12)
        self.evidence_a, self.evidence_b = uid(13), uid(14)
        self.actor_a, self.actor_b = ActorContext(self.user_a), ActorContext(self.user_b)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "CI", "ACTIVE", NOW),
        )
        for user in (self.user_a, self.user_b, self.outsider):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user, "ACTIVE", NOW),
            )
        for pp, user in ((self.pp_a, self.user_a), (self.pp_b, self.user_b)):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at)
                   VALUES(?,?,?,?,?)""",
                (pp, self.project, user, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (self.type_id, "CI_TEST", "CI test type", "ACTIVE"),
        )
        for input_id, pp, submitter, description in (
            (self.input_a, self.pp_a, self.user_a, "Own private input"),
            (self.input_b, self.pp_b, self.user_b, "Other participant input"),
        ):
            self.db.execute(
                """INSERT INTO contribution_inputs
                   (contribution_input_id,project_id,project_participant_id,
                    agreement_contribution_rule_id,contribution_type_id,input_kind,
                    description,occurred_at,submitted_at,submitted_by_user_id,
                    status,parameters_json)
                   VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED','{"secret":"not exposed"}')""",
                (input_id, self.project, pp, self.type_id, "WORK_RESULT",
                 description, None, NOW, submitter),
            )
        self.db.executemany(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,
                value_role,currency_code) VALUES(?,?,?,?,?,?)""",
            (
                (self.value_a, self.input_a, "1.2500", "HOUR", "EFFORT", None),
                (self.value_b, self.input_b, "25.00", None, "MONETARY_AMOUNT", "MAD"),
            ),
        )
        self.db.executemany(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,filename,mime_type,size_bytes,description,created_at,checksum)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                (self.evidence_a,self.project,self.user_a,"DOCUMENT","CI_PRIVATE",
                 "private://internal/a","proof-a.pdf","application/pdf","1024",
                 "Evidence for A",NOW,bytes([1])*32),
                (self.evidence_b,self.project,self.user_b,"IMAGE","CI_PRIVATE",
                 "private://internal/b","proof-b.png","image/png","2048",
                 "Evidence for B",NOW,bytes([2])*32),
            ),
        )
        self.db.executemany(
            """INSERT INTO contribution_input_evidence
               (contribution_input_evidence_id,project_id,contribution_input_id,
                evidence_id,relation_description) VALUES(?,?,?,?,?)""",
            (
                (uid(15),self.project,self.input_a,self.evidence_a,"Supports A"),
                (uid(16),self.project,self.input_b,self.evidence_b,"Supports B"),
            ),
        )
        self.db.commit()
        self.grants = {
            self.user_a: {"contribution_input.view_own", "contribution_input.view_project"},
            self.user_b: {"contribution_input.view_own"},
        }
        self.registry = QueryRegistry()
        self.registry.register(QueryDefinition(
            name="contribution_input.list_own",
            access_resolver=lambda actor, project, filters: self.resolve_access(
                actor, project, "contribution_input.view_own"
            ),
            handler=read_own_contribution_inputs,
        ))
        self.registry.register(QueryDefinition(
            name="contribution_input.list_project",
            access_resolver=lambda actor, project, filters: self.resolve_access(
                actor, project, "contribution_input.view_project"
            ),
            handler=read_project_contribution_inputs,
        ))
        self.registry.freeze()
        self.dispatcher = QueryDispatcher(
            self.registry, SQLiteReadOnlySessionFactory(self.path), SQLiteDomainRepositoryBundleFactory()
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def resolve_access(self, actor, project_id, permission):
        user = self.db.execute(
            "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
        ).fetchone()
        participant = self.db.execute(
            """SELECT status,left_at FROM project_participants
               WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL
               ORDER BY joined_at DESC LIMIT 1""",
            (project_id, actor.actor_user_id),
        ).fetchone()
        return QueryAccessFacts(
            user_active=bool(user and user[0] == "ACTIVE"),
            participant_active=bool(
                participant and participant[0] == "ACTIVE" and participant[1] is None
            ),
            participant_user_id=actor.actor_user_id,
            participant_project_id=project_id,
            query_allowed=permission in self.grants.get(actor.actor_user_id, set()),
        )

    def test_own_query_returns_only_actor_inputs_and_their_values(self):
        result = self.dispatcher.dispatch(
            QueryRequest("contribution_input.list_own", self.project, {}),
            self.actor_a,
        )
        self.assertEqual(len(result.data["items"]), 1)
        item = result.data["items"][0]
        self.assertEqual(item["id"], self.input_a.hex())
        self.assertEqual(item["project_participant_id"], self.pp_a.hex())
        self.assertEqual(item["description"], "Own private input")
        self.assertEqual(item["values"], ({
            "id": self.value_a.hex(), "value": "1.2500", "unit": "HOUR",
            "value_role": "EFFORT", "currency_code": None,
        },))
        self.assertNotIn("parameters_json", item)
        self.assertNotIn("submitted_by_user_id", item)
        self.assertNotIn("secret", str(item))
        self.assertNotIn("actor_user_id", item)
        self.assertNotIn("permission", item)
        self.assertEqual(item["evidence"], ({
            "id": self.evidence_a.hex(),
            "evidence_type": "DOCUMENT",
            "filename": "proof-a.pdf",
            "mime_type": "application/pdf",
            "size_bytes": "1024",
            "description": "Evidence for A",
            "created_at": NOW,
        },))
        self.assertNotIn("uri_or_storage_key", str(item))
        self.assertNotIn("private://internal", str(item))

    def test_project_query_returns_project_inputs_and_nested_values(self):
        result = self.dispatcher.dispatch(
            QueryRequest("contribution_input.list_project", self.project, {}),
            self.actor_a,
        )
        items = result.data["items"]
        self.assertEqual({item["id"] for item in items}, {
            self.input_a.hex(), self.input_b.hex()
        })
        by_id = {item["id"]: item for item in items}
        self.assertEqual(by_id[self.input_b.hex()]["values"][0]["value"], "25.00")
        self.assertEqual(by_id[self.input_b.hex()]["values"][0]["currency_code"], "MAD")
        self.assertEqual(by_id[self.input_b.hex()]["evidence"][0]["id"], self.evidence_b.hex())
        self.assertNotIn("uri_or_storage_key", str(items))
        self.assertNotIn("private://internal", str(items))

    def test_project_query_rejects_foreign_participant_reference_on_input(self):
        other_project, foreign_participant = uid(50), uid(51)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project,self.workspace,"Foreign participant project","ACTIVE",NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (foreign_participant,other_project,self.user_b,NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE contribution_inputs SET project_participant_id=? WHERE contribution_input_id=?",
            (foreign_participant,self.input_b),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.dispatch(
                QueryRequest("contribution_input.list_project",self.project,{}),
                self.actor_a,
            )
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_own_query_does_not_allow_actor_or_participant_filter_override(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.dispatch(
                QueryRequest(
                    "contribution_input.list_own", self.project,
                    {"project_participant_id": self.pp_b},
                ),
                self.actor_a,
            )
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")

    def test_exact_query_permission_is_required(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.dispatch(
                QueryRequest("contribution_input.list_project", self.project, {}),
                self.actor_b,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_project_membership_is_required_even_with_project_view_grant(self):
        outsider_actor = ActorContext(self.outsider)
        self.grants[self.outsider] = {"contribution_input.view_project"}
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.dispatch(
                QueryRequest("contribution_input.list_project", self.project, {}),
                outsider_actor,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_own_query_is_denied_after_project_exit(self):
        self.db.execute(
            "UPDATE project_participants SET status='LEFT',left_at=? WHERE project_participant_id=?",
            (NOW, self.pp_a),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.dispatch(
                QueryRequest("contribution_input.list_own", self.project, {}),
                self.actor_a,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_evidence_link_cannot_cross_project_or_duplicate_parent_pair(self):
        other_project = uid(40)
        other_evidence = uid(41)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project, self.workspace, "Other", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,created_at)
               VALUES(?,?,?,'DOCUMENT','CI_PRIVATE','private://other',?)""",
            (other_evidence, other_project, self.user_a, NOW),
        )
        self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO contribution_input_evidence
                   (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id)
                   VALUES(?,?,?,?)""",
                (uid(42), self.project, self.input_a, other_evidence),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO contribution_input_evidence
                   (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id)
                   VALUES(?,?,?,?)""",
                (uid(43), self.project, self.input_a, self.evidence_a),
            )
        self.db.rollback()

    def test_rejoining_restores_own_visibility_to_old_participation_inputs(self):
        self.db.execute(
            "UPDATE project_participants SET status='LEFT',left_at=? WHERE project_participant_id=?",
            (NOW, self.pp_a),
        )
        self.db.execute(
            """UPDATE project_participants
               SET status='ACTIVE',left_at=NULL
               WHERE project_participant_id=? AND project_id=? AND user_id=?
                 AND status='LEFT' AND left_at IS NOT NULL""",
            (self.pp_a, self.project, self.user_a),
        )
        self.db.commit()
        result = self.dispatcher.dispatch(
            QueryRequest("contribution_input.list_own", self.project, {}),
            self.actor_a,
        )
        self.assertEqual(len(result.data["items"]), 1)
        self.assertEqual(result.data["items"][0]["id"], self.input_a.hex())
        self.assertEqual(
            result.data["items"][0]["project_participant_id"], self.pp_a.hex()
        )

    def test_query_is_scoped_to_requested_project(self):
        other_project = uid(20)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project, self.workspace, "Other", "ACTIVE", NOW),
        )
        with self.assertRaises(CommandError) as failure:
            self.dispatcher.dispatch(
                QueryRequest("contribution_input.list_own", other_project, {}),
                self.actor_a,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        with self.assertRaises(CommandError) as project_failure:
            self.dispatcher.dispatch(
                QueryRequest("contribution_input.list_project", other_project, {}),
                self.actor_a,
            )
        self.assertEqual(project_failure.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
