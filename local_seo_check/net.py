"""Small HTTP helpers on top of urllib. Standard library only."""

import re
import socket
import ssl
import urllib.error
import urllib.request

from . import __version__

USER_AGENT = (
    "local-seo-check/%s (+https://github.com/digitalcaveuk/local-seo-check)" % __version__
)
MAX_BODY = 3 * 1024 * 1024  # never read more than 3 MB of one page


def _make_ssl_context():
    """Default verified context, with a fallback for Python builds that ship without CA certs.

    Certificate verification is never turned off: the fallback only looks for a CA bundle.
    """
    ctx = ssl.create_default_context()
    if ctx.cert_store_stats().get("x509_ca", 0) == 0:
        try:
            import certifi  # optional
            ctx.load_verify_locations(certifi.where())
        except Exception:
            for path in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
                try:
                    ctx.load_verify_locations(path)
                    break
                except Exception:
                    continue
    return ctx


_opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_make_ssl_context()))


class Response:
    def __init__(self, url, status=None, headers=None, body=b"", error=None, final_url=None):
        self.url = url
        self.status = status
        self.headers = headers or {}
        self.body = body
        self.error = error
        self.final_url = final_url or url

    @property
    def ok(self):
        return self.error is None and self.status is not None and 200 <= self.status < 300

    @property
    def is_html(self):
        ctype = self.headers.get("content-type", "").lower()
        return not ctype or "html" in ctype

    @property
    def text(self):
        charset = "utf-8"
        m = re.search(r"charset=([\w-]+)", self.headers.get("content-type", ""), re.I)
        if m:
            charset = m.group(1)
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


def fetch(url, timeout=10.0):
    """GET a URL, following redirects. Never raises for HTTP or network errors."""
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    })
    try:
        with _opener.open(req, timeout=timeout) as r:
            body = r.read(MAX_BODY)
            headers = {k.lower(): v for k, v in r.headers.items()}
            return Response(url, r.status, headers, body, final_url=r.geturl())
    except urllib.error.HTTPError as e:
        headers = {k.lower(): v for k, v in (e.headers or {}).items()}
        body = b""
        try:
            body = e.read(MAX_BODY)
        except Exception:
            pass
        return Response(url, e.code, headers, body, final_url=e.geturl() or url)
    except urllib.error.URLError as e:
        return Response(url, error=_reason(e.reason))
    except (socket.timeout, TimeoutError):
        return Response(url, error="timed out")
    except Exception as e:  # ssl errors, connection resets, bad URLs
        return Response(url, error=_reason(e))


def _reason(err):
    if isinstance(err, ssl.SSLCertVerificationError):
        return "SSL certificate problem: %s" % (err.verify_message or err)
    if isinstance(err, socket.gaierror):
        return "domain does not resolve"
    if isinstance(err, (socket.timeout, TimeoutError)):
        return "timed out"
    return str(err) or err.__class__.__name__
