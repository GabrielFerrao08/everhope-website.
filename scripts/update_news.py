"""Collect recent official Irish Immigration Service updates for Everhope."""
import json
import re
import html
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://www.irishimmigration.ie"
FEED_URLS = [
    f"{BASE}/category/updates-and-announcements/feed/",
    f"{BASE}/news-and-updates/feed/",
    f"{BASE}/feed/",
]
REST_URL = f"{BASE}/wp-json/wp/v2/posts?per_page=30&_fields=date,link,title"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EverhopeNewsBot/1.0; +https://gabrielferrao08.github.io/everhope-website./)",
    "Accept": "application/rss+xml, application/atom+xml, application/json, application/xml, text/xml, */*",
}


def fetch(url):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(html.unescape(value).split())


def parse_feed(payload):
    root = ET.fromstring(payload)
    items = []
    # RSS 2.0
    for node in root.findall(".//item"):
        title = clean_text(node.findtext("title"))
        url = (node.findtext("link") or "").strip()
        date = (node.findtext("pubDate") or "").strip()
        if title and url.startswith(BASE):
            items.append({"title": title, "url": url, "date": date})
    # Atom fallback
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for node in root.findall(".//atom:entry", ns):
            title = clean_text(node.findtext("atom:title", default="", namespaces=ns))
            link = node.find("atom:link", ns)
            url = link.attrib.get("href", "") if link is not None else ""
            date = (node.findtext("atom:published", default="", namespaces=ns)
                    or node.findtext("atom:updated", default="", namespaces=ns))
            if title and url.startswith(BASE):
                items.append({"title": title, "url": url, "date": date})
    return items


def parse_rest(payload):
    data = json.loads(payload.decode("utf-8"))
    items = []
    for post in data:
        title = clean_text(post.get("title", {}).get("rendered", ""))
        url = post.get("link", "")
        date = post.get("date", "")
        if title and url.startswith(BASE) and any(word in url.lower() for word in ("news", "update", "announcement")):
            items.append({"title": title, "url": url, "date": date})
    return items


def main():
    errors = []
    found = []
    # Prefer narrowly scoped official update feeds; fall back to the WordPress REST API.
    for url in FEED_URLS:
        try:
            found = parse_feed(fetch(url))
            if found:
                break
        except Exception as exc:
            errors.append(f"{url}: {type(exc).__name__}: {exc}")
    if not found:
        try:
            found = parse_rest(fetch(REST_URL))
        except Exception as exc:
            errors.append(f"{REST_URL}: {type(exc).__name__}: {exc}")

    # Deduplicate and keep the newest official items. Never erase a working feed on failure.
    unique = []
    seen = set()
    for item in found:
        if item["url"] not in seen:
            seen.add(item["url"])
            unique.append(item)
        if len(unique) >= 15:
            break

    output = Path("noticias.json")
    if not unique:
        details = "\n".join(errors)
        raise RuntimeError("Não foi possível obter atualizações oficiais. O feed anterior foi preservado.\n" + details)

    output.write_text(
        json.dumps({"updated_at": datetime.now(timezone.utc).isoformat(), "items": unique}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Feed atualizado com {len(unique)} publicações oficiais.")


if __name__ == "__main__":
    main()
