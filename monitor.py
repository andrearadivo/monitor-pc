"""Monitor for used & refurbished 14" ultrabook listings on Subito.it, Vinted.it, and BackMarket.it."""

from __future__ import annotations

import argparse
import html
import json
import os
import random
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from curl_cffi import requests as curl_requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
SEEN_FILE = BASE_DIR / "seen.json"

SUBITO_API_URL = "https://hades.subito.it/v1/search/items"
VINTED_HOME_URL = "https://www.vinted.it"
VINTED_CATALOG_URL = "https://api.vinted.it/svc-catalogue/items"
VINTED_CATALOG_FALLBACK_URL = "https://www.vinted.it/api/v2/catalog/items"
VINTED_ITEM_URL = "https://www.vinted.it/items/{item_id}"
BACKMARKET_SEARCH_URL = "https://www.backmarket.it/it-it/search"

QUERIES = [
    "Zenbook 14",
    "Zenbook S 14",
    "Vivobook S 14",
    "Vivobook S14",
    "IdeaPad Pro 5",
    "Yoga Pro 7",
    "Yoga Slim 7",
    "Swift Go 14",
    "OmniBook Ultra",
    "Pavilion Plus 14",
    "Prestige 14",
    "MateBook 14",
    "XPS 14",
    "Latitude 7440",
    "Latitude 7450",
    "EliteBook 845",
    "EliteBook 840",
    "ZBook Firefly 14",
    "ThinkPad P14s",
    "ThinkPad T14 AMD",
    "ThinkPad T14s",
    "ThinkPad X1 Carbon",
]

MIN_PRICE = 500.0
MAX_PRICE = 1050.0
EXPANDABLE_16GB_MAX_PRICE = 700.0
EXPANDABLE_RAM_QUERIES = {
    "EliteBook 845",
    "EliteBook 840",
    "ZBook Firefly 14",
    "ThinkPad P14s",
    "ThinkPad T14 AMD",
}
MAX_VINTED_DETAIL_FETCHES_PER_RUN = 15

# Marketplace listings on Subito.it / Vinted.it are primarily in Italian/French.
EXCLUDE_KEYWORDS = [
    "rotto",
    "guasto",
    "ricambi",
    "non funzionante",
    "schermo rotto",
    "custodia",
    "cover",
    "caricabatterie",
    "alimentatore",
    "batteria esaurita",
    "snapdragon",
    "x elite",
    "x plus",
    "zenbook a14",
    "i7-10",
    "i7-11",
    "i7-12",
    "i5-11",
    "i5-12",
    "1065g7",
    "1165g7",
    "125u",
    "155u",
    "225u",
    "255u",
    "265u",
    "celeron",
    "pentium",
    "core i3",
    "i3-",
    "8th gen",
    "9th gen",
    "10th gen",
    "11th gen",
    "12th gen",
    "ux425",
    "ux431",
    "ux433",
    "ux434",
    "um425",
    "um433",
    "omnibook 5",
    "45% ntsc",
    "8gb",
    "8 gb",
    "8go",
]

_SIMPLE_EXCLUDES = [
    kw.lower()
    for kw in EXCLUDE_KEYWORDS
    if kw.lower() not in {"cover", "8gb", "8 gb", "8go"}
]
_COVER_RE = re.compile(r"\bcover\b", re.IGNORECASE)
_8GB_RE = re.compile(r"(?<!\d)8\s?(?:gb|go)\b", re.IGNORECASE)
_16GB_RE = re.compile(
    r"(?<!\d)16\s?(?:gb|go)\b|\bram\s*:?\s*16\b|\b16\s+ram\b", re.IGNORECASE
)
_32GB_RE = re.compile(
    r"(?<!\d)32\s?(?:gb|go)\b|\bram\s*:?\s*32\b|\b32\s+ram\b", re.IGNORECASE
)

# Reject legacy CPUs (Intel <= 12th gen, AMD Ryzen 2000-5000) and older chassis
_OLD_INTEL_RE = re.compile(
    r"\bi[3579][-\s]?(?:[4-9]\d{3}|1[012]\d{2,3})[a-z0-9]*\b", re.IGNORECASE
)
_OLD_RYZEN_RE = re.compile(
    r"\b(?:ryzen\s*[3579]\s*(?:pro\s*)?)?[2345]\d{3}[uhx]{1,2}\b", re.IGNORECASE
)
_OLD_THINKPAD_RE = re.compile(
    r"\b(?:t14s?|p14s)\s+(?:gen\s*[12]|g[12])\b"
    r"|\bx1\s*carbon\s+(?:gen\s*(?:[1-9]|10)|g(?:[1-9]|10))\b",
    re.IGNORECASE,
)
_OLD_HP_GEN_RE = re.compile(
    r"\b(?:elitebook\s*84[05]|zbook\s*firefly\s*14)\s+g[5678]\b", re.IGNORECASE
)

_KB_AZERTY_RE = re.compile(r"\bazerty\b", re.IGNORECASE)
_KB_FRANCESE_RE = re.compile(r"\bfrancese\b", re.IGNORECASE)
_KB_PORTOGHESE_RE = re.compile(r"\bportoghese\b", re.IGNORECASE)
_KB_QWERTZ_RE = re.compile(r"\bqwertz\b", re.IGNORECASE)
_KB_TEDESCO_RE = re.compile(r"\btedesco\b", re.IGNORECASE)
_KB_SPAGNOLO_RE = re.compile(r"\bspagnolo\b", re.IGNORECASE)
_KB_US_STRICT_RE = re.compile(r"\bUS\b")
_KB_US_CONTEXT_RE = re.compile(
    r"\b(?:tastiera|layout|keyboard|qwerty|ansi)\s+us\b|\bus\s+(?:layout|keyboard)\b",
    re.IGNORECASE,
)
_KB_UK_STRICT_RE = re.compile(r"\bUK\b")
_KB_UK_CONTEXT_RE = re.compile(
    r"\b(?:tastiera|layout|keyboard|qwerty)\s+(?:uk|inglese)\b|\buk\s+(?:layout|keyboard)\b",
    re.IGNORECASE,
)

_CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class PlatformBlockedError(RuntimeError):
    """Raised when a platform returns 403 or 429 and remaining queries should stop."""

    def __init__(self, platform: str, status_code: int) -> None:
        self.platform = platform
        self.status_code = status_code
        super().__init__(f"{platform} returned HTTP {status_code}")


@dataclass
class Listing:
    """Normalized listing representation across supported platforms."""

    unique_id: str
    platform: str
    query: str
    title: str
    description: str
    price: float | None
    location: str
    url: str


def configure_stdout() -> None:
    """Ensure UTF-8 output on Windows consoles without failing on emojis/symbols."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def random_pause(min_sec: float = 1.5, max_sec: float = 2.8) -> None:
    """Sleep for a random interval between queries to reduce rate-limit risk."""
    time.sleep(random.uniform(min_sec, max_sec))


def parse_price(raw_value: Any) -> float | None:
    """Parse numeric price from string, number, or Vinted dict structure."""
    if raw_value is None:
        return None
    if isinstance(raw_value, dict):
        raw_value = raw_value.get("amount") or raw_value.get("value")
    if isinstance(raw_value, (int, float)):
        return float(raw_value)
    if not isinstance(raw_value, str):
        return None
    cleaned = raw_value.replace("€", "").replace("EUR", "").strip()
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    match = re.search(r"\d+(?:\.\d+)?", cleaned)
    return float(match.group(0)) if match else None


def has_excluded_keywords(text: str) -> bool:
    """Return True if text contains any excluded keyword or legacy hardware pattern."""
    lowered = text.lower()
    if any(kw in lowered for kw in _SIMPLE_EXCLUDES):
        return True
    if (
        _COVER_RE.search(text)
        or _8GB_RE.search(text)
        or _OLD_INTEL_RE.search(text)
        or _OLD_RYZEN_RE.search(text)
        or _OLD_THINKPAD_RE.search(text)
        or _OLD_HP_GEN_RE.search(text)
    ):
        return True
    return False


def is_expandable_model(query: str, text: str) -> bool:
    """Return True for business models with socketed/expandable RAM."""
    if query in EXPANDABLE_RAM_QUERIES:
        return True
    lowered = text.lower()
    if (
        "elitebook 845" in lowered
        or "elitebook 840" in lowered
        or "zbook firefly 14" in lowered
        or "thinkpad p14s" in lowered
    ):
        return True
    if "thinkpad t14" in lowered and ("amd" in lowered or "ryzen" in lowered):
        return True
    return False


def build_listing_fingerprint(listing: Listing) -> str:
    """Build a platform+title+price fingerprint to catch reposts under new IDs."""
    platform_slug = re.sub(r"[^a-z0-9]+", "", listing.platform.lower())
    norm_title = re.sub(r"[^a-z0-9]+", " ", listing.title.lower()).strip()
    norm_title = re.sub(r"\s+", "-", norm_title)[:60]
    price_key = str(int(round(listing.price))) if listing.price is not None else "na"
    return f"fp:{platform_slug}:{norm_title}:{price_key}"


def passes_filters(listing: Listing) -> bool:
    """Validate price range, exclusion keywords, and RAM rules."""
    if listing.price is None or not (MIN_PRICE <= listing.price <= MAX_PRICE):
        return False

    combined = f"{listing.title}\n{listing.description}"
    if has_excluded_keywords(combined):
        return False

    if _32GB_RE.search(combined):
        return True

    if (
        is_expandable_model(listing.query, combined)
        and listing.price <= EXPANDABLE_16GB_MAX_PRICE
        and _16GB_RE.search(combined)
    ):
        return True

    return False


def detect_keyboard_warnings(text: str) -> list[str]:
    """Detect non-Italian keyboard hints without false positives on ASUS/USB/usato."""
    warnings: list[str] = []
    if _KB_AZERTY_RE.search(text):
        warnings.append("AZERTY")
    if _KB_FRANCESE_RE.search(text):
        warnings.append("French")
    if _KB_PORTOGHESE_RE.search(text):
        warnings.append("Portuguese")
    if _KB_QWERTZ_RE.search(text):
        warnings.append("QWERTZ")
    if _KB_TEDESCO_RE.search(text):
        warnings.append("German")
    if _KB_SPAGNOLO_RE.search(text):
        warnings.append("Spanish")
    if _KB_US_STRICT_RE.search(text) or _KB_US_CONTEXT_RE.search(text):
        warnings.append("US")
    if _KB_UK_STRICT_RE.search(text) or _KB_UK_CONTEXT_RE.search(text):
        warnings.append("UK")
    return warnings


def _extract_subito_price(ad: dict[str, Any]) -> float | None:
    for feat in ad.get("features", []):
        if feat.get("uri") == "/price":
            values = feat.get("values") or []
            if values:
                return parse_price(values[0].get("key") or values[0].get("value"))
    return None


def _extract_subito_location(ad: dict[str, Any]) -> str:
    geo = ad.get("geo") or {}
    town = (geo.get("town") or {}).get("value")
    city = geo.get("city") or {}
    province_short = city.get("short_name")
    province_name = city.get("value")
    region = (geo.get("region") or {}).get("value")

    if town and province_short:
        return f"{town} ({province_short})"
    if town and province_name:
        return f"{town} ({province_name})"
    if province_name:
        return str(province_name)
    if region:
        return str(region)
    return "Italy"


def fetch_subito_listings(seen_ids: set[str]) -> list[Listing]:
    """Query Subito.it JSON search API for all configured ultrabook queries."""
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": _CHROME_UA,
            "Accept": "application/json",
            "X-Subito-Channel": "web",
        }
    )

    results: list[Listing] = []
    local_seen: set[str] = set()

    for idx, query in enumerate(QUERIES):
        if idx > 0:
            random_pause()

        params = {
            "q": query,
            "c": 10,  # Computers / IT
            "t": "s",  # For sale
            "ps": int(MIN_PRICE),
            "pe": int(MAX_PRICE),
            "sort": "datedesc",
            "lim": 30,
            "start": 0,
        }
        resp = session.get(SUBITO_API_URL, params=params, timeout=15)
        if resp.status_code in (403, 429):
            raise PlatformBlockedError("Subito.it", resp.status_code)
        resp.raise_for_status()

        payload = resp.json()
        ads = payload.get("ads") or []
        print(f"[Subito.it] '{query}': {len(ads)} listings fetched", flush=True)

        for ad in ads:
            urn = str(ad.get("urn") or "")
            raw_id = urn.split(":list:")[-1] if ":list:" in urn else urn
            if not raw_id:
                continue
            unique_id = f"subito:{raw_id}"
            if unique_id in seen_ids or unique_id in local_seen:
                continue

            urls = ad.get("urls") or {}
            ad_url = urls.get("default") or urls.get("mobile") or ""
            listing = Listing(
                unique_id=unique_id,
                platform="Subito.it",
                query=query,
                title=str(ad.get("subject") or "").strip(),
                description=str(ad.get("body") or "").strip(),
                price=_extract_subito_price(ad),
                location=_extract_subito_location(ad),
                url=ad_url,
            )
            if passes_filters(listing):
                local_seen.add(unique_id)
                results.append(listing)

    return results


def _extract_vinted_item_details(html_text: str) -> tuple[str, str]:
    """Extract description and seller location from Vinted item HTML."""
    description = ""
    desc_match = re.search(r'\\"description\\":\\"((?:\\.|[^"\\])*)\\"', html_text)
    if desc_match:
        raw_escaped = desc_match.group(1)
        try:
            unescaped_once = json.loads(f'"{raw_escaped}"')
            description = unescaped_once.replace('\\"', '"').replace("\\n", "\n")
        except json.JSONDecodeError:
            description = raw_escaped.replace("\\n", "\n")

    if not description:
        og_match = re.search(
            r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"',
            html_text,
            re.IGNORECASE,
        )
        if og_match:
            description = html.unescape(og_match.group(1))

    location = "Not specified"
    loc_match = re.search(
        r'\\"key\\":\\"location\\",\\"text\\":\\"([^\\"]+)\\"',
        html_text,
    )
    if loc_match:
        location = loc_match.group(1).strip()

    return description.strip(), location


def _should_fetch_vinted_detail(
    title: str, price: float | None, query: str
) -> bool:
    """Skip expensive detail fetches when title/price alone already disqualifies item."""
    if price is None or not (MIN_PRICE <= price <= MAX_PRICE):
        return False
    if has_excluded_keywords(title):
        return False
    if (
        _16GB_RE.search(title)
        and not _32GB_RE.search(title)
        and not (
            is_expandable_model(query, title)
            and price <= EXPANDABLE_16GB_MAX_PRICE
        )
    ):
        return False
    return True


def _vinted_matches_query(title: str, item_box_label: str, query: str) -> bool:
    """Verify Vinted item title/metadata matches the queried laptop model."""
    normalized_text = f"{title} {item_box_label}".lower().replace("s14", "s 14")
    normalized_query = query.lower().replace("s14", "s 14")
    tokens = [tok for tok in normalized_query.split() if tok != "amd"]
    return all(tok in normalized_text for tok in tokens)


def _vinted_priority_key(candidate: tuple[str, dict[str, Any]]) -> int:
    """Sort titles mentioning 32GB (or expandable 16GB <= 700€) ahead of others."""
    query, item = candidate
    title = str(item.get("title") or "")
    price = parse_price(item.get("price"))
    if _32GB_RE.search(title):
        return 0
    if (
        price is not None
        and price <= EXPANDABLE_16GB_MAX_PRICE
        and is_expandable_model(query, title)
        and _16GB_RE.search(title)
    ):
        return 0
    return 1


def fetch_vinted_listings(seen_ids: set[str]) -> tuple[list[Listing], set[str]]:
    """Query Vinted.it via curl_cffi with prioritized round-robin detail cap."""
    session = curl_requests.Session(impersonate="chrome")

    home_resp = session.get(VINTED_HOME_URL, timeout=20)
    if home_resp.status_code in (403, 429):
        raise PlatformBlockedError("Vinted.it", home_resp.status_code)
    home_resp.raise_for_status()

    api_headers = {
        "Accept": "application/json, text/plain, */*",
        "Platform": "web",
        "Locale": "it-IT",
        "x-next-app": "marketplace-web",
        "Referer": "https://www.vinted.it/catalog",
    }

    catalog_url = VINTED_CATALOG_URL
    candidates_by_query: list[list[tuple[str, dict[str, Any]]]] = []
    queued_ids: set[str] = set()

    # Phase 1: lightweight JSON catalog scan across all queries
    for idx, query in enumerate(QUERIES):
        if idx > 0:
            random_pause()

        params = {
            "page": 1,
            "per_page": 15,
            "search_text": query,
            "price_from": int(MIN_PRICE),
            "price_to": int(MAX_PRICE),
            "currency": "EUR",
            "order": "newest_first",
        }
        resp = session.get(catalog_url, params=params, headers=api_headers, timeout=20)
        if resp.status_code == 404 and catalog_url == VINTED_CATALOG_URL:
            catalog_url = VINTED_CATALOG_FALLBACK_URL
            resp = session.get(
                catalog_url, params=params, headers=api_headers, timeout=20
            )

        if resp.status_code in (403, 429):
            print(
                f"[Vinted.it] Catalog rate-limit HTTP {resp.status_code} on '{query}': "
                "stopping further catalog queries for this run.",
                file=sys.stderr,
                flush=True,
            )
            break
        resp.raise_for_status()

        items = resp.json().get("items") or []
        print(f"[Vinted.it] '{query}': {len(items)} listings fetched", flush=True)

        query_candidates: list[tuple[str, dict[str, Any]]] = []
        for item in items:
            item_id = item.get("id")
            if not item_id:
                continue
            unique_id = f"vinted:{item_id}"
            if unique_id in seen_ids or unique_id in queued_ids:
                continue

            title = str(item.get("title") or "").strip()
            price = parse_price(item.get("price"))
            box_label = str(
                (item.get("item_box") or {}).get("accessibility_label") or ""
            )
            if not _vinted_matches_query(title, box_label, query):
                continue
            if not _should_fetch_vinted_detail(title, price, query):
                continue

            queued_ids.add(unique_id)
            query_candidates.append((query, item))

        if query_candidates:
            candidates_by_query.append(query_candidates)

    # Phase 2: interleave 1 per query (round-robin) and prioritize RAM hits in title
    interleaved: list[tuple[str, dict[str, Any]]] = []
    max_len = max((len(q_list) for q_list in candidates_by_query), default=0)
    for pos in range(max_len):
        for q_list in candidates_by_query:
            if pos < len(q_list):
                interleaved.append(q_list[pos])

    interleaved.sort(key=_vinted_priority_key)
    detail_queue = interleaved[:MAX_VINTED_DETAIL_FETCHES_PER_RUN]
    if interleaved:
        print(
            f"[Vinted.it] New candidates: {len(interleaved)}, "
            f"details to inspect this run: {len(detail_queue)}",
            flush=True,
        )

    results: list[Listing] = []
    inspected_rejected_ids: set[str] = set()
    fetches_done = 0

    for query, item in detail_queue:
        item_id = item["id"]
        unique_id = f"vinted:{item_id}"
        title = str(item.get("title") or "").strip()
        price = parse_price(item.get("price"))

        random_pause(1.8, 3.0)
        detail_url = VINTED_ITEM_URL.format(item_id=item_id)
        detail_resp = session.get(detail_url, timeout=20)
        if detail_resp.status_code in (403, 429):
            print(
                f"[Vinted.it] Rate-limit HTTP {detail_resp.status_code} after "
                f"{fetches_done} details: stopping further detail fetches, "
                "keeping results collected so far.",
                file=sys.stderr,
                flush=True,
            )
            break
        fetches_done += 1
        if detail_resp.status_code != 200:
            continue

        description, location = _extract_vinted_item_details(detail_resp.text)
        raw_url = str(item.get("url") or f"/items/{item_id}")
        full_url = (
            raw_url
            if raw_url.startswith("http")
            else f"https://www.vinted.it{raw_url}"
        )

        listing = Listing(
            unique_id=unique_id,
            platform="Vinted.it",
            query=query,
            title=title,
            description=description,
            price=price,
            location=location,
            url=full_url,
        )
        if passes_filters(listing):
            results.append(listing)
        else:
            inspected_rejected_ids.add(unique_id)

    return results, inspected_rejected_ids


def fetch_backmarket_listings(seen_ids: set[str]) -> list[Listing]:
    """Query BackMarket.it refurbished catalog via curl_cffi SSR search pages."""
    session = curl_requests.Session(impersonate="chrome")
    headers = {
        "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
        "Referer": "https://www.backmarket.it/it-it",
    }
    home_resp = session.get("https://www.backmarket.it/it-it", headers=headers, timeout=20)
    if home_resp.status_code in (403, 429):
        raise PlatformBlockedError("BackMarket.it", home_resp.status_code)
    home_resp.raise_for_status()
    random_pause(1.5, 2.5)

    results: list[Listing] = []
    local_seen: set[str] = set()

    for idx, query in enumerate(QUERIES):
        if idx > 0:
            random_pause(2.0, 3.5)

        resp = session.get(
            BACKMARKET_SEARCH_URL,
            params={"q": query},
            headers=headers,
            timeout=20,
        )
        if resp.status_code in (403, 429):
            print(
                f"[BackMarket.it] Rate-limit/block HTTP {resp.status_code} on '{query}': "
                "stopping further BackMarket queries, keeping results collected so far.",
                file=sys.stderr,
                flush=True,
            )
            break
        resp.raise_for_status()

        cards = resp.text.split('data-spec="product-info"')[1:]
        print(f"[BackMarket.it] '{query}': {len(cards)} listings fetched", flush=True)

        for card in cards:
            link_match = re.search(r'href="(/it-it/p/[^"]+)"', card)
            title_match = re.search(r'data-test="product-title"[^>]*>([^<]+)<', card)
            price_match = re.search(
                r'data-qa="productCardPrice".*?<span class="heading-2"[^>]*>(.*?)</span>\s*</p>',
                card,
                re.DOTALL,
            )
            if not (link_match and title_match and price_match):
                continue

            clean_path = link_match.group(1).split("?", 1)[0]
            parts = [p for p in clean_path.split("/") if p]
            if len(parts) < 4:
                continue
            item_uuid = parts[-1]
            slug_text = parts[-2].replace("-", " ")
            unique_id = f"backmarket:{item_uuid}"
            if unique_id in seen_ids or unique_id in local_seen:
                continue

            title = html.unescape(title_match.group(1)).strip()
            price_text = re.sub(r"<[^>]+>", "", price_match.group(1)).strip()
            price = parse_price(price_text)
            if not _vinted_matches_query(title, slug_text, query):
                continue

            listing = Listing(
                unique_id=unique_id,
                platform="BackMarket.it",
                query=query,
                title=title,
                description=slug_text,
                price=price,
                location="Refurbished (BackMarket.it)",
                url=f"https://www.backmarket.it{clean_path}",
            )
            if passes_filters(listing):
                local_seen.add(unique_id)
                results.append(listing)

    return results


def format_price(price: float | None) -> str:
    """Format price in EUR without trailing .00 for whole numbers."""
    if price is None:
        return "N/A"
    return f"{int(price)}€" if price.is_integer() else f"{price:.2f}€"


def format_telegram_message(listing: Listing) -> str:
    """Build an HTML-formatted Telegram alert message."""
    combined = f"{listing.title}\n{listing.description}"
    warnings = detect_keyboard_warnings(combined)

    lines = []
    if warnings:
        joined = ", ".join(warnings)
        lines.append(f"⚠️ <b>KEYBOARD WARNING ({html.escape(joined)})</b> ⚠️")
        lines.append("")

    lines.extend(
        [
            f"💻 <b>New Ultrabook on {html.escape(listing.platform)}</b>",
            f"<b>Title:</b> {html.escape(listing.title)}",
            f"<b>Price:</b> {html.escape(format_price(listing.price))}",
            f"<b>Location:</b> {html.escape(listing.location)}",
            f"<b>Query:</b> {html.escape(listing.query)}",
            f"🔗 <a href=\"{html.escape(listing.url, quote=True)}\">Open listing</a>",
        ]
    )
    return "\n".join(lines)


def send_telegram_message(token: str, chat_id: str, message_html: str) -> None:
    """Send an HTML message via Telegram Bot API."""
    api_url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = requests.post(
        api_url,
        json={
            "chat_id": chat_id,
            "text": message_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
        timeout=15,
    )
    resp.raise_for_status()


def load_seen_ids(path: Path = SEEN_FILE) -> set[str]:
    """Load previously notified listing IDs from seen.json."""
    if not path.exists():
        return set()
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return set()
    data = json.loads(content)
    return {str(item) for item in data} if isinstance(data, list) else set()


def save_seen_ids(seen_ids: set[str], path: Path = SEEN_FILE) -> None:
    """Persist notified listing IDs to seen.json."""
    path.write_text(
        json.dumps(sorted(seen_ids), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def run_monitor(dry_run: bool = False) -> int:
    """Run one monitoring pass across Subito.it and Vinted.it."""
    configure_stdout()
    load_dotenv(BASE_DIR / ".env")

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if not dry_run and (not token or not chat_id):
        print(
            "Error: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set "
            "(or pass --dry-run).",
            file=sys.stderr,
            flush=True,
        )
        return 1

    seen_ids = load_seen_ids()
    print(
        f"Starting monitor (dry_run={dry_run}). Previously seen listings: {len(seen_ids)}",
        flush=True,
    )

    matched_listings: list[Listing] = []
    rejected_to_persist: set[str] = set()

    try:
        subito_matches = fetch_subito_listings(seen_ids)
        print(f"[Subito.it] Matching listings found: {len(subito_matches)}", flush=True)
        matched_listings.extend(subito_matches)
    except PlatformBlockedError as exc:
        print(
            f"[Subito.it] Blocked/rate-limited HTTP {exc.status_code}: "
            "skipping platform for this run.",
            file=sys.stderr,
            flush=True,
        )
    except Exception as exc:
        print(
            f"[Subito.it] Unexpected error ({type(exc).__name__}: {exc}). "
            "Continuing with other sources.",
            file=sys.stderr,
            flush=True,
        )

    try:
        vinted_matches, vinted_rejected = fetch_vinted_listings(seen_ids)
        print(f"[Vinted.it] Matching listings found: {len(vinted_matches)}", flush=True)
        matched_listings.extend(vinted_matches)
        rejected_to_persist.update(vinted_rejected)
    except PlatformBlockedError as exc:
        print(
            f"[Vinted.it] Blocked/rate-limited HTTP {exc.status_code}: "
            "skipping platform for this run.",
            file=sys.stderr,
            flush=True,
        )
    except Exception as exc:
        print(
            f"[Vinted.it] Unexpected error ({type(exc).__name__}: {exc}). "
            "Continuing with other sources.",
            file=sys.stderr,
            flush=True,
        )

    try:
        backmarket_matches = fetch_backmarket_listings(seen_ids)
        print(
            f"[BackMarket.it] Matching listings found: {len(backmarket_matches)}",
            flush=True,
        )
        matched_listings.extend(backmarket_matches)
    except PlatformBlockedError as exc:
        print(
            f"[BackMarket.it] Blocked/rate-limited HTTP {exc.status_code}: "
            "skipping platform for this run.",
            file=sys.stderr,
            flush=True,
        )
    except Exception as exc:
        print(
            f"[BackMarket.it] Unexpected error ({type(exc).__name__}: {exc}). "
            "Continuing with other sources.",
            file=sys.stderr,
            flush=True,
        )

    if not dry_run and rejected_to_persist:
        seen_ids.update(rejected_to_persist)
        save_seen_ids(seen_ids)
        print(
            f"[seen.json] Recorded {len(rejected_to_persist)} rejected Vinted "
            "listings to skip on future runs.",
            flush=True,
        )

    if not matched_listings:
        print("No new matching listings found.", flush=True)
        return 0

    for listing in matched_listings:
        fingerprint = build_listing_fingerprint(listing)
        if listing.unique_id in seen_ids or fingerprint in seen_ids:
            continue

        warnings = detect_keyboard_warnings(f"{listing.title}\n{listing.description}")
        warn_tag = f" [⚠️ KEYBOARD: {', '.join(warnings)}]" if warnings else ""

        if dry_run:
            print(
                f"[DRY-RUN] {listing.platform} | {format_price(listing.price)} | "
                f"{listing.title} | {listing.location}{warn_tag} -> {listing.url}",
                flush=True,
            )
            continue

        msg = format_telegram_message(listing)
        try:
            send_telegram_message(token, chat_id, msg)
            seen_ids.add(listing.unique_id)
            seen_ids.add(fingerprint)
            save_seen_ids(seen_ids)
            print(
                f"[TELEGRAM OK] Sent {listing.unique_id}: {listing.title}",
                flush=True,
            )
        except Exception as exc:
            print(
                f"[TELEGRAM ERROR] Failed to send {listing.unique_id}: {exc}",
                file=sys.stderr,
                flush=True,
            )

    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description='Monitor used & refurbished 14" ultrabook listings on Subito.it, Vinted.it, and BackMarket.it'
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run searches and print matches without sending Telegram alerts",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    raise SystemExit(run_monitor(dry_run=args.dry_run))
