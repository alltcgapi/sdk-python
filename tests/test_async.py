"""The async client shares the transport rules with the sync one; these tests check the parts that are
written twice: the request loop, the page walk, the reference lock, the batch and the history of the
prices, and every route."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from alltcgapi import (
    DEFAULT_BASE_URL,
    GAME_IDS,
    MAX_CURRENT_IDS,
    ApiTimeoutError,
    CurrentPrices,
    PermissionDeniedError,
    QuotaExceededError,
    ServerError,
    TrialExpiredError,
)

from .conftest import Recorder, fixture_doc, make_async_client, ok


async def test_retry_policy_async(no_sleep: list[float]) -> None:
    handler = Recorder("429-rate-limited", "games")
    async with make_async_client(handler, max_retries=2) as client:
        assert len(await client.games.list()) == len(GAME_IDS)
    assert len(handler.requests) == 2
    assert no_sleep == [1.0]

    handler = Recorder("502-html")
    with pytest.raises(ServerError):
        await make_async_client(handler, max_retries=2).games.list()
    assert len(handler.requests) == 3

    handler = Recorder("429-quota-exceeded")
    with pytest.raises(QuotaExceededError):
        await make_async_client(handler, max_retries=2).games.list()
    assert len(handler.requests) == 1


async def test_trial_expired_not_retried_async(no_sleep: list[float]) -> None:
    handler = Recorder("403-trial-expired")
    with pytest.raises(TrialExpiredError) as info:
        await make_async_client(handler, max_retries=5).prices.sealed("c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15")
    assert isinstance(info.value, PermissionDeniedError)
    assert len(handler.requests) == 1
    assert no_sleep == []


async def test_pagination_follows_links_next_async() -> None:
    walk = Recorder("set-cards-page-1", "set-cards-page-2")
    page = await make_async_client(walk).sets.cards("OP01", limit=2)
    numbers = [card["number"] async for card in page]
    assert numbers == ["OP01-001", "OP01-002", "OP01-003"]
    assert walk.urls[1] == fixture_doc("set-cards-page-1")["body"]["links"]["next"]

    walk = Recorder("set-cards-page-1", "set-cards-page-2")
    page = await make_async_client(walk).sets.cards("OP01", limit=2)
    assert len(await page.to_list(max=2)) == 2
    assert len(walk.requests) == 1


async def test_reference_single_request_async() -> None:
    handler = Recorder("reference")
    client = make_async_client(handler)
    regions, locales = await asyncio.gather(client.reference.regions(), client.reference.locales())
    assert regions == ["WEST", "EAST"]
    assert "ja" in locales
    assert await client.reference.values("nope") == []
    assert len(handler.requests) == 1


async def test_envelope_unwrap_async() -> None:
    card = await make_async_client(Recorder("card-op01-001")).cards.get("7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94")
    assert card["number"] == "OP01-001"
    quotes = await make_async_client(Recorder("prices-card")).prices.card("x")
    assert quotes[0]["price"] == {"amount": 0.35, "currency": "EUR"}
    assert (await make_async_client(Recorder("plans")).plans())[1]["code"] == "DEVELOPER"
    assert (await make_async_client(Recorder("health")).health())["status"] == "ok"


async def test_prices_current_batch_async() -> None:
    zoro = "7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94"
    box = "c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15"
    missing = "00000000-0000-4000-8000-000000000000"

    handler = Recorder("prices-current")
    result = await make_async_client(handler).prices.current([zoro, box, missing], language="en", variant="MARKET")
    assert handler.urls == [
        f"{DEFAULT_BASE_URL}/v1/prices/current?ids={zoro}%2C{box}%2C{missing}&language=en&variant=MARKET",
    ]
    assert result["meta"] == {"requested": 3, "found": 2}
    assert [(item["id"], item["kind"]) for item in result["data"]] == [(zoro, "card"), (box, "sealed")]

    idle = Recorder()
    nothing: CurrentPrices = {"data": [], "meta": {"requested": 0, "found": 0}}
    assert await make_async_client(idle).prices.current([]) == nothing
    with pytest.raises(ValueError, match=f"at most {MAX_CURRENT_IDS} ids"):
        await make_async_client(idle).prices.current([zoro] * (MAX_CURRENT_IDS + 1))
    assert idle.requests == []


async def test_prices_history_async() -> None:
    zoro = "7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94"
    box = "c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15"

    handler = Recorder("prices-history-card", "prices-history-sealed")
    client = make_async_client(handler)
    card = await client.prices.card_history(zoro, source="TCGPLAYER", language="en")
    sealed = await client.prices.sealed_history(box, from_="2026-09-01", to="2026-11-19", bucket="month")
    assert handler.urls == [
        f"{DEFAULT_BASE_URL}/v1/cards/{zoro}/prices/history?source=TCGPLAYER&language=en",
        f"{DEFAULT_BASE_URL}/v1/sealed/{box}/prices/history?from=2026-09-01&to=2026-11-19&bucket=month",
    ]
    meta = card["meta"]
    assert (meta["from"], meta["truncated"], meta["plan_window_days"]) == ("2026-11-12", True, 7)
    assert card["data"][0]["date"] == "2026-11-16"
    assert sealed["meta"]["plan_window_days"] is None
    assert [point["price"]["amount"] for point in sealed["data"]] == [271.5, 280.0, 289.0]


async def test_route_table_async() -> None:
    ident = "ID"
    handler = Recorder(ok({"data": [], "meta": {"limit": 50, "count": 0, "has_more": False}, "links": {"next": None}}))
    client = make_async_client(handler)
    await client.health()
    await client.status()
    await client.reference.all()
    await client.plans()
    await client.prices.sources()
    await client.prices.coverage()
    await client.games.list()
    await client.sets.list()
    await client.sets.get(ident)
    await client.sets.cards(ident)
    await client.cards.list()
    await client.cards.get(ident)
    await client.sealed.list()
    await client.sealed.get(ident)
    await client.prices.card(ident)
    await client.prices.sealed(ident)
    await client.prices.current([ident])
    await client.prices.card_history(ident)
    await client.prices.sealed_history(ident)
    hit = [
        "GET " + "/".join("{id}" if seg == ident else seg for seg in r.url.path.split("/")) for r in handler.requests
    ]
    assert sorted(hit) == sorted(fixture_doc("routes"))
    assert str(handler.requests[0].url) == f"{DEFAULT_BASE_URL}/v1/health"


async def test_timeout_maps_to_timeout_error_async() -> None:
    def hang(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(ApiTimeoutError):
        await make_async_client(hang, timeout=0.01).games.list()
