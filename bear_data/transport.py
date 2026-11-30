"""Size-limited downloads for official source files and release assets."""

from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


def check_url(url, allow_loopback=False):
    uri = urlsplit(url)
    if uri.username or uri.password or uri.fragment:
        raise ValueError("URL credentials and fragments are unsupported")
    if uri.scheme == "https" and uri.hostname:
        return
    if allow_loopback and uri.scheme == "http" and uri.hostname in {"localhost", "127.0.0.1", "::1"}:
        return
    raise ValueError("network data requires HTTPS")


class CheckedRedirects(HTTPRedirectHandler):
    def __init__(self, allow_loopback):
        self.allow_loopback = allow_loopback

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.allow_loopback)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url, *, allow_loopback=False):
    check_url(url, allow_loopback)
    request = Request(url, headers={"User-Agent": "japan-bear-data/0.1 (+public dataset tools)"})
    return build_opener(CheckedRedirects(allow_loopback)).open(request, timeout=25)


def fetch_bytes(url, maximum, *, allow_loopback=False):
    with open_url(url, allow_loopback=allow_loopback) as stream:
        payload = stream.read(maximum + 1)
    if len(payload) > maximum:
        raise ValueError("download exceeds limit")
    return payload
