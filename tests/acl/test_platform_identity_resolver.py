import unittest
from tools.command_layer.platform_identity import (
    ApprovedPlatformPermission, ApprovedPlatformPermissionResolver,
    PlatformAuthorizationError, TRUSTED_ASSIGNMENT_SOURCE,
    TrustedPlatformAssignment, TrustedPlatformIdentitySnapshot,
    require_separation_of_duties,
)
NOW = "2026-12-28T12:00:00.000000Z"
USER = b"u" * 16
OTHER = b"a" * 16
class FakeTrustedIdentityProvider:
    def __init__(self, snapshot): self.snapshot = snapshot
    def load_snapshot(self, user_id): return self.snapshot
class FailingTrustedIdentityProvider:
    def load_snapshot(self, user_id): raise RuntimeError("control plane unavailable")
def assignment(principal="CLM_CATALOG_AUTHOR", **changes):
    values = dict(user_id=USER, principal_code=principal, scope="PLATFORM",
        valid_from="2026-12-01T00:00:00.000000Z", valid_to=None, status="ACTIVE",
        revoked_at=None, assigned_by_user_id=OTHER, source=TRUSTED_ASSIGNMENT_SOURCE)
    values.update(changes)
    return TrustedPlatformAssignment(**values)
def resolver(assignments, *, user_active=True, source=TRUSTED_ASSIGNMENT_SOURCE, approved=None, user_id=USER):
    snapshot = TrustedPlatformIdentitySnapshot(user_id, user_active, source, tuple(assignments))
    grants = approved if approved is not None else (
        ApprovedPlatformPermission("matching.catalog.author", "CLM_CATALOG_AUTHOR"),
        ApprovedPlatformPermission("matching.catalog.publish", "CLM_ADMIN"))
    return ApprovedPlatformPermissionResolver(FakeTrustedIdentityProvider(snapshot), grants)
class PlatformIdentityResolverTests(unittest.TestCase):
    def test_exact_author_principal_resolves_only_author_permission(self):
        r = resolver([assignment()])
        self.assertEqual(r.resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW).principal_code, "CLM_CATALOG_AUTHOR")
        self.assertIsNone(r.resolve(user_id=USER, permission_code="matching.catalog.publish", now=NOW))
    def test_provider_outage_fails_closed_without_fallback(self):
        r = ApprovedPlatformPermissionResolver(
            FailingTrustedIdentityProvider(),
            (ApprovedPlatformPermission("matching.catalog.author", "CLM_CATALOG_AUTHOR"),),
        )
        with self.assertRaises(PlatformAuthorizationError):
            r.resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_candidate_unapproved_permission_is_inert(self):
        self.assertIsNone(resolver([assignment()], approved=()).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW))
    def test_admin_is_distinct_from_catalog_author(self):
        r = resolver([assignment("CLM_CATALOG_AUTHOR")])
        self.assertIsNone(r.resolve(user_id=USER, permission_code="matching.catalog.publish", now=NOW))
        self.assertEqual(resolver([assignment("CLM_ADMIN")]).resolve(user_id=USER, permission_code="matching.catalog.publish", now=NOW).principal_code, "CLM_ADMIN")
    def test_inactive_user_denies(self):
        self.assertIsNone(resolver([assignment()], user_active=False).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW))
    def test_expired_or_future_assignment_denies(self):
        for row in (assignment(valid_to=NOW), assignment(valid_from="2026-12-29T00:00:00.000000Z")):
            self.assertIsNone(resolver([row]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW))
    def test_revoked_or_inactive_assignment_denies(self):
        for row in (assignment(revoked_at="2026-12-27T00:00:00.000000Z"), assignment(status="REVOKED")):
            self.assertIsNone(resolver([row]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW))
    def test_untrusted_source_fails_closed(self):
        with self.assertRaises(PlatformAuthorizationError): resolver([assignment(source="LOCAL_SQLITE")]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_wrong_scope_or_technical_principal_fails_closed(self):
        for row in (assignment(scope="PROJECT"), assignment("PLATFORM_OPERATOR")):
            with self.assertRaises(PlatformAuthorizationError): resolver([row]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_duplicate_principal_fails_closed(self):
        with self.assertRaises(PlatformAuthorizationError): resolver([assignment(), assignment()]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_self_assignment_fails_closed(self):
        with self.assertRaises(PlatformAuthorizationError): resolver([assignment(assigned_by_user_id=USER)]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_revoked_self_issued_assignment_still_fails_closed(self):
        row = assignment(status="REVOKED", revoked_at="2026-12-27T00:00:00.000000Z", assigned_by_user_id=USER)
        with self.assertRaises(PlatformAuthorizationError):
            resolver([row]).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_snapshot_subject_mismatch_fails_closed(self):
        with self.assertRaises(PlatformAuthorizationError): resolver([assignment()], user_id=OTHER).resolve(user_id=USER, permission_code="matching.catalog.author", now=NOW)
    def test_author_cannot_publish_own_version(self):
        with self.assertRaises(PlatformAuthorizationError): require_separation_of_duties(prepared_by_user_id=USER, published_by_user_id=USER)
        require_separation_of_duties(prepared_by_user_id=USER, published_by_user_id=OTHER)
if __name__ == "__main__": unittest.main()