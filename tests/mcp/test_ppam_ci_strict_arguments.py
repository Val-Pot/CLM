from __future__ import annotations

from types import SimpleNamespace
import unittest

from pydantic import ValidationError
from mcp.server.mcpserver.exceptions import ToolError

from tools.mcp_server.ppam_ci_server import _reject_unknown_arguments, create_ppam_ci_mcp_server


class FakeClient:
    async def call(self, path, payload, ctx, *, idempotency_key=None):
        return {"ok": True}


class PPAMStrictArgumentTests(unittest.TestCase):
    def test_unknown_argument_is_rejected_before_dispatch(self):
        ctx = SimpleNamespace(request_context=SimpleNamespace(
            params=SimpleNamespace(arguments={"unexpected": "typo"})
        ))
        with self.assertRaises(ToolError):
            _reject_unknown_arguments(ctx, {"known"})

    def test_each_ci_tool_publishes_closed_schema_and_forbids_extra_fields(self):
        server = create_ppam_ci_mcp_server(FakeClient())
        for name in (
            "ppam.ranking.get", "ppam.negotiation.start", "ppam.negotiation.propose",
            "ppam.negotiation.counterpropose", "ppam.negotiation.accept", "ppam.negotiation.complete",
            "ppam.negotiation.get", "ppam.draft.compose", "ppam.draft.get",
        ):
            with self.subTest(tool=name):
                tool = server._tool_manager.get_tool(name)
                self.assertIsNotNone(tool)
                self.assertIs(tool.parameters["additionalProperties"], False)
                with self.assertRaises(ValidationError):
                    tool.fn_metadata.arg_model.model_validate({"unexpected": "typo"})


if __name__ == "__main__":
    unittest.main()
