"""Bounded public-page collection and reproducible HTML facts."""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

MAX_BYTES = 128 * 1024
USER_AGENT = "DomainReview/0.2"


def normalize_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValueError("请输入有效的网址")
    raw = value.strip()
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        if (parts.scheme not in ("https", "http") or not host or parts.username is not None
                or parts.password is not None or parts.port not in (None, 80, 443)
                or any(ord(char) < 33 for char in raw)):
            raise ValueError()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not re.fullmatch(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})", host):
                raise ValueError()
        if ":" in host:
            host = f"[{host}]"
        netloc = host + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, netloc, quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~"),
                           quote(parts.query, safe="/%?:@!$&'()*+,;=-._~"), ""))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("仅支持不含账号密码的 HTTP(S) 网址和标准端口") from exc


class PageParser(HTMLParser):
    def __init__(self, url: str):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.text: list[str] = []
        self.links: list[str] = []
        self.forms: list[str] = []
        self.hidden_forms = 0
        self.iframe_count = 0
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self.ignored += 1
        if tag == "form":
            action = urljoin(self.url, attributes.get("action") or self.url)
            if urlsplit(action).scheme in ("http", "https"):
                self.forms.append(action)
            style = (attributes.get("style") or "").replace(" ", "").lower()
            if "hidden" in attributes or "display:none" in style or "visibility:hidden" in style:
                self.hidden_forms += 1
        if tag == "iframe":
            self.iframe_count += 1
        if tag == "a" and attributes.get("href"):
            link = urljoin(self.url, attributes["href"])
            if urlsplit(link).scheme in ("http", "https"):
                self.links.append(link)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.ignored = max(0, self.ignored - 1)

    def handle_data(self, data):
        if not self.ignored and data.strip():
            self.text.append(data.strip())


def parse_page(html: str, url: str) -> dict:
    parser = PageParser(url)
    parser.feed(html)
    origin = urlsplit(url).hostname
    return {
        "text": "\n".join(parser.text),
        "links": list(dict.fromkeys(parser.links))[:100],
        "forms": parser.forms[:50],
        "external_forms": [action for action in parser.forms
                           if urlsplit(action).hostname != origin][:50],
        "hidden_forms": parser.hidden_forms,
        "iframe_count": parser.iframe_count,
    }


def public_addresses(host: str, port: int) -> list[str]:
    addresses = list(dict.fromkeys(item[4][0] for item in socket.getaddrinfo(
        host, port, type=socket.SOCK_STREAM)))
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("在线取证仅支持公网地址")
    return addresses


class PublicPageFetcher:
    """Pin validated DNS addresses, recheck redirects, count every HTTP request."""

    def __init__(self, limit: int = 8, timeout: float = 8):
        self.limit = limit
        self.used = 0
        self.timeout = timeout
        self.started = time.monotonic()

    def _get(self, url: str) -> tuple[int, dict, bytes]:
        url = normalize_url(url)
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        addresses = public_addresses(parts.hostname, port)
        remaining = min(self.timeout, 30 - (time.monotonic() - self.started))
        if self.used >= self.limit or remaining <= 0:
            raise RuntimeError("页面取证预算已用尽")
        self.used += 1
        connection_type = (http.client.HTTPSConnection if parts.scheme == "https"
                           else http.client.HTTPConnection)
        connection = connection_type(parts.hostname, port, timeout=remaining)
        # Keep hostname-based TLS verification while connecting only to checked IPs.
        connection._create_connection = lambda _address, timeout, source_address=None: (
            socket.create_connection((addresses[0], port), timeout, source_address))
        try:
            connection.request("GET", urlunsplit(("", "", parts.path or "/", parts.query, "")),
                               headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain"})
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            content_type = headers.get("content-type", "").lower()
            allowed_types = ("text/html", "application/xhtml+xml", "text/plain")
            if response.status == 200 and not any(kind in content_type for kind in allowed_types):
                raise RuntimeError("仅接收文本与 HTML，不读取二进制响应")
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise RuntimeError("页面超过 128 KiB 取证上限，未保存不完整页面")
            return response.status, headers, data
        finally:
            connection.close()

    def __call__(self, url: str) -> dict:
        current = normalize_url(url)
        robots_checked: dict[str, RobotFileParser] = {}
        for _ in range(4):
            parts = urlsplit(current)
            origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
            if origin not in robots_checked:
                robots_url = origin + "/robots.txt"
                status, _headers, data = self._get(robots_url)
                if status not in (200, 404):
                    raise RuntimeError("无法确认 robots.txt 许可，停止在线取证")
                robots = RobotFileParser(robots_url)
                robots.parse(data.decode("utf-8", errors="replace").splitlines()
                             if status == 200 else [])
                robots_checked[origin] = robots
            if not robots_checked[origin].can_fetch(USER_AGENT, current):
                raise RuntimeError("robots.txt 不允许本次页面取证")
            status, headers, data = self._get(current)
            if status in (301, 302, 303, 307, 308) and headers.get("location"):
                current = normalize_url(urljoin(current, headers["location"]))
                continue
            if status != 200:
                raise RuntimeError(f"目标页面返回 HTTP {status}")
            content_type = headers.get("content-type", "").lower()
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                raise RuntimeError("仅接收 HTML 页面，不下载文件")
            charset = content_type.partition("charset=")[2].split(";")[0].strip(' "') or "utf-8"
            try:
                html = data.decode(charset, errors="replace")
            except LookupError:
                html = data.decode("utf-8", errors="replace")
            return {"url": current, "html": html, "text": parse_page(html, current)["text"]}
        raise RuntimeError("重定向次数超过上限")
