import asyncio

import httpx

from app.schemas import DiscoveryRequest
from app.services.catalog import CatalogDiscovery


def test_music_genre_is_metadata_not_artist_name_and_lookup_is_cached():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"results": [
            {"trackId": 1, "trackName": "Rock song", "artistName": "Jazz artist", "primaryGenreName": "Rock", "trackViewUrl": "https://music.apple.com/ru/album/1"},
            {"trackId": 2, "trackName": "Jazz song", "artistName": "Artist", "primaryGenreName": "Jazz", "trackViewUrl": "https://music.apple.com/ru/album/2"}]})
    async def run():
        provider = CatalogDiscovery(transport=httpx.MockTransport(handler))
        request = DiscoveryRequest(categories=["music"], themes=["jazz"])
        first = await provider.discover(request)
        second = await provider.discover(request)
        assert [r.id for r in first.items] == ["itunes:music:2"]
        assert first.status == "live" and second.status == "cached"
    asyncio.run(run())
    assert len(calls) == 1
    assert "text" not in calls[0].url.params and "emoji" not in calls[0].url.params


def test_provider_outage_is_explicit_and_does_not_break_analysis():
    def handler(request):
        return httpx.Response(503)
    async def run():
        provider = CatalogDiscovery(transport=httpx.MockTransport(handler))
        result = await provider.discover(DiscoveryRequest(categories=["book"], themes=["space"]))
        assert result.status == "unavailable" and result.items == []
    asyncio.run(run())


def test_books_keep_real_ids_links_and_authors():
    items = CatalogDiscovery.books({"docs": [{"key": "/works/OL123W", "title": "A book", "author_name": ["An author"], "subject": ["Science fiction"]}]})
    assert items[0].id == "openlibrary:OL123W"
    assert items[0].external_url == "https://openlibrary.org/works/OL123W"
    assert items[0].title == "A book — An author"


def test_untrusted_provider_urls_are_not_exposed():
    assert CatalogDiscovery.itunes({"results": [{"trackId": 3, "trackName": "Bad", "trackViewUrl": "javascript:bad"}]}, "movie") == []
