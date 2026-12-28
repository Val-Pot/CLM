import unittest

from tools.command_layer.core import CommandError
from tools.command_layer.matching_aggregates import (
    ProjectRequirementSet,
    RequirementItem,
    RequirementSourceMarker,
    RequirementVersion,
    RoleTemplatePropertySnapshot,
    RoleTemplateVersion,
)
from tools.command_layer.participant_matching import (
    ComparisonOperator, EvidencePolicy, PropertyCardinality, PropertyValueType,
    RequirementLevel, TypedPropertyDefinition, TypedPropertyRequirement,
)


NOW = "2026-12-28T08:00:00.000000Z"
LATER = "2026-12-28T08:01:00.000000Z"


def uid(number):
    raw = bytearray(number.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


def definition(code="language"):
    return TypedPropertyDefinition(
        property_code=code, value_type=PropertyValueType.STRING,
        cardinality=PropertyCardinality.SINGLE,
    )


class MatchingAggregateTests(unittest.TestCase):
    def setUp(self):
        self.prop = uid(20)
        self.typed = TypedPropertyRequirement(
            definition=definition(), level=RequirementLevel.MANDATORY,
            operator=ComparisonOperator.EXACT, accepted_values=("FR",),
            evidence_policy=EvidencePolicy.NONE,
        )

    def test_published_role_template_is_an_immutable_versioned_snapshot(self):
        snapshot = RoleTemplatePropertySnapshot(
            self.prop, RequirementLevel.MANDATORY, 0, "Required language",
        )
        aggregate = RoleTemplateVersion(
            role_template_version_id=uid(1), role_template_id=uid(2),
            version_no=1, created_by_user_id=uid(3), created_at=NOW,
            published_by_user_id=uid(4), published_at=LATER,
            publication_reason="Initial approved template", properties=(snapshot,),
        )
        self.assertEqual(aggregate.properties, (snapshot,))
        with self.assertRaises((AttributeError, TypeError)):
            aggregate.version_no = 2

    def test_role_template_rejects_same_author_and_publisher(self):
        with self.assertRaises(CommandError):
            RoleTemplateVersion(
                uid(1), uid(2), 1, uid(3), NOW, uid(3), LATER,
                "Invalid separation of duties", (),
            )

    def test_role_template_rejects_duplicate_property_and_order(self):
        first = RoleTemplatePropertySnapshot(uid(20), RequirementLevel.MANDATORY, 0)
        second = RoleTemplatePropertySnapshot(uid(21), RequirementLevel.PREFERRED, 0)
        with self.assertRaises(CommandError):
            RoleTemplateVersion(
                uid(1), uid(2), 1, uid(3), NOW, uid(4), LATER,
                "Duplicate display order", (first, second),
            )

    def test_project_requirement_set_is_project_and_template_anchored(self):
        aggregate = ProjectRequirementSet(uid(1), uid(2), uid(3), uid(4), NOW)
        self.assertEqual(aggregate.project_id, uid(2))
        self.assertEqual(aggregate.role_template_id, uid(3))

    def test_requirement_item_pins_typed_definition_and_origin(self):
        item = RequirementItem(
            uid(10), self.prop, self.typed, RequirementSourceMarker.ROLE_TEMPLATE_DEFAULT,
        )
        self.assertEqual(item.requirement.definition.property_code, "language")
        self.assertEqual(item.source_marker, RequirementSourceMarker.ROLE_TEMPLATE_DEFAULT)

    def test_requirement_item_rejects_invalid_negotiation_policy(self):
        invalid = TypedPropertyRequirement(
            definition=definition(), level=RequirementLevel.MANDATORY,
            operator=ComparisonOperator.EXACT, accepted_values=("FR",),
            evidence_policy=EvidencePolicy.NONE,
        )
        with self.assertRaises(CommandError):
            RequirementItem(uid(10), self.prop, invalid, "PROJECT_ADDITION")

    def test_requirement_version_contains_complete_unique_snapshot(self):
        item = RequirementItem(
            uid(10), self.prop, self.typed, RequirementSourceMarker.PROJECT_ADDITION,
            rationale="Added for this project",
        )
        aggregate = RequirementVersion(
            requirement_version_id=uid(1), project_requirement_set_id=uid(2),
            project_id=uid(3), role_template_id=uid(4), role_template_version_id=uid(5),
            version_no=1, created_by_user_id=uid(6), created_at=NOW,
            published_by_user_id=uid(7), published_at=LATER,
            publication_reason="Approved project requirements", items=(item,),
        )
        self.assertEqual(aggregate.items, (item,))
        self.assertEqual(aggregate.role_template_version_id, uid(5))

    def test_requirement_version_rejects_duplicate_property_snapshots(self):
        one = RequirementItem(uid(10), self.prop, self.typed, RequirementSourceMarker.PROJECT_ADDITION)
        two = RequirementItem(uid(11), self.prop, self.typed, RequirementSourceMarker.PROJECT_OVERRIDE)
        with self.assertRaises(CommandError):
            RequirementVersion(
                uid(1), uid(2), uid(3), uid(4), uid(5), 1,
                uid(6), NOW, uid(7), LATER, "Duplicate property", (one, two),
            )

    def test_requirement_version_rejects_same_author_and_publisher(self):
        with self.assertRaises(CommandError):
            RequirementVersion(
                uid(1), uid(2), uid(3), uid(4), uid(5), 1,
                uid(6), NOW, uid(6), LATER, "Invalid separation of duties", (),
            )

    def test_published_aggregates_reject_noncanonical_timestamps(self):
        with self.assertRaises(CommandError):
            ProjectRequirementSet(uid(1), uid(2), uid(3), uid(4), "2026-12-28")
        with self.assertRaises(CommandError):
            RoleTemplateVersion(
                uid(1), uid(2), 1, uid(3), NOW, uid(4), "2026-12-28",
                "Bad timestamp", (),
            )


if __name__ == "__main__":
    unittest.main()
