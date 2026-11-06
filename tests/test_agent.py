from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from core.agent import plan_team


class AgentPlannerTest(unittest.TestCase):
    @patch("core.agent.urlopen")
    def test_openai_compatible_chat_call_parses_validated_team_plan(self, urlopen):
        team_plan = {"type": "team_plan", "task": "brand_scan:example",
                     "members": ["retriever", "judge"], "rationale": "compare domains"}
        body = {"choices": [{"message": {"content": json.dumps(team_plan)}}]}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return json.dumps(body).encode()

        urlopen.return_value = Response()
        result = plan_team("test-key", "https://api.example.test/v1", "test-model",
                           "example.com", "example", ["examp1e.com"])
        request = urlopen.call_args.args[0]
        self.assertEqual(result, team_plan)
        self.assertEqual(request.full_url, "https://api.example.test/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        sent = json.loads(request.data)
        self.assertEqual(sent["model"], "test-model")

    def test_rejects_non_https_remote_provider_url(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            plan_team("test-key", "http://provider.example/v1", "test-model",
                      "example.com", "example", ["examp1e.com"])

    def test_rejects_invalid_team_plan(self):
        invalid = {"type": "team_plan", "task": "brand_scan:example",
                   "members": ["unknown"], "rationale": "bad role"}

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return json.dumps({"choices": [{"message": {"content": json.dumps(invalid)}}]}).encode()

        with patch("core.agent.urlopen", return_value=Response()):
            with self.assertRaisesRegex(ValueError, "schema"):
                plan_team("test-key", "https://api.example.test/v1", "test-model",
                          "example.com", "example", ["examp1e.com"])


if __name__ == "__main__":
    unittest.main()
