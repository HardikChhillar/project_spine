"""Reads one public web page or picture that a person asked for. Never reaches this computer or the local network."""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from urllib.parse import quote, urljoin, urlsplit

import certifi

AGENT = "Mozilla/5.0 (compatible; Spine/1.0)"


class WebError(ValueError):
    """The message is safe to show to the person."""


def public(url: str) -> tuple[str, str, str]:
    """Host, address and path of an allowed link. The address is fixed here, so the name cannot point elsewhere afterwards."""
    try:
        u = urlsplit(url.strip())
        host = (u.hostname or "").encode("idna").decode()
        port = u.port
    except ValueError:
        raise WebError("That is not a web link") from None
    if u.scheme != "https" or not host or port not in (None, 443) or u.username or u.password:
        raise WebError("Use a normal link that starts with https://")
    try:
        found = {i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise WebError("That website could not be found. Check the link and your internet.") from None
    if not found or not all((a := ipaddress.ip_address(x.split("%")[0])).is_global and not a.is_multicast for x in found):
        raise WebError("That link points to a private address, so it was not opened")
    path = quote(u.path or "/", safe="/%:@!$&'()*+,;=-._~") + (f"?{quote(u.query, safe='/%:@!$&()*+,;=-._~?')}" if u.query else "")
    return host, sorted(found, key=lambda x: ":" in x)[0], path


def get(url: str, most: int = 6_000_000, seconds: int = 25) -> tuple[bytes, str, str]:
    """Body, content type and final link."""
    end, context = time.monotonic() + seconds, ssl.create_default_context(cafile=certifi.where())
    for _ in range(5):
        host, address, path = public(url)
        con = http.client.HTTPSConnection(host, timeout=10, context=context)
        try:
            con.sock = context.wrap_socket(socket.create_connection((address, 443), timeout=10), server_hostname=host)
            con.request("GET", path, headers={"User-Agent": AGENT, "Accept": "*/*", "Accept-Encoding": "identity", "Accept-Language": "en-IN,en"})
            r = con.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("location"):
                url = urljoin(url, r.getheader("location"))
                continue
            if r.status != 200:
                raise WebError(f"That website refused the request (code {r.status}). Type the details yourself.")
            body = bytearray()
            while part := r.read(65536):
                body += part
                if len(body) > most:
                    raise WebError("That page is too large to read")
                if time.monotonic() > end:
                    raise WebError("That website is too slow. Try again, or type the details yourself.")
            return bytes(body), r.getheader("content-type") or "", url
        except (OSError, http.client.HTTPException):
            raise WebError("That website did not answer. Try again, or type the details yourself.") from None
        finally:
            con.close()
    raise WebError("That link redirects too many times")
