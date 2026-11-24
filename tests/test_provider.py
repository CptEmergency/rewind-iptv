import gzip
import json
import socket
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from rewind.core import Source
from rewind.provider import ProviderError, api_url, load_channels, network_error, normalise_xtream_address, request


class Response:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def read(self, limit):
        return self.data[:limit]


class ProviderFailureTests(unittest.TestCase):
    def test_http_errors_hide_credentials_and_report_status(self):
        for status in (401, 403, 404, 429, 503, 512):
            error = HTTPError("https://example.com/get.php?password=PRIVATE", status, "PRIVATE body", {}, None)
            with self.subTest(status=status), patch("rewind.provider.urlopen", side_effect=error):
                with self.assertRaises(ProviderError) as caught:
                    request("https://example.com/get.php?password=PRIVATE")
                self.assertIn(str(status), str(caught.exception))
                self.assertNotIn("PRIVATE", str(caught.exception))

    def test_timeout_and_dns_have_actionable_messages(self):
        self.assertIn("30 seconds", str(network_error(URLError(TimeoutError()))))
        self.assertIn("server name", str(network_error(URLError(socket.gaierror()))))

    def test_provider_downloads_match_lume_catalog_header(self):
        with patch("rewind.provider.urlopen", return_value=Response(b"test")) as open_url:
            self.assertEqual(request("https://example.com/get.php"), b"test")
        headers = open_url.call_args.args[0]
        self.assertEqual(headers.get_header("User-agent"), "VLC/3.0.20 LibVLC/3.0.20")

    def test_gzipped_m3u_loads_channels(self):
        playlist = b'#EXTM3U\n#EXTINF:-1 tvg-id="news",News\nhttps://example.com/news.ts\n'
        with patch("rewind.provider.ProviderSession.open", return_value=Response(gzip.compress(playlist))):
            channels, _ = load_channels(Source("m3u", "https://example.com/get.php?password=PRIVATE"))
        self.assertEqual(channels[0].name, "News")

    def test_html_and_json_are_not_silently_treated_as_empty_playlists(self):
        for data in (b"<html>PRIVATE account page</html>", b'{"secret":"PRIVATE"}'):
            with self.subTest(data_type=data[:1]), patch("rewind.provider.request", return_value=data):
                with self.assertRaises(ProviderError) as caught:
                    load_channels(Source("m3u", "https://example.com/playlist"))
                self.assertNotIn("PRIVATE", str(caught.exception))
                self.assertIn("playlist", str(caught.exception).lower())

    def test_xtream_accepts_a_pasted_api_or_get_php_endpoint(self):
        self.assertEqual(normalise_xtream_address("https://example.com/prefix/player_api.php?username=PRIVATE"),
                         "https://example.com/prefix")
        self.assertEqual(normalise_xtream_address("https://example.com/get.php?username=PRIVATE"), "https://example.com")
        replies = [{"user_info": {"auth": 1}}, [], [{"stream_id": 1, "name": "News"}]]
        with patch("rewind.provider.request", side_effect=[json.dumps(item).encode() for item in replies]) as fetch:
            channels, source = load_channels(Source("xtream", "https://example.com/player_api.php", "demo", "pass"))
        self.assertEqual(channels[0].name, "News")
        self.assertEqual(source.address, "https://example.com")
        self.assertNotIn("player_api.php/player_api.php", fetch.call_args_list[0].args[0])

    def test_xtream_non_json_response_explains_wrong_endpoint(self):
        with patch("rewind.provider.request", return_value=b"<html>PRIVATE</html>"):
            with self.assertRaisesRegex(ProviderError, "Xtream API response"):
                load_channels(Source("xtream", "https://example.com", "demo", "pass"))

    def test_provider_query_parameters_and_space_encoding_are_preserved(self):
        address = normalise_xtream_address("https://example.com/tv/player_api.php?token=abc&username=stale")
        self.assertEqual(address, "https://example.com/tv?token=abc")
        url = api_url(Source("xtream", address, "user name", "a+b c"))
        self.assertIn("/tv/player_api.php?token=abc&username=user%20name&password=a%2Bb%20c", url)

    def test_xtream_keyed_channel_lists_are_supported(self):
        replies = [{"user_info": {"auth": "1"}}, {"1": {"category_id": "1", "category_name": "News"}},
                   {"42": {"stream_id": 42, "name": "Channel", "category_id": "1"}}]
        with patch("rewind.provider.request", side_effect=[json.dumps(item).encode() for item in replies]):
            channels, _ = load_channels(Source("xtream", "https://example.com", "demo", "pass"))
        self.assertEqual(channels[0].name, "Channel")
        self.assertEqual(channels[0].group, "News")

    def test_restored_username_is_trimmed_and_password_is_preserved(self):
        source = Source("xtream", "https://example.com", " \tuser name\u00a0 ", " pass + ")
        replies = [{"user_info": {"auth": 1}}, [], [{"stream_id": 1, "name": "News"}]]
        with patch("rewind.provider.request", side_effect=[json.dumps(item).encode() for item in replies]) as fetch:
            channels, source = load_channels(source)
        params = parse_qs(urlsplit(fetch.call_args_list[0].args[0]).query)
        self.assertEqual(params["username"], ["user name"])
        self.assertEqual(params["password"], [" pass + "])
        self.assertEqual(source.username, "user name")
        self.assertEqual(source.password, " pass + ")
        self.assertIn("/user%20name/%20pass%20%2B%20/", channels[0].url)

    def test_whitespace_only_username_is_rejected_before_requesting_provider(self):
        with patch("rewind.provider.request") as fetch:
            with self.assertRaisesRegex(ProviderError, "username"):
                load_channels(Source("xtream", "https://example.com", " \t\u00a0 ", "pass"))
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
