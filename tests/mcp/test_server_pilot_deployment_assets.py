"""Static contracts for reproducible SQLite server-pilot deployment assets."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class DeploymentAssetTests(unittest.TestCase):
    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_image_builds_from_full_repository_and_uses_non_root_runtime(self):
        text = self.read("Dockerfile.server-pilot")
        self.assertIn("COPY requirements-server-pilot.txt", text)
        self.assertIn("COPY . /app", text)
        self.assertIn("USER clm", text)
        self.assertIn("tools.mcp_server.server_pilot", text)

    def test_app_port_is_internal_only_and_local_auth_is_disabled(self):
        text = self.read("docker-compose.server-pilot.yml")
        self.assertIn('expose: ["8765"]', text)
        self.assertNotIn('"8765:8765"', text)
        self.assertIn('CLM_PILOT_LOCAL_AUTH: "0"', text)
        self.assertIn("clm-data:/data", text)
        self.assertIn("clm-backups:/backups", text)

    def test_proxy_and_oidc_environment_are_present(self):
        self.assertIn("reverse_proxy clm:8765", self.read("Caddyfile.server-pilot"))
        env = self.read(".env.server-pilot.example")
        for key in ("CLM_OIDC_ISSUER", "CLM_OIDC_AUDIENCE", "CLM_OIDC_JWKS_URL", "CLM_OIDC_ALGORITHMS"):
            self.assertIn(key, env)

    def test_validation_script_runs_build_init_and_acceptance_unit_contracts(self):
        script = self.read("scripts/validate_server_pilot_deployment.sh")
        for fragment in ("docker compose", "docker build", "--init", "test_pilot_operations", "test_oidc_auth"):
            self.assertIn(fragment, script)


if __name__ == "__main__":
    unittest.main()
