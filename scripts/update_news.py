"""Collect relevant Ireland updates from accessible official sources.

The Irish Immigration Service currently blocks automated requests (HTTP 403),
so this collector uses other official Irish government/parliament sources.
A source outage never deletes or overwrites the existing noticias.json.
"""

import json
import os
import re
import html
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

SOURCES = [
    ("https://www.gov.ie/en/news/", "gov.ie"),
    ("https://www.enterprise.gov.ie/en/news-and-events/", "enterprise.gov.ie"),
    ("https://www.oireachtas.ie/en/rss/press-releases.xml", "oireachtas.ie"),
]

KEYWORDS = (
    "immigration", "immigrant", "migration", "migrant", "visa", "citizenship",
    "employment permit", "work permit", "international protection", "asylum",
    "residence permission", "non-eea", "non eea", "stamp 1", "stamp 2",
    "stamp 4", "student permission", "international student",
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EverhopeNewsBot/2.0; public-information-collector)",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/html;q=0.9, */*;q=0.8",
}
MAX_BYTES = 3_000_000


class AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current_href = None
        self.current_text = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            self.current_href = dict(attrs).get("href")
            self.current_text = []

    def handle_data(self, data):
        if self.current_href is not None:
            self.current_text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.current_href is not None:
            title = " ".join(" ".join(self.current_text).split())
            self.links.append((title, self.current_href))
            self.current_href = None
            self.current_text = []


def fetch(url):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=25) as response:
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("resposta excede o limite de tamanho")
    return payload


def relevant(title, url):
    text = f"{title} {url}".lower().replace("–", "-")
    return any(word in text for word in KEYWORDS)


def allowed_url(url, expected_domain):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == expected_domain or host.endswith("." + expected_domain))


def parse_rss(payload, source_url, domain):
    root = ET.fromstring(payload)
    results = []
    nodes = root.findall(".//item")
    if nodes:
        for node in nodes:
            title = clean(node.findtext("title", ""))
            link = (node.findtext("link", "") or "").strip()
            date = (node.findtext("pubDate", "") or "").strip()
            if title and allowed_url(link, domain) and relevant(title, link):
                results.append({"title": title, "url": link, "date": date})
        return results

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//atom:entry", ns):
        title = clean(node.findtext("atom:title", default="", namespaces=ns))
        link_node = node.find("atom:link", ns)
        link = urljoin(source_url, link_node.attrib.get("href", "")) if link_node is not None else ""
        date = (node.findtext("atom:published", default="", namespaces=ns)
                or node.findtext("atom:updated", default="", namespaces=ns))
        if title and allowed_url(link, domain) and relevant(title, link):
            results.append({"title": title, "url": link, "date": date})
    return results


def clean(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(html.unescape(value).split())


def parse_html(payload, source_url, domain):
    parser = AnchorParser()
    parser.feed(payload.decode("utf-8", "replace"))
    results = []
    for title, href in parser.links:
        title = clean(title)
        link = urljoin(source_url, html.unescape(href or ""))
        if len(title) < 12 or not allowed_url(link, domain):
            continue
        if relevant(title, link):
            results.append({"title": title, "url": link, "date": ""})
    return results


def main():
    output = Path("noticias.json")
    old = {"updated_at": None, "items": []}
    if output.exists():
        try:
            old = json.loads(output.read_text(encoding="utf-8"))
            if not isinstance(old, dict) or not isinstance(old.get("items", []), list):
                old = {"updated_at": None, "items": []}
        except (OSError, json.JSONDecodeError):
            old = {"updated_at": None, "items": []}

    collected = []
    successful_sources = 0
    errors = []

    for source_url, domain in SOURCES:
        try:
            payload = fetch(source_url)
            successful_sources += 1
            content_type = ""
            # RSS/XML sources are parsed as XML; HTML pages as HTML.
            if source_url.endswith(".xml") or payload.lstrip().startswith(b"<?xml") or b"<rss" in payload[:500].lower():
                found = parse_rss(payload, source_url, domain)
            else:
                found = parse_html(payload, source_url, domain)
            collected.extend(found)
            print(f"Fonte consultada: {domain} ({len(found)} atualizações relevantes).")
        except Exception as exc:
            errors.append(f"{source_url}: {type(exc).__name__}: {exc}")
            print(f"Aviso: não foi possível consultar {domain}: {type(exc).__name__}: {exc}")

    # Keep fresh items first, then retain older items if sources return fewer results.
    combined = []
    seen = set()
    for item in collected + old.get("items", []):
        url = item.get("url", "") if isinstance(item, dict) else ""
        title = item.get("title", "") if isinstance(item, dict) else ""
        if not url or not title or url in seen:
            continue
        seen.add(url)
        combined.append({"title": title, "url": url, "date": item.get("date", "")})
        if len(combined) >= 15:
            break

    if successful_sources == 0:
        print("::warning::Nenhuma fonte oficial respondeu. O noticias.json anterior foi preservado; não houve atualização de conteúdo.")
        if errors:
            print("\n".join(errors))
        return

    if not collected:
        print("::warning::As fontes responderam, mas não retornaram notícias relacionadas aos temas da Everhope. O feed anterior foi preservado.")
        return

    data = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "items": combined,
    }
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Feed atualizado: {len(collected)} novas atualizações relevantes; {len(combined)} itens no total.")


if __name__ == "__main__":
    main()
