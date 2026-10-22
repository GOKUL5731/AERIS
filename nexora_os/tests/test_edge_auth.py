import os
import unittest
from unittest.mock import MagicMock, patch
import urllib.request
import urllib.error
import io
import json

from nexora_os.edge_agent import edge_auth_headers, open_json_request, CloudRequestError
from nexora_os.backend.providers.credential_vault import CredentialVault


class EdgeAuthTests(unittest.TestCase):
    def test_known_rejection_layer_and_request_id_without_body_disclosure(self):
        for body, layer in [(b"Device not authorized", "WORKER_DEVICE"),
                            (b"Invalid access token", "WORKER_JWT"),
                            (b"<html>private-token-fixture</html>", "UNKNOWN")]:
            error = urllib.error.HTTPError("https://example.test/api/edge/register", 403, "Forbidden",
                                          {"CF-Ray": "a4b889c39fc1fdce"}, io.BytesIO(body))
            with patch("urllib.request.OpenerDirector.open", side_effect=error):
                with self.assertRaises(CloudRequestError) as raised:
                    open_json_request(urllib.request.Request(error.url))
            self.assertEqual(raised.exception.rejection_layer, layer)
            self.assertEqual(raised.exception.ray_id, "a4b889c39fc1fdce")
            self.assertNotIn("private-token-fixture", str(raised.exception))
            self.assertFalse(raised.exception.retryable)

    def test_untrusted_request_id_is_not_echoed(self):
        error = CloudRequestError(403, ray_id="private-token-fixture")
        self.assertIsNone(error.ray_id)
        self.assertNotIn("private-token-fixture", str(error))

    def test_rejects_html_success_response_before_action(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Content-Type": "text/html"}
        response.read.return_value = b"<!doctype html><html></html>"
        request = urllib.request.Request("https://example.test/api/edge/emergency-status")
        with patch("urllib.request.OpenerDirector.open", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "cloud API route may be missing"):
                open_json_request(request)

    def test_rejects_empty_json_response_before_action(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Content-Type": "application/json"}
        response.read.return_value = b""
        request = urllib.request.Request("https://example.test/api/edge/emergency-status")
        with patch("urllib.request.OpenerDirector.open", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "Invalid JSON"):
                open_json_request(request)

    def test_refuses_missing_credentials(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(CredentialVault, "_win_read", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                edge_auth_headers()

    def test_sends_device_scoped_headers(self):
        values = {
            "CF_ACCESS_CLIENT_ID": "service-id",
            "CF_ACCESS_CLIENT_SECRET": "service-secret",
            "AERIS_EDGE_DEVICE_ID": "windows-test",
            "AERIS_EDGE_DEVICE_TOKEN": "device-secret",
        }
        with patch.dict(os.environ, values, clear=True), patch.object(CredentialVault, "_win_read", return_value=None):
            headers = edge_auth_headers()
        self.assertEqual(headers["X-AERIS-Device-ID"], "windows-test")
        self.assertEqual(headers["X-AERIS-Device-Token"], "device-secret")
        self.assertEqual(headers["CF-Access-Client-Id"], "service-id")

    def test_cloud_host_is_pinned_before_loading_credentials(self):
        from nexora_os.edge_agent import get_json
        with patch("nexora_os.edge_agent.edge_auth_headers") as credentials:
            with self.assertRaisesRegex(RuntimeError, "credentials were not sent"):
                get_json("https://elsewhere.example", "/api/edge/emergency-status")
        credentials.assert_not_called()

    def test_redirect_cannot_forward_device_credentials(self):
        from nexora_os.edge_agent import NoCloudRedirect
        stream = io.BytesIO(b"private-fixture")
        with self.assertRaisesRegex(CloudRequestError, "Service Auth") as raised:
            NoCloudRedirect().redirect_request(None, stream, 302, "", {}, "https://elsewhere.example?private-fixture")
        self.assertTrue(stream.closed)
        self.assertFalse(raised.exception.retryable)
        self.assertTrue(raised.exception.owner_action_required)
        self.assertNotIn("private-fixture", str(raised.exception))

    def test_registration_halts_instead_of_looping_after_login_redirect(self):
        from nexora_os import edge_agent
        with patch("sys.argv", ["edge_agent", "--cloud", "https://aeris-cloud.aeris-cloud.workers.dev"]), \
             patch.object(edge_agent, "edge_auth_headers", return_value={}), \
             patch.object(edge_agent, "connector_lease", return_value=MagicMock()), \
             patch.object(edge_agent.atexit, "register"), \
             patch.object(edge_agent, "post_json", side_effect=CloudRequestError(302)) as post, \
             patch.object(edge_agent.time, "sleep") as sleep:
            self.assertEqual(edge_agent.main(), 2)
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()

    def test_cloudflare_block_is_permanent_and_does_not_log_body(self):
        request = urllib.request.Request("https://example.test/api/edge/emergency-status")
        error = urllib.error.HTTPError(request.full_url, 403, "Forbidden", {},
            io.BytesIO(json.dumps({"error_code": 1010, "detail": "private-fixture"}).encode()))
        with patch("urllib.request.OpenerDirector.open", side_effect=error):
            with self.assertRaises(CloudRequestError) as raised:
                open_json_request(request)
        self.assertFalse(raised.exception.retryable)
        self.assertTrue(raised.exception.owner_action_required)
        self.assertEqual(raised.exception.cloudflare_code, 1010)
        self.assertNotIn("private-fixture", str(raised.exception))

    def test_transient_http_failure_stays_retryable_without_body_logging(self):
        request = urllib.request.Request("https://example.test/api/edge/tasks/next")
        for code in (429, 500, 503):
            error = urllib.error.HTTPError(request.full_url, code, "Failure", {}, io.BytesIO(b"private-fixture"))
            with patch("urllib.request.OpenerDirector.open", side_effect=error):
                with self.assertRaises(CloudRequestError) as raised:
                    open_json_request(request)
            self.assertTrue(raised.exception.retryable)
            self.assertNotIn("private-fixture", str(raised.exception))

    def test_polling_halts_on_permanent_security_rejection(self):
        from nexora_os import edge_agent
        lease = MagicMock()
        with patch("sys.argv", ["edge_agent", "--cloud", "https://aeris-cloud.aeris-cloud.workers.dev"]), \
             patch.object(edge_agent, "edge_auth_headers", return_value={}), \
             patch.object(edge_agent, "connector_lease", return_value=lease), \
             patch.object(edge_agent.atexit, "register"), \
             patch.object(edge_agent, "post_json", side_effect=CloudRequestError(403, cloudflare_code=1010)) as post, \
             patch.object(edge_agent.time, "sleep") as sleep, patch.dict(os.environ, {}, clear=False):
            self.assertEqual(edge_agent.main(), 2)
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()
