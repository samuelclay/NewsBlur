import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import requests

from utils.url_safety import (
    UnsafeUrlError,
    public_session,
    safe_http2_get,
    safe_requests_get,
    validate_public_url,
)


class Test_BackslashUrlSafety(TestCase):
    PUBLIC_DNS = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_rejects_backslashes_before_dns(self, mock_dns):
        for url in (
            r"http://127.0.0.1:8761\@example.com/feed.xml",
            r"https://127.0.0.1:8761\@example.com/feed.xml",
            r"feed://127.0.0.1:8761\@example.com/feed.xml",
            r"//127.0.0.1:8761\@example.com/feed.xml",
            r"127.0.0.1:8761\@example.com/feed.xml",
            r"http://example.com/feed\name.xml",
        ):
            with self.subTest(url=url):
                with self.assertRaises(UnsafeUrlError):
                    validate_public_url(url)
        mock_dns.assert_not_called()

    def test_backslash_payload_never_reaches_loopback(self):
        received_paths = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received_paths.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"<rss><channel><title>Internal feed</title></channel></rss>")

            def log_message(self, *args):
                pass

        original_getaddrinfo = socket.getaddrinfo

        def resolve(host, *args, **kwargs):
            if host == "example.com":
                return self.PUBLIC_DNS
            return original_getaddrinfo(host, *args, **kwargs)

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_port
                with requests.Session() as session:
                    session.trust_env = False
                    with patch("utils.url_safety.socket.getaddrinfo", side_effect=resolve), patch(
                        "requests.sessions.Session", return_value=session
                    ):
                        with self.assertRaises(UnsafeUrlError):
                            safe_requests_get("http://127.0.0.1:%s/feed.xml" % port, timeout=2)
                        for allow_redirects in (True, False):
                            with self.subTest(allow_redirects=allow_redirects):
                                with self.assertRaises(UnsafeUrlError):
                                    safe_requests_get(
                                        r"http://127.0.0.1:%s\@example.com/feed.xml" % port,
                                        timeout=2,
                                        allow_redirects=allow_redirects,
                                    )
                self.assertEqual(received_paths, [])
            finally:
                server.shutdown()
                thread.join(timeout=2)

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    @patch("utils.url_safety.requests.request")
    def test_rejects_backslash_redirect_before_second_request(self, mock_request, mock_dns):
        for location in (
            r"http://127.0.0.1:8761\@example.com/feed.xml",
            r"//127.0.0.1:8761\@example.com/feed.xml",
        ):
            with self.subTest(location=location):
                redirect = requests.Response()
                redirect.status_code = 302
                redirect.url = "http://example.com/start"
                redirect.headers["Location"] = location
                success = requests.Response()
                success.status_code = 200
                mock_request.reset_mock()
                mock_request.side_effect = [redirect, success]
                with self.assertRaises(UnsafeUrlError):
                    safe_requests_get(redirect.url)
                mock_request.assert_called_once()

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    @patch("utils.url_safety.httpx.Client")
    def test_http2_rejects_backslash_before_connecting(self, mock_client, mock_dns):
        with self.assertRaises(UnsafeUrlError):
            safe_http2_get(r"https://127.0.0.1:8761\@example.com/feed.xml")
        mock_client.assert_not_called()

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_preserves_valid_urls_and_encoded_path_backslashes(self, mock_dns):
        for url in (
            "http://example.com/feed.xml",
            "https://user:password@example.com/feed.xml?limit=10#latest",
            "https://example.com/feed%5Cname.xml",
        ):
            with self.subTest(url=url):
                self.assertEqual(validate_public_url(url), url)
        self.assertEqual(validate_public_url("feed://example.com/feed.xml"), "http://example.com/feed.xml")


class FakeService(requests.adapters.BaseAdapter):
    """test_url_safety.py: a service that keeps each request it is sent, with what requests handed the transport, and
    answers a redirect to another host."""

    def __init__(self):
        super().__init__()
        self.sent = []

    def send(self, request, **kwargs):
        self.sent.append((request, kwargs))
        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = "https://elsewhere.example/landing"
        response.request = request
        response.url = request.url
        response._content = b""
        response._content_consumed = True
        return response

    def close(self):
        pass


class Test_PublicSession(TestCase):
    """utils/url_safety.py public_session, the one session for posting to an address someone supplied (Web Push in
    apps/notifications/web_push.py). Ways it can fail, listed before the code:
    - a redirect is followed to another address;
    - the environment's proxies carry the request, so the address checked would be the proxy's;
    - something is sent to an address that is private when the connection is made, on https;
    - the plain http scheme is left without the public address check."""

    def private_connection(self):
        """A connection whose far end is a private address, recording what is sent on it, in place of the one urllib3
        would make (urllib3/util/connection.py create_connection), so no name is resolved and nothing leaves.
        """
        connection = SimpleNamespace(sent=[], closed=[])
        connection.getpeername = lambda: ("10.0.0.5", 443)
        connection.sendall = connection.sent.append
        connection.send = connection.sent.append
        connection.close = lambda: connection.closed.append(True)
        connection.settimeout = lambda timeout: None
        connection.setsockopt = lambda *args: None
        patcher = patch("urllib3.util.connection.create_connection", return_value=connection)
        patcher.start()
        self.addCleanup(patcher.stop)
        return connection

    def test_a_redirect_is_answered_as_it_came_and_never_followed(self):
        service = FakeService()
        session = public_session(service)

        answers = [
            session.post("https://hooks.example/services/a", data=b"{}"),
            session.get("https://hooks.example/services/a", allow_redirects=True),
        ]

        self.assertEqual([answer.status_code for answer in answers], [302, 302])
        self.assertEqual(
            [request.url for request, _ in service.sent], ["https://hooks.example/services/a"] * 2
        )

    def test_the_environments_proxies_never_carry_a_request(self):
        service = FakeService()
        proxies = {"HTTPS_PROXY": "http://proxy.internal:3128", "HTTP_PROXY": "http://proxy.internal:3128"}

        with patch.dict(os.environ, dict(proxies, NO_PROXY="", no_proxy="")):
            public_session(service).post("https://hooks.example/services/a", data=b"{}")

        self.assertEqual([kwargs.get("proxies") or {} for _, kwargs in service.sent], [{}])

    def test_nothing_is_sent_over_https_to_an_address_private_when_connected(self):
        connection = self.private_connection()

        with self.assertRaises(requests.RequestException):
            public_session().post("https://hooks.example/services/a", data=b"secret")

        self.assertEqual((connection.sent, connection.closed[:1]), ([], [True]))

    def test_nothing_is_sent_over_plain_http_to_an_address_private_when_connected(self):
        connection = self.private_connection()

        with self.assertRaises(requests.RequestException):
            public_session().post("http://hooks.example/services/a", data=b"secret")

        self.assertEqual((connection.sent, connection.closed[:1]), ([], [True]))
