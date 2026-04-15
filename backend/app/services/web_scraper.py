"""Public web scraper focused on Wikipedia and generic readable pages."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import socket
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from backend.app.config import MAX_WEB_TEXT_CHARS, WEB_SCRAPER_TIMEOUT, WIKIPEDIA_USER_AGENT


@dataclass
class ScrapedDocument:
    title: str
    text: str
    source_url: str
    source_type: str


class WebScraperService:
    def __init__(self) -> None:
        self.timeout = WEB_SCRAPER_TIMEOUT
        self.headers = {"User-Agent": WIKIPEDIA_USER_AGENT}

    def scrape_url(self, url: str) -> dict:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        self._validate_public_url(parsed.hostname)

        response = requests.get(url, headers=self.headers, timeout=self.timeout)
        response.raise_for_status()

        if "wikipedia.org" in host:
            return self._scrape_wikipedia(url, response.text)
        return self._scrape_generic(url, response.text)

    def _validate_public_url(self, hostname: str | None) -> None:
        if not hostname:
            raise ValueError("Invalid URL: hostname is missing")

        lowered = hostname.lower()
        blocked_hosts = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
        if lowered in blocked_hosts or lowered.endswith(".local"):
            raise ValueError("Local or internal URLs are not allowed for ingestion")

        ip = None
        try:
            ip = ipaddress.ip_address(lowered)
        except ValueError:
            ip = None

        if ip is not None:
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise ValueError("Private/internal IP URLs are not allowed for ingestion")
            return

        try:
            resolved_ips = {ai[4][0] for ai in socket.getaddrinfo(hostname, None)}
        except socket.gaierror:
            return

        for resolved in resolved_ips:
            try:
                ip = ipaddress.ip_address(resolved)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    raise ValueError("Hostname resolves to a private/internal IP and is blocked")
            except ValueError as exc:
                if "blocked" in str(exc):
                    raise
                continue

    def _scrape_wikipedia(self, url: str, html: str) -> dict:
        soup = BeautifulSoup(html, "html.parser")
        title_node = soup.select_one("h1#firstHeading") or soup.select_one("title")
        title = title_node.get_text(" ", strip=True) if title_node else url

        content_root = soup.select_one("#mw-content-text .mw-parser-output") or soup.body or soup
        parts: list[str] = []
        for node in content_root.find_all(["h2", "h3", "p", "li"], recursive=True):
            text = node.get_text(" ", strip=True)
            if not text:
                continue
            if node.name in {"h2", "h3"}:
                parts.append(f"\n{text}\n")
            elif len(text) > 30:
                parts.append(text)

        text = "\n".join(parts).strip()[:MAX_WEB_TEXT_CHARS]
        return {
            "title": title,
            "text": text,
            "source_url": url,
            "source_type": "wikipedia",
        }

    def _scrape_generic(self, url: str, html: str) -> dict:
        soup = BeautifulSoup(html, "html.parser")
        title_node = soup.select_one("h1") or soup.select_one("title")
        title = title_node.get_text(" ", strip=True) if title_node else url

        parts: list[str] = []
        for paragraph in soup.find_all("p"):
            text = paragraph.get_text(" ", strip=True)
            if len(text) > 40:
                parts.append(text)

        text = "\n".join(parts).strip()[:MAX_WEB_TEXT_CHARS]
        if not text:
            text = soup.get_text(" ", strip=True)[:MAX_WEB_TEXT_CHARS]

        return {
            "title": title,
            "text": text,
            "source_url": url,
            "source_type": "public_web",
        }


web_scraper_service = WebScraperService()
