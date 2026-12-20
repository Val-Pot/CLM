import unittest
from unittest.mock import patch

from tools.mcp_server.runtime import (
    MCPRuntimeConfig,
    create_local_mcp_server,
    create_local_streamable_http_app,
    run_local_server,
)


class MCPRuntimeConfigTests(unittest.TestCase):
    def test_defaults_are_local_runtime_defaults(self):
        config = MCPRuntimeConfig.from_env({})
        self.assertEqual(config.port, 8765)
        self.assertEqual(config.log_level, "info")

    def test_environment_configuration_is_parsed(self):
        config = MCPRuntimeConfig.from_env({
            "CLM_MCP_PORT": "9123",
            "CLM_MCP_LOG_LEVEL": "debug",
        })
        self.assertEqual(config.port, 9123)
        self.assertEqual(config.log_level, "debug")

    def test_invalid_port_is_rejected(self):
        for value in ("0", "65536", "-1", "abc", " 8000"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    MCPRuntimeConfig.from_env({"CLM_MCP_PORT": value})

    def test_invalid_log_level_is_rejected(self):
        with self.assertRaises(ValueError):
            MCPRuntimeConfig.from_env({"CLM_MCP_LOG_LEVEL": "trace"})

    def test_port_range_and_boolean_are_rejected(self):
        for value in (0, 65536, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    MCPRuntimeConfig(port=value)

    def test_default_server_has_no_business_tools_registered(self):
        server = create_local_mcp_server()
        self.assertEqual(server.name, "CLM MCP Server (local; no business tools)")

    def test_asgi_app_has_sdk_mcp_route_and_lifespan(self):
        app = create_local_streamable_http_app()
        self.assertTrue(callable(app))
        self.assertIn("/mcp", {getattr(route, "path", None) for route in app.routes})
        self.assertTrue(callable(app.router.lifespan_context))

    @patch("uvicorn.run")
    def test_runtime_binds_only_loopback_and_disables_access_log(self, uvicorn_run):
        run_local_server(MCPRuntimeConfig(port=8765, log_level="warning"))
        _, kwargs = uvicorn_run.call_args
        self.assertEqual(kwargs["host"], "127.0.0.1")
        self.assertEqual(kwargs["port"], 8765)
        self.assertEqual(kwargs["log_level"], "warning")
        self.assertFalse(kwargs["access_log"])


if __name__ == "__main__":
    unittest.main()
