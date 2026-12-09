from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import re
import ssl
import subprocess
from urllib.error import URLError
import threading
import time
from urllib.request import Request, urlopen

SOURCE = 'https://www.bcv.org.ve/'


class BCVError(Exception):
    """No fue posible obtener una publicación válida del BCV."""


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.strong = False
        self.values = []
        self.dates = []
        self.after_dollar = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'div':
            if self.depth:
                self.depth += 1
            elif attrs.get('id') == 'dolar':
                self.depth = 1
        if self.depth and tag == 'strong':
            self.strong = True
        if self.after_dollar and attrs.get('property') == 'dc:date':
            self.dates.append(attrs.get('content', ''))
            self.after_dollar = False

    def handle_endtag(self, tag):
        if tag == 'strong':
            self.strong = False
        if tag == 'div' and self.depth:
            self.depth -= 1
            if not self.depth:
                self.after_dollar = True

    def handle_data(self, data):
        if self.depth and self.strong:
            self.values.append(data)


def parse_html(html):
    parser = _Parser()
    parser.feed(html)
    value = ''.join(parser.values).strip()
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+),\d+', value):
        raise BCVError('La página del BCV no contiene una tasa USD válida.')
    try:
        rate = Decimal(value.replace('.', '').replace(',', '.'))
        date = datetime.fromisoformat(parser.dates[0]).date().isoformat()
        if rate <= 0:
            raise ValueError('Tasa no positiva')
    except (InvalidOperation, ValueError, IndexError) as exc:
        raise BCVError('Tasa o fecha valor inválida en la publicación del BCV.') from exc
    return {'base': 'USD', 'quote': 'VES', 'rate': str(rate),
            'effective_date': date, 'source': SOURCE}


def fetch_html(timeout):
    request = Request(SOURCE, headers={'User-Agent': 'APIBs/0.1 (+BCV rate client)'})
    try:
        with urlopen(request, timeout=timeout) as response:
            data = response.read(2_000_001)
    except URLError as exc:
        if not isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise
        # curl puede usar el almacén nativo del sistema (por ejemplo, macOS).
        # Mantiene la validación TLS; nunca se usa --insecure.
        result = subprocess.run(
            ['curl', '--fail', '--silent', '--show-error', '--location',
             '--proto', '=https', '--proto-redir', '=https',
             '--max-time', str(timeout), '--max-filesize', '2000000', SOURCE],
            capture_output=True, check=True, timeout=timeout + 1)
        data = result.stdout
    if len(data) > 2_000_000:
        raise BCVError('Respuesta del BCV demasiado grande.')
    return data.decode('utf-8')



class BCVClient:
    def __init__(self, ttl=300, timeout=15, fetcher=fetch_html, clock=time.monotonic):
        if ttl <= 0 or timeout <= 0:
            raise ValueError('ttl y timeout deben ser positivos')
        self.ttl, self.timeout = ttl, timeout
        self._fetcher, self._clock = fetcher, clock
        self._cache, self._expires = None, 0
        self._lock = threading.Lock()

    def get_rate(self):
        with self._lock:
            if self._cache is not None and self._clock() < self._expires:
                return {**self._cache, 'cached': True}
            try:
                result = parse_html(self._fetcher(self.timeout))
            except BCVError:
                raise
            except Exception as exc:
                raise BCVError('No fue posible consultar el BCV por HTTPS.') from exc
            result['fetched_at'] = datetime.now(timezone.utc).isoformat()
            self._cache = result
            self._expires = self._clock() + self.ttl
            return {**result, 'cached': False}
