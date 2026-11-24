import importlib.util
import json
import shutil
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("connection_check", Path(__file__).resolve().parents[1] / "check-connection.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class ConnectionCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if self.path.startswith("/redirect"):
                    self.send_response(302)
                    self.send_header("Set-Cookie", "test_session=valid; Path=/; HttpOnly")
                    self.send_header("Location", "/cookie-login")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 885 if self.path.startswith("/error") else 200
                body = (b"<html>PRIVATE provider response</html>" if status == 885 else
                        b"#EXTM3U\n#EXTINF:-1,Demo\nhttp://example.com/live/PRIVATE/password/1.ts\n")
                if self.path.startswith("/large"):
                    body *= 3000
                if self.path.startswith("/player_api.php"):
                    body = b'{"user_info":{"auth":1,"username":"PRIVATE","password":"PRIVATE"},"server_info":{"url":"PRIVATE"}}'
                if self.path.startswith("/cookie-login"):
                    body = b'{"user_info":{"auth":1}}'
                    if self.headers.get("Cookie") != "test_session=valid":
                        status = 885
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}/{path}?password=PRIVATE"

    @unittest.skipUnless(shutil.which("curl"), "curl is optional")
    def test_both_clients_classify_playlist_without_printing_secrets(self):
        result = checker.diagnose(self.url("playlist"))
        for client in ("python", "curl"):
            self.assertEqual(result[client]["status"], 200)
            self.assertEqual(result[client]["body_type"], "M3U channel list")
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn("password=", json.dumps(result))

    @unittest.skipUnless(shutil.which("curl"), "curl is optional")
    def test_custom_885_status_is_recorded_without_body_disclosure(self):
        result = checker.diagnose(self.url("error"))
        self.assertEqual(result["python"]["status"], 885)
        self.assertEqual(result["curl"]["status"], 885)
        self.assertNotIn("PRIVATE", json.dumps(result))

    @unittest.skipUnless(shutil.which("curl"), "curl is optional")
    def test_large_playlist_keeps_success_status_with_diagnostic_limit(self):
        result = checker.diagnose(self.url("large"))
        self.assertEqual(result["python"]["status"], 200)
        self.assertEqual(result["curl"]["status"], 200)
        self.assertTrue(result["curl"]["diagnostic_size_limit_reached"])

    @unittest.skipUnless(shutil.which("curl"), "curl is optional")
    def test_xtream_login_reports_authentication_without_account_data(self):
        url = checker.xtream_url(f"http://127.0.0.1:{self.server.server_port}", "PRIVATE user", "PRIVATE+pass")
        result = checker.diagnose(url)
        self.assertTrue(result["python"]["account_authenticated"])
        self.assertTrue(result["curl"]["account_authenticated"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn("password=", json.dumps(result))

    def test_xtream_url_matches_lume_encoding_and_preserves_provider_parameters(self):
        url = checker.xtream_url("https://example.com/tv/player_api.php?token=value&username=old", "a b", "c+d")
        self.assertEqual(url, "https://example.com/tv/player_api.php?token=value&username=a%20b&password=c%2Bd")

    @unittest.skipUnless(shutil.which("curl"), "curl is optional")
    def test_login_redirect_cookies_are_preserved_by_both_clients(self):
        result = checker.diagnose(self.url("redirect"))
        for client in ("python", "curl"):
            self.assertEqual(result[client]["status"], 200)
            self.assertTrue(result[client]["account_authenticated"])
            self.assertFalse(result[client]["redirect_targets"][0]["target"]["login_parameters_unchanged"]["password"])

    def test_redirect_target_reports_missing_credentials_without_exposing_values(self):
        original = "http://example.com/player_api.php?username=PRIVATEuser&password=PRIVATEpass"
        target = checker.target_summary("https://new.example.com:8443/player_api.php?username=PRIVATEuser", original)
        self.assertEqual(target["host"], "new.example.com")
        self.assertEqual(target["port"], 8443)
        self.assertEqual(target["login_parameters_unchanged"], {"username": True, "password": False})
        self.assertNotIn("PRIVATE", json.dumps(target))

    def test_credentials_embedded_in_redirect_host_are_redacted(self):
        original = "http://example.com/player_api.php?username=PRIVATEuser&password=PRIVATEpass"
        target = checker.target_summary("http://PRIVATEuser.PRIVATEpass.example.net/PRIVATEpass?password=PRIVATEpass", original)
        self.assertNotIn("PRIVATE", json.dumps(target))
        self.assertEqual(target["endpoint"], "other")

    def test_curl_redirect_parser_omits_userinfo_path_and_query(self):
        original = "http://example.com/player_api.php?username=PRIVATEuser&password=PRIVATEpass"
        headers = "HTTP/1.1 302 Found\r\nLocation: http://PRIVATEuser:PRIVATEpass@new.example.com:8080/PRIVATEpass?password=PRIVATEpass\r\n\r\nHTTP/1.1 512 Error\r\n\r\n"
        result = checker.curl_redirects(headers, original)
        self.assertEqual(result[0]["target"]["host"], "new.example.com")
        self.assertEqual(result[0]["target"]["port"], 8080)
        self.assertNotIn("PRIVATE", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
