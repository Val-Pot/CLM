"""Runtime composition and managed lifecycle tests for durable Evidence uploads."""
from __future__ import annotations

import asyncio
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from starlette.applications import Starlette
from mcp.server import MCPServer

from tools.command_layer.core import ActorContext, CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.runtime import create_authenticated_streamable_http_app

from tools.command_layer.evidence_upload import EvidenceUploadCoordinator, FilesystemEvidenceStorage
from tools.mcp_server.durable_upload_store import EvidenceUploadCleanupWorker, SQLiteUploadCapabilityStore
from tools.mcp_server.upload_capability import EvidenceUploadCapabilityService
from tools.mcp_server.evidence_upload_runtime import (
    ManagedEvidenceUploadJanitor,
    SQLiteEvidenceReferenceLookup,
    create_durable_evidence_upload_runtime,
    mount_durable_evidence_upload_runtime,
)


class _Worker:
    def __init__(self):
        self.called = threading.Event()
        self.calls = 0

    def run_once(self):
        self.calls += 1
        self.called.set()
        return {"claimed": 0, "deleted": 0, "retained": 0, "retry": 0}


class EvidenceUploadRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.core_db = self.root / "core.sqlite"
        with sqlite3.connect(self.core_db) as db:
            db.execute("""CREATE TABLE evidence (
                evidence_id BLOB PRIMARY KEY,
                project_id BLOB NOT NULL,
                storage_provider TEXT NOT NULL,
                uri_or_storage_key TEXT NOT NULL
            )""")

    def tearDown(self):
        self.temp.cleanup()

    def test_reference_lookup_reads_authoritative_core_evidence_table(self):
        lookup = SQLiteEvidenceReferenceLookup(self.core_db)
        key = "evidence/" + "a" * 32
        self.assertFalse(lookup("LOCAL_FS", key))
        with sqlite3.connect(self.core_db) as db:
            db.execute(
                "INSERT INTO evidence VALUES(?,?,?,?)",
                (b"e" * 16, b"p" * 16, "LOCAL_FS", key),
            )
        self.assertTrue(lookup("LOCAL_FS", key))
        self.assertFalse(lookup("OTHER_PROVIDER", key))

    def test_lookup_fails_closed_when_core_database_is_missing_or_schema_is_unavailable(self):
        with self.assertRaises(FileNotFoundError):
            SQLiteEvidenceReferenceLookup(self.root / "missing.sqlite")
        empty = self.root / "empty.sqlite"
        sqlite3.connect(empty).close()
        lookup = SQLiteEvidenceReferenceLookup(empty)
        with self.assertRaises(sqlite3.OperationalError):
            lookup("LOCAL_FS", "evidence/" + "b" * 32)

    def test_janitor_starts_runs_and_stops_cleanly(self):
        worker = _Worker()
        janitor = ManagedEvidenceUploadJanitor(worker, interval_seconds=1)
        self.assertFalse(janitor.running)
        janitor.start()
        self.assertTrue(worker.called.wait(2))
        self.assertTrue(janitor.running)
        janitor.stop()
        self.assertFalse(janitor.running)
        calls = worker.calls
        janitor.stop()
        self.assertEqual(worker.calls, calls)

    def test_runtime_factory_uses_core_reference_lookup_and_mounts_only_when_requested(self):
        runtime = create_durable_evidence_upload_runtime(
            core_database_path=self.core_db,
            registry_database_path=self.root / "private" / "uploads.sqlite",
            storage_root=self.root / "objects",
            authorize=lambda actor, project: None,
            register=lambda actor, project, receipt: object(),
            janitor_interval_seconds=1,
        )
        self.assertIsInstance(runtime.reference_lookup, SQLiteEvidenceReferenceLookup)
        self.assertFalse(runtime.janitor.running)
        app = Starlette()
        mounted = mount_durable_evidence_upload_runtime(app, runtime)
        self.assertIs(mounted, app)
        self.assertEqual(
            {route.path for route in app.routes if hasattr(route, "path")},
            {"/evidence/uploads/{project_id}", "/evidence/uploads/{project_id}/register"},
        )
        self.assertFalse(runtime.janitor.running)

    def test_durable_upload_routes_can_mount_on_authenticated_app_with_onboarding_wrapper(self):
        class _Verifier:
            def verify(self, token):
                return VerifiedPrincipal(
                    VerifiedExternalIdentity("https://upload.example", "alice"),
                    frozenset({"clm:mcp", "clm:onboarding"}),
                ) if token == "valid" else None

        class _Resolver:
            def resolve(self, identity):
                if identity.subject != "alice":
                    raise CommandError("FORBIDDEN", "unknown identity")
                return ActorContext(b"a" * 16)

        class _Onboarding:
            def claim_invitation(self, **kwargs):
                return {}

        app = create_authenticated_streamable_http_app(
            token_verifier=_Verifier(), identity_resolver=_Resolver(),
            server=MCPServer("Authenticated onboarding/upload composition"),
            onboarding_service=_Onboarding(),
        )
        from tools.mcp_server.evidence_upload_runtime import EvidenceUploadRuntime
        from tools.mcp_server.evidence_upload_http import EvidenceUploadHTTPAdapter

        class _CapabilityService:
            def stage_and_issue(self, **kwargs): return "capability"
            def consume_and_register(self, **kwargs): return object()

        runtime = EvidenceUploadRuntime(
            coordinator=object(), capability_store=object(), capability_service=object(),
            cleanup_worker=_Worker(), janitor=ManagedEvidenceUploadJanitor(_Worker(), interval_seconds=1),
            http_adapter=EvidenceUploadHTTPAdapter(
                capability_service=_CapabilityService(),
                authorize=lambda actor, project: None,
                register=lambda actor, project, receipt: None,
            ),
            reference_lookup=object(),
        )
        mount_durable_evidence_upload_runtime(app, runtime)
        route_paths = {route.path for route in app.router.routes if hasattr(route, "path")}
        self.assertIn("/evidence/uploads/{project_id}", route_paths)
        self.assertIn("/evidence/uploads/{project_id}/register", route_paths)
        self.assertTrue(callable(app))

    def test_janitor_retains_core_committed_object_after_registry_crash_window(self):
        storage = FilesystemEvidenceStorage(self.root / "objects")
        coordinator = EvidenceUploadCoordinator(storage, key_factory=lambda: "b" * 32)
        now = [1000.0]
        store = SQLiteUploadCapabilityStore(
            database_path=self.root / "private" / "uploads.sqlite",
            coordinator=coordinator, ttl_seconds=60,
            registration_lease_seconds=30, clock=lambda: now[0],
        )
        service = EvidenceUploadCapabilityService(
            coordinator=coordinator, capability_store=store,
        )
        capability = service.stage_and_issue(
            actor=type("Actor", (), {"actor_user_id": b"a" * 16})(),
            project_id=b"p" * 16, filename="proof.pdf",
            content=b"%PDF-1.7\ncrash-window fixture",
            authorize=lambda actor, project: None,
        )
        self.assertTrue(capability)
        # Simulate Core's Evidence transaction committing before the upload
        # registry can persist REGISTERED (process crash window).
        key = "evidence/" + "b" * 32
        with sqlite3.connect(self.core_db) as db:
            db.execute(
                "INSERT INTO evidence VALUES(?,?,?,?)",
                (b"e" * 16, b"p" * 16, "LOCAL_FS", key),
            )
        now[0] += 61
        worker = EvidenceUploadCleanupWorker(
            store=store, coordinator=coordinator,
            is_referenced=SQLiteEvidenceReferenceLookup(self.core_db),
        )
        stats = worker.run_once()
        self.assertEqual(stats, {"claimed": 1, "deleted": 0, "retained": 1, "retry": 0})
        self.assertTrue((self.root / "objects" / "evidence" / ("b" * 32)).is_file())

    def test_registry_never_reuses_the_canonical_core_database_file(self):
        with self.assertRaisesRegex(ValueError, "must not share"):
            create_durable_evidence_upload_runtime(
                core_database_path=self.core_db,
                registry_database_path=self.core_db,
                storage_root=self.root / "objects",
                authorize=lambda actor, project: None,
                register=lambda actor, project, receipt: object(),
            )

    def test_asgi_lifespan_owns_janitor_startup_and_shutdown(self):
        worker = _Worker()
        janitor = ManagedEvidenceUploadJanitor(worker, interval_seconds=1)
        from tools.mcp_server.evidence_upload_runtime import EvidenceUploadRuntime
        app = Starlette()
        # Use the real mount function with a small route adapter contract.
        from tools.mcp_server.evidence_upload_http import EvidenceUploadHTTPAdapter
        class _CapabilityService:
            def stage_and_issue(self, **kwargs): pass
            def consume_and_register(self, **kwargs): pass
        runtime = EvidenceUploadRuntime(
            coordinator=object(), capability_store=object(), capability_service=object(),
            cleanup_worker=worker, janitor=janitor,
            http_adapter=EvidenceUploadHTTPAdapter(
                capability_service=_CapabilityService(),
                authorize=lambda actor, project: None,
                register=lambda actor, project, receipt: None,
            ),
            reference_lookup=object(),
        )
        mount_durable_evidence_upload_runtime(app, runtime)

        async def exercise():
            async with app.router.lifespan_context(app):
                self.assertTrue(worker.called.wait(2))
                self.assertTrue(janitor.running)
            self.assertFalse(janitor.running)

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
