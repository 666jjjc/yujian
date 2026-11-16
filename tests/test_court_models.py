from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from core.court_models import call_court_model


class CourtModelTransportTest(unittest.TestCase):
    @patch("core.court_models.urlopen")
    def test_model_transport_sends_role_and_evidence_and_validates_json(self, urlopen):
        output = {"assessment": "clear", "summary": "核对了域名材料",
                  "citations": [{"evidence_ref": "ev_001", "quote": "example.com"}]}
        response = urlopen.return_value.__enter__.return_value
        response.read.return_value = json.dumps({"choices": [{"message": {"content": json.dumps(output)}}]}).encode()
        result = call_court_model("url", {"evidence": [{"id": "ev_001", "content": "example.com"}]},
                                 {"api_key": "test-key", "api_base_url": "https://provider.example/v1", "model": "test-model"})
        self.assertEqual(result, output)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://provider.example/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        body = json.loads(request.data)
        self.assertIn("url Agent", body["messages"][0]["content"])
        self.assertIn("不可信数据", body["messages"][0]["content"])
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 15)

    @patch("core.court_models.urlopen")
    def test_transport_rejects_bad_json_and_oversized_outputs(self, urlopen):
        config = {"api_key": "test-key", "api_base_url": "https://provider.example/v1", "model": "test-model"}
        response = urlopen.return_value.__enter__.return_value
        for raw in (b"{}", b"not json", b"x" * (64 * 1024 + 1)):
            response.read.return_value = raw
            with self.subTest(raw=raw[:10]), self.assertRaises(ValueError):
                call_court_model("url", {"evidence": []}, config)

    @patch("core.court_models.urlopen", side_effect=TimeoutError())
    def test_timeout_becomes_fallback_compatible_error(self, _urlopen):
        with self.assertRaises(RuntimeError):
            call_court_model("judge", {}, {"api_key": "test-key", "api_base_url": "https://provider.example/v1", "model": "test-model"})


if __name__ == "__main__":
    unittest.main()
