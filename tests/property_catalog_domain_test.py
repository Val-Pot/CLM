import json
import sqlite3
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, DelegationFacts,
)
from tools.command_layer.participant_matching import (
    PropertyCardinality, PropertyValueType, TypedPropertyDefinition,
)
from tools.command_layer.platform_identity import (
    ApprovedPlatformPermission, ApprovedPlatformPermissionResolver,
    TRUSTED_ASSIGNMENT_SOURCE, TrustedPlatformAssignment,
    TrustedPlatformIdentitySnapshot,
)
from tools.command_layer.property_catalog import (
    GLOBAL_AUTHOR_PERMISSION, GLOBAL_PUBLISH_PERMISSION, PROJECT_PERMISSION,
    PropertyDefinitionScope, PropertyDefinitionVersionStatus,
    SQLitePropertyDefinitionCatalog,
)


NOW = "2026-12-28T10:00:00.000000Z"
LATER = "2026-12-28T10:01:00.000000Z"
ROOT = Path(__file__).resolve().parents[1]


def uid(number):
    raw = bytearray(number.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class Uow:
    active = True
    def __init__(self, connection):
        self.connection = connection
    def execute(self, statement, parameters=()):
        return self.connection.execute(statement, parameters)


class FakePlatformIdentityProvider:
    def __init__(self, snapshots):
        self.snapshots = snapshots
    def load_snapshot(self, user_id):
        return self.snapshots[user_id]


def platform_assignment(user_id, principal, issuer):
    return TrustedPlatformAssignment(
        user_id=user_id, principal_code=principal, scope="PLATFORM",
        valid_from="2026-12-01T00:00:00.000000Z", valid_to=None,
        status="ACTIVE", revoked_at=None, assigned_by_user_id=issuer,
        source=TRUSTED_ASSIGNMENT_SOURCE,
    )


def make_platform_resolver(assignments_by_user):
    snapshots = {
        user_id: TrustedPlatformIdentitySnapshot(
            user_id, True, TRUSTED_ASSIGNMENT_SOURCE, tuple(assignments)
        )
        for user_id, assignments in assignments_by_user.items()
    }
    provider = FakePlatformIdentityProvider(snapshots)
    approved = (
        ApprovedPlatformPermission(GLOBAL_AUTHOR_PERMISSION, "CLM_CATALOG_AUTHOR"),
        ApprovedPlatformPermission(GLOBAL_PUBLISH_PERMISSION, "CLM_ADMIN"),
    )
    return ApprovedPlatformPermissionResolver(provider, approved)


class PropertyCatalogTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        self.project = uid(1)
        self.workspace = uid(2)
        self.author = uid(3)
        self.admin = uid(4)
        self.founder = uid(5)
        self.delegate = uid(6)
        self.project_manager = uid(7)
        self.issuer = uid(8)
        self.db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(x, NOW) for x in (
                self.author, self.admin, self.founder, self.delegate,
                self.project_manager, self.issuer,
            )],
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Workspace", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Project", "ACTIVE", NOW),
        )
        self.db.commit()
        self.platform = make_platform_resolver({
            self.author: [platform_assignment(self.author, "CLM_CATALOG_AUTHOR", self.issuer)],
            self.admin: [platform_assignment(self.admin, "CLM_ADMIN", self.issuer)],
            self.issuer: [],
        })
        self.project_facts = {}
        def resolve_project(uow, actor, project_id, permission_code, now):
            return self.project_facts.get(actor.actor_user_id)
        self.project_resolver = resolve_project

    def tearDown(self):
        self.db.close()

    def catalog(self, *, platform=None, project=True):
        return SQLitePropertyDefinitionCatalog(
            Uow(self.db), platform_permission_resolver=platform,
            project_authorization_resolver=self.project_resolver if project else None,
        )

    def founder_facts(self, actor):
        return AuthorizationFacts(
            user_active=True, participant_active=True, participant_id=uid(50),
            participant_user_id=actor.actor_user_id, participant_project_id=self.project,
            direct_grant_valid=True, grant_project_id=self.project,
            grant_permission_code=PROJECT_PERMISSION,
        )

    def delegate_facts(self, actor):
        return AuthorizationFacts(
            user_active=True, participant_active=True, participant_id=uid(51),
            participant_user_id=actor.actor_user_id, participant_project_id=self.project,
            direct_grant_valid=False, grant_project_id=self.project,
            grant_permission_code=PROJECT_PERMISSION,
            delegation=DelegationFacts(
                delegation_id=uid(52), delegator_user_id=self.founder,
                delegate_user_id=actor.actor_user_id, project_id=self.project,
                permission_code=PROJECT_PERMISSION, object_id=None,
                active=True, source_grant_valid=True,
            ),
        )

    def definition(self, code="spoken_languages"):
        return TypedPropertyDefinition(
            property_code=code, value_type=PropertyValueType.ENUM,
            cardinality=PropertyCardinality.COLLECTION,
            enum_values=frozenset({"FR", "EN", "ES"}),
            candidate_declaration_allowed=True, input_value_allowed=True,
            display_name=code.replace("_", " ").title(),
            description=f"Test catalogue definition for {code}.",
            semantic_meaning=f"Defines the test semantics for property {code}.",
        )

    def test_global_catalog_author_prepares_and_distinct_admin_publishes(self):
        repo = self.catalog(platform=self.platform, project=False)
        root, draft = repo.create_global_definition(
            actor=ActorContext(self.author), property_definition_id=uid(10),
            property_definition_version_id=uid(11), definition=self.definition(), created_at=NOW,
        )
        self.assertEqual(root.scope, PropertyDefinitionScope.GLOBAL)
        self.assertEqual(draft.status, PropertyDefinitionVersionStatus.DRAFT)
        self.assertIsNone(repo.get_version(property_definition_version_id=uid(11)))
        with self.assertRaises(CommandError):
            repo.publish_version(
                actor=ActorContext(self.author), property_definition_version_id=uid(11),
                published_at=LATER, publication_reason="attempted self-publication",
            )
        published = repo.publish_version(
            actor=ActorContext(self.admin), property_definition_version_id=uid(11),
            published_at=LATER, publication_reason="Reviewed global property semantics",
        )
        self.assertEqual(published.version_no, 1)
        self.assertEqual(published.published_by_user_id, self.admin)
        self.assertEqual(published.definition.display_name, "Spoken Languages")
        self.assertEqual(published.definition.description, "Test catalogue definition for spoken_languages.")
        self.assertEqual(repo.get_version(property_definition_version_id=uid(11)), published)

    def test_global_admin_cannot_prepare_and_catalog_author_cannot_publish(self):
        repo = self.catalog(platform=self.platform, project=False)
        with self.assertRaises(CommandError):
            repo.create_global_definition(
                actor=ActorContext(self.admin), property_definition_id=uid(12),
                property_definition_version_id=uid(13), definition=self.definition("availability"),
                created_at=NOW,
            )
        repo.create_global_definition(
            actor=ActorContext(self.author), property_definition_id=uid(14),
            property_definition_version_id=uid(15), definition=self.definition("availability"),
            created_at=NOW,
        )
        with self.assertRaises(CommandError):
            repo.create_global_definition(
                actor=ActorContext(self.author), property_definition_id=uid(16),
                property_definition_version_id=uid(17), definition=self.definition("availability"),
                created_at=NOW,
            )

    def test_global_author_with_both_platform_principals_still_cannot_publish_own_version(self):
        dual = make_platform_resolver({
            self.author: [
                platform_assignment(self.author, "CLM_CATALOG_AUTHOR", self.issuer),
                platform_assignment(self.author, "CLM_ADMIN", self.issuer),
            ],
        })
        repo = self.catalog(platform=dual, project=False)
        repo.create_global_definition(
            actor=ActorContext(self.author), property_definition_id=uid(16),
            property_definition_version_id=uid(17), definition=self.definition("shift_type"),
            created_at=NOW,
        )
        with self.assertRaises(CommandError):
            repo.publish_version(
                actor=ActorContext(self.author), property_definition_version_id=uid(17),
                published_at=LATER, publication_reason="same-user author and publisher",
            )

    def test_project_founder_creates_and_publishes_project_extension(self):
        actor = ActorContext(self.founder)
        self.project_facts[self.founder] = self.founder_facts(actor)
        repo = self.catalog()
        root, draft = repo.create_project_definition(
            actor=actor, project_id=self.project, property_definition_id=uid(20),
            property_definition_version_id=uid(21), definition=self.definition("site_access"),
            created_at=NOW,
        )
        published = repo.publish_version(
            actor=actor, property_definition_version_id=draft.property_definition_version_id,
            published_at=LATER, publication_reason="Project-specific site access requirement",
        )
        self.assertEqual(root.scope, PropertyDefinitionScope.PROJECT)
        self.assertEqual(root.owner_project_id, self.project)
        self.assertEqual(published.version_no, 1)
        self.assertEqual(published.published_by_user_id, self.founder)

    def test_explicit_project_delegate_can_publish_but_project_manager_cannot(self):
        founder = ActorContext(self.founder)
        delegate = ActorContext(self.delegate)
        self.project_facts[self.founder] = self.founder_facts(founder)
        self.project_facts[self.delegate] = self.delegate_facts(delegate)
        repo = self.catalog()
        _, draft = repo.create_project_definition(
            actor=founder, project_id=self.project, property_definition_id=uid(22),
            property_definition_version_id=uid(23), definition=self.definition("night_shift"),
            created_at=NOW,
        )
        published = repo.publish_version(
            actor=delegate, property_definition_version_id=uid(23),
            published_at=LATER, publication_reason="Published by explicitly delegated Project authority",
        )
        self.assertEqual(published.published_by_user_id, self.delegate)
        with self.assertRaises(CommandError):
            repo.create_project_definition(
                actor=ActorContext(self.project_manager), project_id=self.project,
                property_definition_id=uid(24), property_definition_version_id=uid(25),
                definition=self.definition("manager_only"), created_at=LATER,
            )

    def test_project_delegate_must_have_exact_active_project_scoped_permission(self):
        delegate = ActorContext(self.delegate)
        self.project_facts[self.delegate] = AuthorizationFacts(
            user_active=True, participant_active=True, participant_id=uid(51),
            participant_user_id=self.delegate, participant_project_id=self.project,
            direct_grant_valid=False, grant_project_id=self.project,
            grant_permission_code=PROJECT_PERMISSION,
            delegation=DelegationFacts(
                delegation_id=uid(52), delegator_user_id=self.founder,
                delegate_user_id=self.delegate, project_id=self.project,
                permission_code="matching.session.manage", object_id=None,
                active=True, source_grant_valid=True,
            ),
        )
        with self.assertRaises(CommandError):
            self.catalog().create_project_definition(
                actor=delegate, project_id=self.project,
                property_definition_id=uid(26), property_definition_version_id=uid(27),
                definition=self.definition("bad_delegation"), created_at=NOW,
            )

    def test_project_extension_cannot_shadow_global_code(self):
        global_repo = self.catalog(platform=self.platform, project=False)
        global_repo.create_global_definition(
            actor=ActorContext(self.author), property_definition_id=uid(30),
            property_definition_version_id=uid(31), definition=self.definition("work_location"),
            created_at=NOW,
        )
        actor = ActorContext(self.founder)
        self.project_facts[self.founder] = self.founder_facts(actor)
        with self.assertRaises(CommandError):
            self.catalog().create_project_definition(
                actor=actor, project_id=self.project,
                property_definition_id=uid(32), property_definition_version_id=uid(33),
                definition=self.definition("work_location"), created_at=NOW,
            )

    def test_project_property_versions_are_sequential_and_immutable_after_publish(self):
        actor = ActorContext(self.founder)
        self.project_facts[self.founder] = self.founder_facts(actor)
        repo = self.catalog()
        _, first = repo.create_project_definition(
            actor=actor, project_id=self.project, property_definition_id=uid(40),
            property_definition_version_id=uid(41), definition=self.definition("vehicle_class"),
            created_at=NOW,
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO property_definition_versions
                   (property_definition_version_id,property_definition_id,version_no,status,
                    display_name,description,semantic_meaning,value_type,cardinality,unit_code,
                    enum_values_json,allow_empty_collection,candidate_declaration_allowed,
                    input_value_allowed,created_by_user_id,created_at,published_by_user_id,
                    published_at,publication_reason)
                   VALUES(?,?,NULL,'DRAFT','Bad enum','Invalid values','Invalid enum domain',
                          'ENUM','SINGLE',NULL,'[1]',0,1,1,?,?,NULL,NULL,NULL)""",
                (uid(44), uid(40), self.founder, NOW),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO property_definition_versions
                   (property_definition_version_id,property_definition_id,version_no,status,
                    display_name,description,semantic_meaning,value_type,cardinality,unit_code,
                    enum_values_json,allow_empty_collection,candidate_declaration_allowed,
                    input_value_allowed,created_by_user_id,created_at,published_by_user_id,
                    published_at,publication_reason)
                   VALUES(?,?,1,'PUBLISHED','Forged','Forged definition','Forged meaning',
                          'STRING','SINGLE',NULL,'[]',0,1,1,?,?,?,?,'forged')""",
                (uid(43), uid(40), self.founder, NOW, self.founder, LATER),
            )
        one = repo.publish_version(
            actor=actor, property_definition_version_id=uid(41),
            published_at=LATER, publication_reason="Initial definition",
        )
        second = repo.create_project_version(
            actor=actor, project_id=self.project, property_definition_id=uid(40),
            property_definition_version_id=uid(42),
            definition=TypedPropertyDefinition(
                "vehicle_class", PropertyValueType.STRING,
                candidate_declaration_allowed=True, input_value_allowed=False,
                display_name="Vehicle class", description="Vehicle category used in the project.",
                semantic_meaning="The normalized category of vehicle the participant operates.",
            ),
            created_at="2026-12-28T10:02:00.000000Z",
        )
        two = repo.publish_version(
            actor=actor, property_definition_version_id=uid(42),
            published_at="2026-12-28T10:03:00.000000Z",
            publication_reason="Clarified vehicle class semantics",
        )
        self.assertEqual((one.version_no, two.version_no), (1, 2))
        self.assertEqual(repo.get_version(property_definition_version_id=uid(41)).definition.value_type, PropertyValueType.ENUM)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE property_definition_versions SET value_type='BOOLEAN' WHERE property_definition_version_id=?",
                (uid(41),),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM property_definition_versions WHERE property_definition_version_id=?", (uid(41),))

    def test_draft_update_is_limited_to_author_and_stable_code(self):
        actor = ActorContext(self.founder)
        other = ActorContext(self.delegate)
        self.project_facts[self.founder] = self.founder_facts(actor)
        self.project_facts[self.delegate] = self.delegate_facts(other)
        repo = self.catalog()
        repo.create_project_definition(
            actor=actor, project_id=self.project, property_definition_id=uid(50),
            property_definition_version_id=uid(51), definition=self.definition("work_region"),
            created_at=NOW,
        )
        changed = repo.update_draft(
            actor=actor, property_definition_version_id=uid(51),
            definition=TypedPropertyDefinition(
                "work_region", PropertyValueType.STRING,
                candidate_declaration_allowed=True, input_value_allowed=False,
                display_name="Work region", description="The region in which the participant can work.",
                semantic_meaning="Geographic service region declared by the participant.",
            ), now=LATER,
        )
        self.assertEqual(changed.definition.value_type, PropertyValueType.STRING)
        with self.assertRaises(CommandError):
            repo.update_draft(
                actor=other, property_definition_version_id=uid(51),
                definition=self.definition("work_region"), now=LATER,
            )
        with self.assertRaises(CommandError):
            repo.update_draft(
                actor=actor, property_definition_version_id=uid(51),
                definition=self.definition("another_code"), now=LATER,
            )

    def test_retired_definition_cannot_receive_new_versions(self):
        actor = ActorContext(self.founder)
        self.project_facts[self.founder] = self.founder_facts(actor)
        repo = self.catalog()
        repo.create_project_definition(
            actor=actor, project_id=self.project, property_definition_id=uid(60),
            property_definition_version_id=uid(61), definition=self.definition("work_permit"),
            created_at=NOW,
        )
        repo.retire_definition(actor=actor, property_definition_id=uid(60), now=LATER)
        with self.assertRaises(CommandError):
            repo.create_project_version(
                actor=actor, project_id=self.project, property_definition_id=uid(60),
                property_definition_version_id=uid(62), definition=self.definition("work_permit"),
                created_at="2026-12-28T10:02:00.000000Z",
            )


class PropertyCatalogArchitectureBoundaryTests(unittest.TestCase):
    def test_domain_module_contains_no_sqlite_persistence(self):
        domain = (ROOT / "tools/command_layer/property_catalog.py").read_text(encoding="utf-8")
        adapter = (ROOT / "tools/command_layer/sqlite_property_catalog.py").read_text(encoding="utf-8")
        self.assertNotIn("import sqlite3", domain)
        self.assertNotIn("class SQLitePropertyDefinitionCatalog", domain)
        self.assertNotIn(".execute(", domain)
        self.assertIn("class SQLitePropertyDefinitionCatalog", adapter)
        self.assertIn(".execute(", adapter)
        self.assertIn("from .sqlite_property_catalog import SQLitePropertyDefinitionCatalog", domain)


if __name__ == "__main__":
    unittest.main()
