from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen
from unittest.mock import patch
import ssl
from urllib.error import URLError
from bcv_api.core import fetch_html
from bcv_api import BCVClient, BCVError, parse_html
from bcv_api.server import make_handler

HTML = (Path(__file__).parent / 'fixtures/bcv.html').read_text()


class Tests(unittest.TestCase):
    def test_tls_fallback_keeps_verification(self):
        with patch('bcv_api.core.urlopen', side_effect=URLError(ssl.SSLCertVerificationError())), patch('bcv_api.core.subprocess.run') as run:
            run.return_value.stdout = HTML.encode()
            self.assertEqual(fetch_html(15), HTML)
            args = run.call_args.args[0]
            self.assertNotIn('--insecure', args)
            self.assertIn('=https', args)

    def test_real_publication_fixture(self):
        rate = parse_html(HTML)
        self.assertEqual(rate['rate'], '937.35390000')
        self.assertEqual(rate['effective_date'], '2026-12-09')

    def test_number_with_thousands(self):
        self.assertEqual(parse_html(HTML.replace('937,35390000', '1.234,5678'))['rate'], '1234.5678')

    def test_invalid_publications(self):
        for html in ('', HTML.replace('937,35390000', '0,00'),
                     HTML.replace('937,35390000', 'NaN'),
                     HTML.replace('2026-12-09', '2026-13-45'),
                     HTML.replace('id="dolar"', 'id="euro"')):
            with self.subTest(html=html[:30]), self.assertRaises(BCVError):
                parse_html(html)

    def test_cache_expiry_and_concurrency(self):
        calls, now = [], [0]
        client = BCVClient(ttl=10, fetcher=lambda _: calls.append(1) or HTML,
                           clock=lambda: now[0])
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: client.get_rate(), range(20)))
        self.assertEqual(len(calls), 1)
        self.assertEqual(sum(not r['cached'] for r in results), 1)
        results[0]['rate'] = 'bad'
        self.assertEqual(client.get_rate()['rate'], '937.35390000')
        now[0] = 10
        self.assertFalse(client.get_rate()['cached'])
        self.assertEqual(len(calls), 2)

    def test_failed_refresh_does_not_serve_expired_data(self):
        now = [0]
        client = BCVClient(ttl=1, fetcher=lambda _: HTML, clock=lambda: now[0])
        client.get_rate()
        now[0] = 2
        def fail(_):
            raise TimeoutError()
        client._fetcher = fail
        with self.assertRaises(BCVError):
            client.get_rate()

    def test_http_endpoints_and_upstream_failure(self):
        client = BCVClient(fetcher=lambda _: HTML)
        server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(client))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            for path, field, expected in [('/health', 'status', 'ok'),
                                           ('/api/v1/rate', 'rate', '937.35390000')]:
                with urlopen(base + path) as response:
                    self.assertEqual(json.load(response)[field], expected)
            with self.assertRaises(HTTPError) as error:
                urlopen(base + '/missing')
            self.assertEqual(error.exception.code, 404)
            error.exception.close()
            client._expires = 0
            client._fetcher = lambda _: ''
            with self.assertRaises(HTTPError) as error:
                urlopen(base + '/api/v1/rate')
            self.assertEqual(error.exception.code, 502)
            self.assertEqual(json.load(error.exception)['error'], 'bcv_unavailable')
            error.exception.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
