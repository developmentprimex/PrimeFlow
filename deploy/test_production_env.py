import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("production_env", Path(__file__).with_name("write-production-env.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ProductionEnvironmentTest(unittest.TestCase):
    def test_missing_actions_secrets_preserve_working_database_and_integrations(self):
        existing = {"DATABASE_URL": "postgresql://existing/database", "JWT_SECRET": "working-key",
                    "OPENAI_API_KEY": "installed-key", "CUSTOM_FEATURE": "true"}
        result = module.production_values(existing, {"GITHUB_SHA": "a" * 40, "OPENAI_API_KEY": ""}, Path("production"))
        for key, value in existing.items():
            self.assertEqual(result[key], value)

    def test_new_action_secret_and_runtime_paths_are_applied_together(self):
        result = module.production_values(
            {"DATABASE_URL": "existing", "JWT_SECRET": "existing", "KNOWLEDGE_STRUCTURE_ROOT": "F:/FILES/80_PX AI KNOWLEDGE"},
            {"GITHUB_SHA": "b" * 40, "PRIMEFLOW_MCP_PASSWORD": "literal$secret", "PRIMEFLOW_API_GATEWAY_PORT": "18081",
             "FRAGMENTO_PRIMEFLOW_M1_API_KEY": "test-m1-key"},
            Path("production"))
        self.assertEqual(result["PRIMEFLOW_PASSWORD"], "literal$secret")
        self.assertEqual(result["FRAGMENTO_PRIMEFLOW_M1_API_KEY"], "test-m1-key")
        self.assertEqual(result["APP_BUILD_SHA"], "b" * 40)
        self.assertEqual(result["PRIMEFLOW_API_BASE_URL"], "http://127.0.0.1:18081")
        self.assertEqual(result["KNOWLEDGE_STRUCTURE_ROOT"], r"\\192.168.10.8\FILES\80_PX AI KNOWLEDGE")
        self.assertEqual(result["MEETING_RECORDINGS_ROOT"], str(Path("production/data/MeetingRecordings")))

    def test_missing_installed_database_fails_before_writing(self):
        with self.assertRaisesRegex(ValueError, "DATABASE_URL"):
            module.production_values({}, {"GITHUB_SHA": "a" * 40}, Path("production"))

    def test_chatgpt_callback_is_added_to_the_assistant_without_replacing_existing_callbacks(self):
        existing = {
            "DATABASE_URL": "existing",
            "JWT_SECRET": "existing",
            "OAUTH_ALLOWED_REDIRECT_URIS": "https://claude.com/api/mcp/auth_callback",
            "MCP_KNOWLEDGE_ALLOWED_REDIRECT_URIS": "https://example.test/knowledge-callback",
        }
        actions = {"GITHUB_SHA": "a" * 40}
        result = module.production_values(existing, actions, Path("production"))
        self.assertEqual(result["OAUTH_ALLOWED_REDIRECT_URIS"].split(","), [
            "https://claude.com/api/mcp/auth_callback",
            "https://chatgpt.com/connector_platform_oauth_redirect",
        ])
        self.assertEqual(result["MCP_KNOWLEDGE_ALLOWED_REDIRECT_URIS"], existing["MCP_KNOWLEDGE_ALLOWED_REDIRECT_URIS"])
        self.assertEqual(module.production_values(result, actions, Path("production")), result)


if __name__ == "__main__":
    unittest.main()
