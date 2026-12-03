"""Low-volume, cached user-triggered metadata lookup. Never sends text or audio to providers."""
import asyncio
import re
import time
from collections import OrderedDict, deque
from urllib.parse import urlparse

import httpx

from app.schemas import CatalogItem, DiscoveryResponse

GENRES = {"comedy": ("comedy", "комедия"), "science-fiction": ("science fiction", "sci-fi", "фантаст"),
          "fantasy": ("fantasy", "фэнтези"), "jazz": ("jazz", "джаз"), "rock": ("rock", "рок"),
          "classical": ("classical", "классичес"), "ambient": ("ambient", "эмбиент"),
          "animation": ("animation", "анимац", "мульт"), "adventure": ("adventure", "приключен"),
          "family": ("family", "семейн"), "science": ("science", "наук"), "nature": ("nature", "природ"),
          "relax": ("relax", "meditation", "easy listening"), "space": ("space", "космос")}
QUERY = {"science-fiction": "science fiction", "spider-man": "spider man", "reading": "fiction",
         "relax": "relaxing", "walking": "nature", "music": "music"}


def metadata_profile(category, description):
    text = description.casefold()
    tags = [tag for tag, aliases in GENRES.items() if any(alias in text for alias in aliases)]
    if category == "book":
        tags.append("reading")
    elif category == "music":
        tags.append("music")
    if "relax" in tags or "classical" in tags or "ambient" in tags:
        return sorted(set(tags)), ["sad", "angry", "neutral"], .25
    if "comedy" in tags or "rock" in tags:
        return sorted(set(tags)), ["happy", "neutral"], .7
    return sorted(set(tags)), ["happy", "neutral"], .5


class CatalogDiscovery:
    def __init__(self, *, country="RU", transport=None):
        self.country = country
        self.transport = transport
        self.cache = OrderedDict()
        self.calls = {"itunes": deque(), "openlibrary": deque()}

    async def lookup(self, category, query):
        key = (category, query)
        now = time.monotonic()
        cached = self.cache.get(key)
        if cached and now - cached[0] < 900:
            self.cache.move_to_end(key)
            return cached[1], "cached"
        provider = "openlibrary" if category == "book" else "itunes"
        window, limit = (1., 1) if provider == "openlibrary" else (60., 18)
        calls = self.calls[provider]
        while calls and now - calls[0] >= window:
            calls.popleft()
        if len(calls) >= limit:
            return (cached[1], "cached") if cached else ([], "unavailable")
        calls.append(now)
        try:
            async with httpx.AsyncClient(timeout=6, transport=self.transport,
                headers={"User-Agent": "ContextIQ/1.0 (+https://github.com/Shapka11/ContextIQ)"}) as client:
                if category == "book":
                    response = await client.get("https://openlibrary.org/search.json", params={
                        "q": query, "lang": "ru", "limit": 12, "fields": "key,title,author_name,subject"})
                    response.raise_for_status()
                    items = self.books(response.json())
                else:
                    response = await client.get("https://itunes.apple.com/search", params={
                        "term": query, "country": "US" if category == "movie" else self.country, "entity": "movie" if category == "movie" else "song",
                        "explicit": "No", "limit": 12})
                    response.raise_for_status()
                    items = self.itunes(response.json(), category)
            self.cache[key] = (now, items)
            canonical = next((tag for tag in GENRES if QUERY.get(tag, tag) == query), None)
            if canonical and category == "music":
                # Artist names such as "Animal ДжаZ" are not evidence that a track's genre is Jazz.
                items = [item for item in items if canonical in item.tags]
                self.cache[key] = (now, items)
            self.cache.move_to_end(key)
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
            return items, "live"
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return (cached[1], "cached") if cached else ([], "unavailable")

    @staticmethod
    def books(payload):
        items = []
        for row in payload.get("docs", [])[:12]:
            key = str(row.get("key", ""))
            if not key.startswith("/"):
                key = "/works/" + key
            if not re.fullmatch(r"/works/OL\d+W", key) or not row.get("title"):
                continue
            tags, moods, energy = metadata_profile("book", " ".join(str(x) for x in row.get("subject", [])))
            title = str(row["title"])
            authors = row.get("author_name", [])
            if authors:
                title += " — " + ", ".join(str(v) for v in authors[:2])
            items.append(CatalogItem(id="openlibrary:" + key.rsplit("/", 1)[-1], title=title[:300], category="book",
                                     tags=tags, moods=moods, energy=energy, external_url="https://openlibrary.org" + key))
        return items

    @staticmethod
    def itunes(payload, category):
        items = []
        for row in payload.get("results", [])[:12]:
            identifier, title, url = str(row.get("trackId", "")), row.get("trackName"), row.get("trackViewUrl", "")
            parsed = urlparse(url)
            if not identifier.isdigit() or not title or parsed.scheme != "https" or not (
                parsed.hostname and (parsed.hostname == "apple.com" or parsed.hostname.endswith(".apple.com"))):
                continue
            tags, moods, energy = metadata_profile(category, str(row.get("primaryGenreName", "")))
            if category == "music" and row.get("artistName"):
                title = str(row["artistName"]) + " — " + str(title)
            items.append(CatalogItem(id=f"itunes:{category}:{identifier}", title=str(title)[:300], category=category,
                                     tags=tags, moods=moods, energy=energy, external_url=url[:2048]))
        return items

    async def discover(self, request):
        operations = []
        for category in dict.fromkeys(request.categories):
            if category == "activity":
                continue
            # Prefer a category-relevant canonical topic, never a complete personal check-in.
            valid = {"music": {"jazz", "rock", "classical", "ambient", "relax"},
                     "movie": {"comedy", "science-fiction", "fantasy", "animation", "adventure", "family", "spider-man"},
                     "book": {"fantasy", "science-fiction", "science", "space", "nature", "comedy", "spider-man"}}[category]
            topic = next((t for t in request.themes if t in valid), None)
            query = QUERY.get(topic, topic) if topic else {"music": "jazz", "movie": "comedy", "book": "fiction"}[category]
            operations.append(self.lookup(category, query))
        results = await asyncio.gather(*operations)
        items = {item.id: item for part, _ in results for item in part}
        statuses = [status for _, status in results]
        status = "unavailable" if not items else "partial" if "unavailable" in statuses else "cached" if all(s == "cached" for s in statuses) else "live"
        return DiscoveryResponse(items=list(items.values()), status=status)
