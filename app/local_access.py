"""Single-user workbench: loopback by default, authenticated bridge in Docker."""
from __future__ import annotations

import os
import re
from base64 import b64encode
from hmac import compare_digest
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse


def loopback(host: str) -> bool:
    host = str(host or "").strip("[]").lower()
    if host == "localhost":
        return True
    try:
        address = ip_address(host)
        return address.is_loopback or bool(
            getattr(address, "ipv4_mapped", None) and address.ipv4_mapped.is_loopback)
    except ValueError:
        return False


def local_request(request: Request) -> bool:
    # Both the peer and Host matter: a DNS-rebinding Host or a local reverse
    # proxy does not turn an arbitrary remote page into the local workbench.
    return bool(request.client and loopback(request.client.host)
                and loopback(request.url.hostname or ""))


def _authority(value: str) -> bool:
    # Reject userinfo, paths, empty/invalid ports and ambiguous Host syntax.
    if not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:.]+\])(?::[1-9][0-9]{0,4})?", value):
        return False
    try:
        parsed = urlsplit('//' + value)
        return bool(parsed.hostname) and (parsed.port is None or parsed.port > 0)
    except ValueError:
        return False


def _same_origin(target_url: str, value: str) -> bool:
    try:
        origin, target = urlsplit(value), urlsplit(target_url)
        def identity(url):
            return (url.scheme, (url.hostname or "").lower(),
                    url.port or (443 if url.scheme == "https" else 80))
        return (_authority(origin.netloc)
                and origin.scheme in {"http", "https"}
                and origin.path in {"", "/"} and not origin.query and not origin.fragment
                and identity(origin) == identity(target))
    except ValueError:
        return False


class LocalAccessMiddleware:
    """Do not trust forwarded client IPs or use a private subnet as authentication."""
    def __init__(self, app):
        self.app = app
        self.credentials = None
        self.public_origin = os.environ.get("JHUB_PUBLIC_ORIGIN", "").strip().rstrip("/")
        password_file = os.environ.get("JHUB_PASSWORD_FILE")
        if password_file:
            password = Path(password_file).read_bytes().strip()
            if len(password) < 16 or not all(33 <= c <= 126 for c in password):
                raise ValueError("J-hub 访问密码须为至少 16 位可打印的非空格 ASCII 字符")
            self.credentials = b"Basic " + b64encode(b"admin:" + password)
        if self.public_origin:
            origin = urlsplit(self.public_origin)
            if (not self.credentials or origin.scheme != "https" or not origin.hostname
                    or not _same_origin(self.public_origin, self.public_origin)):
                raise ValueError("请同时配置访问密码与完整的 JHUB_PUBLIC_ORIGIN（https://域名，不含路径）")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive=receive)
        path = scope.get("path", "")
        api = path == "/api" or path.startswith("/api/")
        error = None
        try:
            single_host = (len(request.headers.getlist("host")) == 1
                           and _authority(request.headers.get("host", "")))
            target = str(request.url)
            if self.credentials:
                # HTTPS terminates at the configured reverse proxy; use the exact
                # external authority for origin checks, never X-Forwarded-Host.
                public = bool(self.public_origin) and _same_origin(
                    self.public_origin, "https://" + request.headers.get("host", ""))
                valid = single_host and (public or loopback(request.url.hostname or ""))
                if public:
                    target = self.public_origin
            else:
                valid = single_host and local_request(request)
        except ValueError:
            valid = False
        if not valid:
            error = ("请使用本机地址或已配置的 HTTPS 域名访问 J-hub" if self.credentials else
                     "当前工作台仅供本机使用，请通过 127.0.0.1 或 localhost 访问")
        elif api and (len(request.headers.getlist("origin")) > 1
                      or request.headers.get("sec-fetch-site", "") in {"cross-site", "same-site"}
                      or ("origin" in request.headers and not _same_origin(target, request.headers["origin"]))):
            error = "请从 J-hub 同源页面发起请求"
        elif self.credentials and not (path == "/health" and request.method == "GET"):
            provided = request.headers.get("authorization", "").encode("latin-1")
            if not compare_digest(provided, self.credentials):
                await JSONResponse({"detail": "需要 J-hub 访问密码"}, status_code=401,
                                   headers={"Cache-Control": "no-store", "WWW-Authenticate": 'Basic realm="J-hub"'})(scope, receive, send)
                return
        if error:
            await JSONResponse({"detail": error}, status_code=403,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
            return

        async def secure_send(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers += [(b"x-content-type-options", b"nosniff"),
                            (b"x-frame-options", b"DENY"),
                            (b"referrer-policy", b"same-origin")]
                if not path.startswith("/static/"):
                    headers = [(k, v) for k, v in headers if k.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)
        # Pure ASGI: do not buffer media, exports or SSE streams.
        await self.app(scope, receive, secure_send)
