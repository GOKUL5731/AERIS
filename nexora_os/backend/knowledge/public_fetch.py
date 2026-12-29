"""Bounded public HTTPS text retrieval; fetched text is untrusted reference data."""
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts = []
        self.regions = {"article": [], "main": []}
        self.depth = dict.fromkeys(self.regions, 0)

    def handle_starttag(self, tag, attrs):
        if tag in self.depth:
            self.depth[tag] += 1
        if tag in {'script', 'style', 'noscript'}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in self.depth:
            self.depth[tag] = max(0, self.depth[tag] - 1)
        if tag in {'script', 'style', 'noscript'}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)
            for tag, depth in self.depth.items():
                if depth:
                    self.regions[tag].append(data)

    def readable(self):
        for region in (*self.regions.values(), self.parts):
            content = " ".join("".join(region).split())
            if len(content) >= 80:
                return content
        return ""


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, timeout=8, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def public_target(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in {None, 443}:
        raise ValueError('Use a public HTTPS URL without credentials or a custom port')
    if len(url) > 2000 or re.search(r'(token|secret|password|api[_-]?key)=', parsed.query, re.I):
        raise ValueError('Source URL is too long or contains credential parameters')
    addresses = {row[4][0] for row in socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError('Private, loopback and reserved network sources are not permitted')
    return parsed, sorted(addresses)[0]


def fetch_public_text(topic, url='', *, article=False):
    if not url:
        normalized = re.sub(r'^\s*(learn|study|research)\s+', '', topic, flags=re.I).strip()
        if not normalized:
            raise ValueError('Enter a topic or a public source URL')
        url = 'https://en.wikipedia.org/wiki/' + quote(normalized.replace(' ', '_'), safe='')
    url, kind, raw = _read_public(url, 262144)
    text = raw.decode('utf-8', errors='replace')
    if kind != 'text/plain':
        parser = TextParser()
        parser.feed(text)
        text = parser.readable() if article else ' '.join(parser.parts)
    text = ' '.join(text.split())
    if len(text) < 80:
        raise ValueError('Source did not contain enough readable text')
    return {'source': url, 'excerpt': text[:8000], 'content_hash': hashlib.sha256(raw).hexdigest()}


def product_page(url):
    final,kind,raw = _read_public(url, 2 * 1024 * 1024, direct=True)
    if kind == 'text/plain':
        raise ValueError('Expected a product page')
    return final, raw.decode('utf-8', errors='replace')


def linked_html(url):
    _,kind,raw = _read_public(url, 2 * 1024 * 1024, direct=True, redirects=False)
    if kind == 'text/plain':
        raise ValueError('Expected an HTML page')
    return raw.decode('utf-8', errors='replace')


def _read_public(url, limit, *, direct=False, redirects=True):
    for _ in range(4):
        if direct and (urlsplit(url).query or urlsplit(url).fragment or len(url)>500):
            raise ValueError('Expected a direct URL')
        parsed, address = public_target(url)
        connection = PinnedHTTPS(parsed.hostname, address)
        try:
            target = parsed.path or '/'
            if parsed.query:
                target += '?' + parsed.query
            connection.request('GET', target, headers={'User-Agent': 'AERIS-source-reader/1.0', 'Accept': 'text/html,text/plain', 'Accept-Encoding': 'identity'})
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                if not redirects:
                    raise ValueError('Linked page redirected')
                location = response.getheader('Location')
                if not location:
                    raise ValueError('Source redirect did not include a destination')
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f'Source returned HTTP {response.status}; provide a specific public source URL')
            kind = response.getheader('Content-Type', '').split(';')[0].strip().lower()
            if kind not in {'text/html', 'text/plain', 'application/xhtml+xml'}:
                raise ValueError('Source is not a supported text page')
            if response.getheader('Content-Encoding', 'identity').lower() not in {'identity', ''}:
                raise ValueError('Compressed source responses are not supported')
            raw = response.read(limit+1)
            if len(raw) > limit:
                raise ValueError(f'Source exceeds the {limit//1024} KiB retrieval limit')
            return url,kind,raw
        finally:
            connection.close()
    raise ValueError('Too many source redirects')
