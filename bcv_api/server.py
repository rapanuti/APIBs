import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit
from .core import BCVClient, BCVError


def make_handler(client):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/health':
                self.reply(200, {'status': 'ok'})
            elif path == '/api/v1/rate':
                try:
                    self.reply(200, client.get_rate())
                except BCVError as exc:
                    self.reply(502, {'error': 'bcv_unavailable', 'message': str(exc)})
            else:
                self.reply(404, {'error': 'not_found'})

        def reply(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)
    return Handler


def main():
    parser = argparse.ArgumentParser(description='API de referencia USD/VES del BCV')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--ttl', type=float, default=300)
    parser.add_argument('--timeout', type=float, default=15)
    args = parser.parse_args()
    client = BCVClient(ttl=args.ttl, timeout=args.timeout)
    with ThreadingHTTPServer((args.host, args.port), make_handler(client)) as server:
        print(f'APIBs: http://{args.host}:{args.port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
