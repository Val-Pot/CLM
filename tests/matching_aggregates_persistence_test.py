import sqlite3
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.matching_aggregates import RequirementSourceMarker
from tools.command_layer.sqlite_domain_repositories import SQLiteMatchingAggregateRepository

from tools.command_layer.participant_matching import (
    ComparisonOperator, EvidencePolicy, PropertyCardinality, PropertyValueType,
    RequirementLevel, TypedPropertyDefinition, TypedPropertyRequirement,
)
from tools.command_layer.platform_identity import (
    ApprovedPlatformPermission, ApprovedPlatformPermissionResolver,
    TRUSTED_ASSIGNMENT_SOURCE, TrustedPlatformAssignment, TrustedPlatformIdentitySnapshot,
)
from tools.command_layer.property_catalog import (
    GLOBAL_AUTHOR_PERMISSION, GLOBAL_PUBLISH_PERMISSION, SQLitePropertyDefinitionCatalog,
)


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-28T10:00:00.000000Z"
LATER = "2026-12-28T10:01:00.000000Z"


def uid(number):
    raw = bytearray(number.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class Uow:
    active = True
    def __init__(self, connection):
        self.connection = connection
    def execute(self, sql, parameters=()):
        return self.connection.execute(sql, parameters)


def assignment(user_id, principal):
    return TrustedPlatformAssignment(
        user_id=user_id, principal_code=principal, scope="PLATFORM",
        valid_from="2026-12-01T00:00:00.000000Z", valid_to=None,
        status="ACTIVE", revoked_at=None, assigned_by_user_id=uid(9),
        source=TRUSTED_ASSIGNMENT_SOURCE,
    )


class MatchingAggregatePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        self.author, self.publisher, self.owner = uid(1), uid(2), uid(3)
        self.project, self.workspace = uid(4), uid(5)
        self.db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(user, NOW) for user in (self.author, self.publisher, self.owner, uid(9))],
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Matching aggregate test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Matching aggregate test", "ACTIVE", NOW),
        )
        self.db.commit()
        snapshots = {
            self.author: TrustedPlatformIdentitySnapshot(
                self.author, True, TRUSTED_ASSIGNMENT_SOURCE,
                (assignment(self.author, "CLM_CATALOG_AUTHOR"),),
            ),
            self.publisher: TrustedPlatformIdentitySnapshot(
                self.publisher, True, TRUSTED_ASSIGNMENT_SOURCE,
                (assignment(self.publisher, "CLM_ADMIN"),),
            ),
        }
        provider = type("Provider", (), {"load_snapshot": lambda _self, user_id: snapshots[user_id]})()
        self.platform = ApprovedPlatformPermissionResolver(
            provider,
            (
                ApprovedPlatformPermission(GLOBAL_AUTHOR_PERMISSION, "CLM_CATALOG_AUTHOR"),
                ApprovedPlatformPermission(GLOBAL_PUBLISH_PERMISSION, "CLM_ADMIN"),
            ),
        )
        self.uow = Uow(self.db)
        self.catalog = SQLitePropertyDefinitionCatalog(
            self.uow, platform_permission_resolver=self.platform,
        )
        self.property_definition = TypedPropertyDefinition(
            property_code="language", value_type=PropertyValueType.STRING,
            cardinality=PropertyCardinality.SINGLE, display_name="Language",
            description="Spoken language", semantic_meaning="Language used for work",
        )
        self.catalog.create_global_definition(
            actor=ActorContext(self.author), property_definition_id=uid(10),
            property_definition_version_id=uid(11), definition=self.property_definition,
            created_at=NOW,
        )
        self.catalog.publish_version(
            actor=ActorContext(self.publisher), property_definition_version_id=uid(11),
            published_at=LATER, publication_reason="Approved language definition",
        )
        self.authorization_calls = []
        def authorize(*, actor, action, project_id, occurred_at):
            self.authorization_calls.append((actor.actor_user_id, action, project_id))
            if action.startswith("matching.catalog.template."):
                return actor.actor_user_id in {self.author, self.publisher}
            return actor.actor_user_id == self.owner and project_id == self.project
        self.repo = SQLiteMatchingAggregateRepository(self.uow, authorize=authorize)

    def tearDown(self):
        self.db.close()

    def test_role_template_requirement_set_and_requirement_version_round_trip(self):
        role = self.repo.create_role_template(
            actor=ActorContext(self.author), role_template_id=uid(20),
            role_template_version_id=uid(21), role_template_code="ENGINEER",
            display_name="Engineer", created_at=NOW,
        )
        self.repo.add_role_template_property(
            actor=ActorContext(self.author), role_template_version_id=role["role_template_version_id"],
            property_definition_version_id=uid(11),
            recommended_requirement_level=RequirementLevel.MANDATORY,
            display_order=0, recommendation_rationale="Language is essential",
            occurred_at=NOW,
        )
        published_role = self.repo.publish_role_template(
            actor=ActorContext(self.publisher), role_template_version_id=uid(21),
            published_at=LATER, publication_reason="Reviewed role template",
        )
        self.assertEqual(published_role.version_no, 1)
        self.assertEqual(published_role.properties[0].property_definition_version_id, uid(11))

        requirement_set = self.repo.create_requirement_set(
            actor=ActorContext(self.owner), project_requirement_set_id=uid(22),
            project_id=self.project, role_template_id=uid(20), created_at=NOW,
        )
        draft = self.repo.create_requirement_version(
            actor=ActorContext(self.owner), requirement_version_id=uid(23),
            project_requirement_set_id=requirement_set.project_requirement_set_id,
            role_template_version_id=uid(21), created_at=NOW,
        )
        typed = TypedPropertyRequirement(
            definition=self.property_definition, level=RequirementLevel.MANDATORY,
            operator=ComparisonOperator.EXACT, accepted_values=("FR",),
            evidence_policy=EvidencePolicy.ATTACHED, negotiable=False,
        )
        self.repo.add_requirement_item(
            actor=ActorContext(self.owner), requirement_version_id=draft["requirement_version_id"],
            requirement_item_id=uid(24), property_definition_version_id=uid(11),
            requirement=typed, source_marker=RequirementSourceMarker.ROLE_TEMPLATE_DEFAULT,
            rationale="Default language requirement", occurred_at=NOW,
        )
        published = self.repo.publish_requirement_version(
            actor=ActorContext(self.owner), requirement_version_id=uid(23),
            published_at=LATER, publication_reason="Project requirements approved",
        )
        self.assertEqual(published.version_no, 1)
        self.assertEqual(published.role_template_version_id, uid(21))
        self.assertEqual(published.items[0].requirement.accepted_values, ("FR",))
        self.assertEqual(published.items[0].requirement.evidence_policy, EvidencePolicy.ATTACHED)
        self.assertEqual(self.repo.get_requirement_version(uid(23)), published)

    def test_project_cannot_pin_an_unpublished_or_foreign_template_version(self):
        role = self.repo.create_role_template(
            actor=ActorContext(self.author), role_template_id=uid(30),
            role_template_version_id=uid(31), role_template_code="DESIGNER",
            display_name="Designer", created_at=NOW,
        )
        self.repo.create_requirement_set(
            actor=ActorContext(self.owner), project_requirement_set_id=uid(32),
            project_id=self.project, role_template_id=role["role_template_id"], created_at=NOW,
        )
        with self.assertRaises(CommandError):
            self.repo.create_requirement_version(
                actor=ActorContext(self.owner), requirement_version_id=uid(33),
                project_requirement_set_id=uid(32), role_template_version_id=uid(31),
                created_at=NOW,
            )

    def test_repository_fails_closed_without_authorization(self):
        with self.assertRaises(CommandError):
            SQLiteMatchingAggregateRepository(self.uow, authorize=None)

    def test_draft_edit_is_owner_only_and_published_snapshots_are_immutable(self):
        role = self.repo.create_role_template(
            actor=ActorContext(self.author), role_template_id=uid(40),
            role_template_version_id=uid(41), role_template_code="ANALYST",
            display_name="Analyst", created_at=NOW,
        )
        with self.assertRaises(CommandError):
            self.repo.add_role_template_property(
                actor=ActorContext(self.publisher), role_template_version_id=uid(41),
                property_definition_version_id=uid(11),
                recommended_requirement_level=RequirementLevel.PREFERRED,
                display_order=0, recommendation_rationale=None, occurred_at=NOW,
            )
        self.repo.add_role_template_property(
            actor=ActorContext(self.author), role_template_version_id=uid(41),
            property_definition_version_id=uid(11),
            recommended_requirement_level=RequirementLevel.PREFERRED,
            display_order=0, recommendation_rationale=None, occurred_at=NOW,
        )
        self.repo.publish_role_template(
            actor=ActorContext(self.publisher), role_template_version_id=uid(41),
            published_at=LATER, publication_reason="Reviewed",
        )
        with self.assertRaises(CommandError):
            self.repo.add_role_template_property(
                actor=ActorContext(self.author), role_template_version_id=uid(41),
                property_definition_version_id=uid(11),
                recommended_requirement_level=RequirementLevel.MANDATORY,
                display_order=1, recommendation_rationale=None, occurred_at=LATER,
            )


if __name__ == "__main__":
    unittest.main()
