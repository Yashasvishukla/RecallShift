import http.client
import ipaddress
import json
import re
import socket
import subprocess
import sys
from bisect import bisect_right
from time import monotonic
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from .design_comparisons import index_design_facts
from .evidence import LIST_MARKER

MAX_TEXT = 120_000
MAX_PAGES = 60
WEB_BYTES = 2 * 1024 * 1024
CHUNK_SIZE = 1800
CHUNK_BOUNDARIES = (
    re.compile(r"\r?\n(?:[ \t]*\r?\n)+"),
    # Keep the list marker and its text together. The period in "141. "
    # would otherwise look like a valid end of sentence to the next rule.
    re.compile(r"\n(?=[ \t]*" + LIST_MARKER.pattern + ")"),
    re.compile(r"[.!?](?=\s)"),
    re.compile(r"\n"),
    re.compile(r"[ \t]+"),
)


class ImportFailure(Exception):
    def __init__(self, message, *, retry=False):
        super().__init__(message)
        self.retry = retry


def web_address(value):
    try:
        if any(ord(c) <= 32 or ord(c) == 127 for c in value) or "\\" in value:
            raise ValueError
        parts = urlsplit(value)
        if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
                or parts.port not in {None, 443 if parts.scheme == "https" else 80}):
            raise ValueError
        host = parts.hostname.encode("idna").decode()
        if ":" in host:
            host = f"[{host}]"
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        query = quote(parts.query, safe="/?%:@!$&'()*+,;=-._~")
        return urlunsplit((parts.scheme, host, path, query, ""))
    except (ValueError, UnicodeError):
        raise ImportFailure("Enter a public HTTP or HTTPS URL.") from None


def public_socket(host, port, timeout):
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        # Reject non-public, multicast and transition ranges before dialing any address.
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ImportFailure("Enter a public HTTP or HTTPS URL.")
        if isinstance(ip, ipaddress.IPv6Address) and (
            ip.is_site_local or ip.ipv4_mapped or ip.sixtofour or ip.teredo
            or ip in ipaddress.ip_network("64:ff9b::/96")
            or ip in ipaddress.ip_network("64:ff9b:1::/48")
        ):
            raise ImportFailure("Enter a public HTTP or HTTPS URL.")
    last_error = None
    deadline = monotonic() + timeout
    for family, socktype, proto, _, address in addresses:
        sock = socket.socket(family, socktype, proto)
        try:
            sock.settimeout(max(0.1, deadline - monotonic()))
            sock.connect(address)
            return sock
        except OSError as error:
            sock.close()
            last_error = error
        if monotonic() >= deadline:
            break
    raise OSError("Public site connection failed") from last_error


def page_title(raw):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(raw, "html.parser")
    metadata = soup.find("meta", property="og:title")
    heading = (soup.find("article") or soup.find("main") or soup).find("h1")
    choices = (metadata.get("content") if metadata else None,
               heading.get_text(" ", strip=True) if heading else None,
               soup.title.get_text(" ", strip=True) if soup.title else None)
    for choice in choices:
        if choice:
            title = " ".join(choice.replace("\x00", "").split())[:180]
            if title:
                return title
    return None


def web_block(tag):
    if tag.name == "pre":
        return tag.get_text()
    body = " ".join(tag.get_text().split())
    if tag.name == "dd":
        term = tag.find_previous_sibling("dt")
        if term:
            return " ".join(term.get_text().split()) + " — " + body
    return body


def fetch_page(url):
    from bs4 import BeautifulSoup

    deadline = monotonic() + 25
    for _ in range(5):
        url = web_address(url)
        parts = urlsplit(url)
        connection_type = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        connection = connection_type(parts.hostname, timeout=min(6, max(0.1, deadline - monotonic())))
        connection._create_connection = lambda destination, timeout, _: public_socket(*destination, timeout)
        try:
            target = urlunsplit(("", "", parts.path, parts.query, ""))
            connection.request("GET", target, headers={"User-Agent": "RecallShift/2", "Accept": "text/html,text/plain"})
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308} and response.headers.get("Location"):
                url = urljoin(url, response.headers["Location"])
                continue
            if response.status != 200:
                raise ImportFailure("The site could not be read. Try again or paste the text.",
                                    retry=response.status == 429 or response.status >= 500)
            media = response.headers.get_content_type()
            if media not in {"text/html", "text/plain", "application/xhtml+xml"}:
                raise ImportFailure("The link does not contain a readable web page. Upload a PDF or paste the text.")
            data = bytearray()
            while True:
                if monotonic() >= deadline:
                    raise TimeoutError
                block = response.read1(65536)
                if not block:
                    break
                data.extend(block)
                if len(data) > WEB_BYTES:
                    raise ImportFailure("This web page is too large. Paste the relevant section.")
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                text = data.decode(charset, errors="replace")
            except (LookupError, ValueError):
                text = data.decode("utf-8", errors="replace")
            if media != "text/plain":
                soup = BeautifulSoup(text, "html.parser")
                for tag in soup.find_all(["script", "style", "noscript", "nav", "footer", "aside", "form", "template"]):
                    tag.decompose()
                root = (soup.find(attrs={"itemprop": "articleBody"}) or soup.find("article") or soup.find("main")
                        or soup.find(attrs={"role": "main"}) or soup.body or soup)
                for tag in reversed(root.select("[hidden], [role=navigation], .breadcrumbs, .baseline-indicator")):
                    tag.decompose()
                if root is soup.body or root is soup:
                    for tag in root.find_all("header", recursive=False):
                        tag.decompose()
                blocks = root.find_all(["p", "h2", "h3", "h4", "li", "blockquote", "pre", "dd", "tr"])
                block_names = {tag.name for tag in blocks}
                text = "\n\n".join(web_block(tag) for tag in blocks if not tag.find_parent(list(block_names))).strip()
                text = text or root.get_text("\n", strip=True)
            return text, url, bytes(data)
        except (OSError, http.client.HTTPException, UnicodeError):
            raise ImportFailure("The site could not be reached. Try again or paste the text.", retry=True) from None
        finally:
            connection.close()
    raise ImportFailure("The page redirected too many times. Paste the original text.")


def pdf_pages(blob):
    try:
        result = subprocess.run([sys.executable, "-m", "backend.parsing"], input=blob,
                                capture_output=True, timeout=25, check=True)
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise ImportFailure("This PDF has no readable text or exceeds 60 pages. Paste the relevant text.") from None


def chunks(pages):
    pages = [page.replace("\x00", "") for page in pages]
    if not any(page.strip() for page in pages):
        raise ImportFailure("No readable text was found. Paste the original text.")
    if sum(map(len, pages)) > MAX_TEXT:
        raise ImportFailure("This source contains too much text. Import a smaller section.")
    for page_number, page in enumerate(pages, 1):
        boundaries = [[match.end() for match in pattern.finditer(page)] for pattern in CHUNK_BOUNDARIES]
        start = 0
        while start < len(page):
            end = min(start + CHUNK_SIZE, len(page))
            if end < len(page):
                lower = start + CHUNK_SIZE // 2
                for locations in boundaries:
                    index = bisect_right(locations, end) - 1
                    if index >= 0 and locations[index] >= lower:
                        end = locations[index]
                        break
            section = page[start:end]
            if section.strip():
                yield (page_number, start, end, section)
            start = end


def store_chunks(db, key, passages):
    with db.cursor() as cursor:
        cursor.executemany("""INSERT INTO source_chunks(owner,source_id,ordinal,page,start_offset,end_offset,passage)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            [(*key, index, *row) for index, row in enumerate(passages)])
    index_design_facts(db, key)


if __name__ == "__main__":
    import pymupdf

    with pymupdf.open(stream=sys.stdin.buffer.read(), filetype="pdf") as document:
        if document.needs_pass or document.page_count > MAX_PAGES:
            sys.exit(1)
        pages = []
        size = 0
        for page in document:
            content = page.get_text()
            size += len(content)
            if size > MAX_TEXT:
                sys.exit(1)
            pages.append(content)
        print(json.dumps(pages))
