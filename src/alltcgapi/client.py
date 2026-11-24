"""The client of alltcgapi.com, sync and async.

from alltcgapi import AllTcgApi

client = AllTcgApi()  # reads ALLTCG_API_KEY from the environment

page = client.cards.list(game="yugioh", number="MAMS-EN001")
print(page.data[0]["name"])

for card in client.sets.cards("OP01"):
    print(card["number"], card["name"])
"""

from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import cast

import httpx

from ._http import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT,
    AsyncHttpClient,
    CacheMode,
    HttpClient,
    ResponseInfo,
)
from .resources import (
    AsyncCardsResource,
    AsyncGamesResource,
    AsyncPricesResource,
    AsyncReferenceResource,
    AsyncSealedResource,
    AsyncSetsResource,
    CardsResource,
    GamesResource,
    PricesResource,
    ReferenceResource,
    SealedResource,
    SetsResource,
)
from .types import CatalogStatus, Health, Plan


class AllTcgApi:
    """Synchronous client. Use it as a context manager to release the connection pool, or call ``close()``."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        cache: CacheMode = "none",
        user_agent: str | None = None,
        on_response: Callable[[ResponseInfo], None] | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """
        :param api_key: the key; when omitted, ``ALLTCG_API_KEY`` from the environment.
        :param timeout: seconds per attempt, not per operation.
        :param max_retries: REPEATED attempts beyond the first. 0 disables retrying.
        :param cache: ``"etag"`` remembers ETags and sends ``If-None-Match``: a 304 has no body and
            costs no credits. The cache is in memory and per instance, on purpose.
        :param on_response: called for every response received, errors included: the place for a
            credit counter.
        :param transport: an ``httpx`` transport, for tests or environments that wrap the network.
        """
        self._http = HttpClient(
            api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            cache=cache,
            user_agent=user_agent,
            on_response=on_response,
            transport=transport,
        )
        self.games = GamesResource(self._http)
        self.sets = SetsResource(self._http)
        self.cards = CardsResource(self._http)
        self.sealed = SealedResource(self._http)
        self.prices = PricesResource(self._http)
        self.reference = ReferenceResource(self._http)

    @property
    def last_response(self) -> ResponseInfo | None:
        """The headers of the last response: credits, quota left, rate limit. With concurrent requests it
        is the last one to arrive: to count them all use ``on_response``."""
        return self._http.last_response

    def plans(self) -> list[Plan]:
        """The price list (``/v1/billing/plans``). Public: no key, no credits."""
        return cast("list[Plan]", self._http.get("/v1/billing/plans")["data"])

    def status(self) -> CatalogStatus:
        """When the last refresh finished, per lane. Public."""
        return cast(CatalogStatus, self._http.get("/v1/status")["data"])

    def health(self) -> Health:
        """Process alive and database reachable. Public. A degraded service answers 503, which becomes
        ``ServerError`` after the retries."""
        return cast(Health, self._http.get("/v1/health"))

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> AllTcgApi:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()


class AsyncAllTcgApi:
    """Asynchronous client over ``httpx.AsyncClient``. Same methods, ``await`` them; list methods return an
    ``AsyncPage`` to ``async for`` over."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        cache: CacheMode = "none",
        user_agent: str | None = None,
        on_response: Callable[[ResponseInfo], None] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = AsyncHttpClient(
            api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
            cache=cache,
            user_agent=user_agent,
            on_response=on_response,
            transport=transport,
        )
        self.games = AsyncGamesResource(self._http)
        self.sets = AsyncSetsResource(self._http)
        self.cards = AsyncCardsResource(self._http)
        self.sealed = AsyncSealedResource(self._http)
        self.prices = AsyncPricesResource(self._http)
        self.reference = AsyncReferenceResource(self._http)

    @property
    def last_response(self) -> ResponseInfo | None:
        return self._http.last_response

    async def plans(self) -> list[Plan]:
        return cast("list[Plan]", (await self._http.get("/v1/billing/plans"))["data"])

    async def status(self) -> CatalogStatus:
        return cast(CatalogStatus, (await self._http.get("/v1/status"))["data"])

    async def health(self) -> Health:
        return cast(Health, await self._http.get("/v1/health"))

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> AsyncAllTcgApi:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.aclose()
