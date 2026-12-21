"""Deny-by-default publication tests for the SQLite economic application."""
import unittest

from tools.command_layer.core import ActorContext, CommandError, CommandRequest
from tools.command_layer.query import QueryRequest
from tools.command_layer.economic_application import (
    AllowlistedCommandEndpoint,
    AllowlistedQueryEndpoint,
    _closed_allowlist,
)


def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class RecordingEndpoint:
    def __init__(self):
        self.calls = []

    def handle(self, request, actor):
        self.calls.append((request, actor))
        return "accepted"


class EconomicApplicationPublicationTests(unittest.TestCase):
    def setUp(self):
        self.actor = ActorContext(uid(1))
        self.command = CommandRequest("agreement.create", uid(2), {})
        self.query = QueryRequest("contract.agreement.summary", uid(2), {
            "agreement_id": uid(3),
        })

    def test_empty_command_allowlist_denies_before_core(self):
        core = RecordingEndpoint()
        endpoint = AllowlistedCommandEndpoint(core, frozenset())
        with self.assertRaises(CommandError) as raised:
            endpoint.handle(self.command, self.actor)
        self.assertEqual(raised.exception.code, "FORBIDDEN")
        self.assertEqual(core.calls, [])

    def test_empty_query_allowlist_denies_before_read_model(self):
        core = RecordingEndpoint()
        endpoint = AllowlistedQueryEndpoint(core, frozenset())
        with self.assertRaises(CommandError) as raised:
            endpoint.handle(self.query, self.actor)
        self.assertEqual(raised.exception.code, "FORBIDDEN")
        self.assertEqual(core.calls, [])

    def test_exact_command_allowlist_delegates_only_named_command(self):
        core = RecordingEndpoint()
        endpoint = AllowlistedCommandEndpoint(core, frozenset({"agreement.create"}))
        self.assertEqual(endpoint.handle(self.command, self.actor), "accepted")
        self.assertEqual(core.calls, [(self.command, self.actor)])

    def test_exact_query_allowlist_delegates_only_named_query(self):
        core = RecordingEndpoint()
        endpoint = AllowlistedQueryEndpoint(core, frozenset({"contract.agreement.summary"}))
        self.assertEqual(endpoint.handle(self.query, self.actor), "accepted")
        self.assertEqual(core.calls, [(self.query, self.actor)])

    def test_allowlists_must_be_immutable(self):
        with self.assertRaises(CommandError):
            _closed_allowlist({"agreement.create"}, "commands")

    def test_allowlists_reject_blank_names(self):
        with self.assertRaises(CommandError):
            _closed_allowlist(frozenset({" "}), "commands")


if __name__ == "__main__":
    unittest.main()
