"""The resources, mirroring the paths (``client.cards.get``, ``client.sets.cards``) so that going from
the documentation to the code needs no conversion table.

Every method exists twice, sync and async, over the same parameter builders: the builders decide what
travels on the wire, the two variants only decide whether to ``await`` it. Methods that read one object
or one array drop the ``data`` envelope and return it; list methods return a ``Page``; ``prices.current``
and the two price histories return the body whole, because their ``meta`` is part of the answer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any, Literal, cast

from ._http import AsyncHttpClient, HttpClient
from ._http import path_segment as _p
from ._page import AsyncPage, Page
from .types import (
    Card,
    CardSet,
    CurrentPrices,
    Game,
    PriceCoverage,
    PriceHistory,
    PriceSource,
    Quote,
    Reference,
    Region,
    SealedProduct,
)

#: How many ids ``prices.current`` accepts in one call: the ceiling of the API.
MAX_CURRENT_IDS = 25

# ── parameter builders (shared by the sync and the async resources) ─────────


def _drop_none(**params: object) -> dict[str, object]:
    return {key: value for key, value in params.items() if value is not None}


def _page_params(limit: int | None, cursor: str | None, **filters: object) -> dict[str, object]:
    return _drop_none(**filters, limit=limit, cursor=cursor)


def _price_params(source: str | None, language: str | None, variant: str | None) -> dict[str, object]:
    return _drop_none(source=source, language=language, variant=variant)


def _current_params(
    ids: Sequence[str], source: str | None, language: str | None, variant: str | None
) -> dict[str, object] | None:
    """The query of ``prices.current``: the ids joined by commas in ONE key, because a repeated key is
    a 400. ``None`` when there is nothing to ask; too many ids raise here, before any request."""
    if len(ids) == 0:
        return None
    if len(ids) > MAX_CURRENT_IDS:
        raise ValueError(
            f"prices.current() accepts at most {MAX_CURRENT_IDS} ids, received {len(ids)}. Chunk the list."
        )
    return {"ids": ",".join(ids), **_price_params(source, language, variant)}


def _no_current_prices() -> CurrentPrices:
    # With no ids there is nothing to ask: the API would answer 400.
    return {"data": [], "meta": {"requested": 0, "found": 0}}


def _history_params(
    from_: str | None,
    to: str | None,
    bucket: Literal["day", "week", "month"] | None,
    source: str | None,
    language: str | None,
    variant: str | None,
) -> dict[str, object]:
    # ``from`` is a Python keyword: the methods take ``from_``, the wire gets ``from``.
    return _drop_none(**{"from": from_}, to=to, bucket=bucket, source=source, language=language, variant=variant)


def _data(body: Any) -> Any:
    return body["data"]


# ── sync ────────────────────────────────────────────────────────────────────


class GamesResource:
    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def list(self) -> list[Game]:
        """The games with their counts. ``id`` is the value of ``game=`` everywhere. 1 credit."""
        return cast("list[Game]", _data(self._http.get("/v1/games")))


class SetsResource:
    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def list(
        self,
        *,
        game: str | None = None,
        region: Region | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page[CardSet]:
        """Sets, newest first. ``region`` tells the Western line (``WEST``) from the Asian one (``EAST``).
        1 credit."""
        return Page(self._http, self._http.get("/v1/sets", _page_params(limit, cursor, game=game, region=region)))

    def get(self, id_or_code: str) -> CardSet:
        """One set by uuid or by code (``OP01``, ``YGO-MAMS``), with its names per language. 1 credit."""
        return cast(CardSet, _data(self._http.get(f"/v1/sets/{_p(id_or_code)}")))

    def cards(
        self,
        id_or_code: str,
        *,
        name: str | None = None,
        number: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page[Card]:
        """The cards of a set, in collector-number order. 1 credit per 50 rows requested."""
        params = _page_params(limit, cursor, name=name, number=number)
        return Page(self._http, self._http.get(f"/v1/sets/{_p(id_or_code)}/cards", params))


class CardsResource:
    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def list(
        self,
        *,
        game: str | None = None,
        set: str | None = None,  # noqa: A002 - the API parameter is called `set`
        name: str | None = None,
        number: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page[Card]:
        """Cards across the catalogue. ``number`` is exact, as printed (``MAMS-EN001``); ``name`` is a
        prefix. 1 credit per 50 rows requested."""
        params = _page_params(limit, cursor, game=game, set=set, name=name, number=number)
        return Page(self._http, self._http.get("/v1/cards", params))

    def get(self, id: str) -> Card:  # noqa: A002
        """One card by id, with its names per language. 1 credit."""
        return cast(Card, _data(self._http.get(f"/v1/cards/{_p(id)}")))


class SealedResource:
    """Sealed products: booster boxes, starter decks, collections."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def list(
        self,
        *,
        game: str | None = None,
        set: str | None = None,  # noqa: A002
        kind: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> Page[SealedProduct]:
        """1 credit per 50 rows requested."""
        params = _page_params(limit, cursor, game=game, set=set, kind=kind)
        return Page(self._http, self._http.get("/v1/sealed", params))

    def get(self, id: str) -> SealedProduct:  # noqa: A002
        """1 credit."""
        return cast(SealedProduct, _data(self._http.get(f"/v1/sealed/{_p(id)}")))


class PricesResource:
    """Current quotes and their history. Each row says where it comes from (``source``), what it measures
    (``variant``) and which day it is of (``as_of``, ``date``); amount and currency always travel together,
    and the client returns the amount as received."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def card(
        self,
        id: str,  # noqa: A002
        *,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> list[Quote]:
        """The current quotes of a card. 2 credits. A card with no quote is an empty list, not a 404."""
        params = _price_params(source, language, variant)
        return cast("list[Quote]", _data(self._http.get(f"/v1/cards/{_p(id)}/prices", params)))

    def sealed(
        self,
        id: str,  # noqa: A002
        *,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> list[Quote]:
        """The current quotes of a sealed product. 2 credits."""
        params = _price_params(source, language, variant)
        return cast("list[Quote]", _data(self._http.get(f"/v1/sealed/{_p(id)}/prices", params)))

    def current(
        self,
        ids: Sequence[str],
        *,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> CurrentPrices:
        """The current quotes of several items in one call, cards and sealed products together: 4 credits
        whatever the number of ids, up to ``MAX_CURRENT_IDS``. An id the API does not know is missing from
        ``data`` without failing the others: ``meta["requested"]`` and ``meta["found"]`` say how many are
        missing. An empty list makes no request; more than ``MAX_CURRENT_IDS`` ids raise ``ValueError``
        before any request."""
        params = _current_params(ids, source, language, variant)
        if params is None:
            return _no_current_prices()
        return cast(CurrentPrices, self._http.get("/v1/prices/current", params))

    def card_history(
        self,
        id: str,  # noqa: A002
        *,
        from_: str | None = None,
        to: str | None = None,
        bucket: Literal["day", "week", "month"] | None = None,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> PriceHistory:
        """The history of a card: one point per series per day, or per week or month with ``bucket``
        (weeks and months carry the median of their days). 5 credits. ``from_`` and ``to`` are days,
        ``YYYY-MM-DD`` in UTC; without them it is the last 90 days. Beyond the days the plan reads the
        answer is not an error: it comes back shorter, and ``meta["truncated"]`` says so."""
        params = _history_params(from_, to, bucket, source, language, variant)
        return cast(PriceHistory, self._http.get(f"/v1/cards/{_p(id)}/prices/history", params))

    def sealed_history(
        self,
        id: str,  # noqa: A002
        *,
        from_: str | None = None,
        to: str | None = None,
        bucket: Literal["day", "week", "month"] | None = None,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> PriceHistory:
        """The history of a sealed product, with the same rules as ``card_history``. 5 credits."""
        params = _history_params(from_, to, bucket, source, language, variant)
        return cast(PriceHistory, self._http.get(f"/v1/sealed/{_p(id)}/prices/history", params))

    def sources(self) -> list[PriceSource]:
        """The price sources the API serves, with the delay of each. Public."""
        return cast("list[PriceSource]", _data(self._http.get("/v1/prices/sources")))

    def coverage(self) -> list[PriceCoverage]:
        """Per game and source, how many items have a quote. Public."""
        return cast("list[PriceCoverage]", _data(self._http.get("/v1/prices/coverage")))


class ReferenceResource:
    """The closed vocabularies, to fill the filters of a UI without guessing strings. One request per
    client instance, whichever method is called and however often: the answer is the same for everyone."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http
        self._cache: Reference | None = None

    def all(self) -> Reference:
        """Every vocabulary at once. Public. An error is not remembered: the next call retries."""
        if self._cache is None:
            self._cache = cast(Reference, _data(self._http.get("/v1/reference")))
        return self._cache

    def values(self, key: str) -> list[str]:
        """One vocabulary by name; an unknown one is an empty list."""
        return list(self.all().get(key, []))

    def regions(self) -> list[str]:
        return self.values("regions")

    def locales(self) -> list[str]:
        return self.values("locales")

    def currencies(self) -> list[str]:
        return self.values("currencies")


# ── async ───────────────────────────────────────────────────────────────────


class AsyncGamesResource:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def list(self) -> list[Game]:
        return cast("list[Game]", _data(await self._http.get("/v1/games")))


class AsyncSetsResource:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def list(
        self,
        *,
        game: str | None = None,
        region: Region | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> AsyncPage[CardSet]:
        params = _page_params(limit, cursor, game=game, region=region)
        return AsyncPage(self._http, await self._http.get("/v1/sets", params))

    async def get(self, id_or_code: str) -> CardSet:
        return cast(CardSet, _data(await self._http.get(f"/v1/sets/{_p(id_or_code)}")))

    async def cards(
        self,
        id_or_code: str,
        *,
        name: str | None = None,
        number: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> AsyncPage[Card]:
        params = _page_params(limit, cursor, name=name, number=number)
        return AsyncPage(self._http, await self._http.get(f"/v1/sets/{_p(id_or_code)}/cards", params))


class AsyncCardsResource:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def list(
        self,
        *,
        game: str | None = None,
        set: str | None = None,  # noqa: A002
        name: str | None = None,
        number: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> AsyncPage[Card]:
        params = _page_params(limit, cursor, game=game, set=set, name=name, number=number)
        return AsyncPage(self._http, await self._http.get("/v1/cards", params))

    async def get(self, id: str) -> Card:  # noqa: A002
        return cast(Card, _data(await self._http.get(f"/v1/cards/{_p(id)}")))


class AsyncSealedResource:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def list(
        self,
        *,
        game: str | None = None,
        set: str | None = None,  # noqa: A002
        kind: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> AsyncPage[SealedProduct]:
        params = _page_params(limit, cursor, game=game, set=set, kind=kind)
        return AsyncPage(self._http, await self._http.get("/v1/sealed", params))

    async def get(self, id: str) -> SealedProduct:  # noqa: A002
        return cast(SealedProduct, _data(await self._http.get(f"/v1/sealed/{_p(id)}")))


class AsyncPricesResource:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def card(
        self,
        id: str,  # noqa: A002
        *,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> list[Quote]:
        params = _price_params(source, language, variant)
        return cast("list[Quote]", _data(await self._http.get(f"/v1/cards/{_p(id)}/prices", params)))

    async def sealed(
        self,
        id: str,  # noqa: A002
        *,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> list[Quote]:
        params = _price_params(source, language, variant)
        return cast("list[Quote]", _data(await self._http.get(f"/v1/sealed/{_p(id)}/prices", params)))

    async def current(
        self,
        ids: Sequence[str],
        *,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> CurrentPrices:
        params = _current_params(ids, source, language, variant)
        if params is None:
            return _no_current_prices()
        return cast(CurrentPrices, await self._http.get("/v1/prices/current", params))

    async def card_history(
        self,
        id: str,  # noqa: A002
        *,
        from_: str | None = None,
        to: str | None = None,
        bucket: Literal["day", "week", "month"] | None = None,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> PriceHistory:
        params = _history_params(from_, to, bucket, source, language, variant)
        return cast(PriceHistory, await self._http.get(f"/v1/cards/{_p(id)}/prices/history", params))

    async def sealed_history(
        self,
        id: str,  # noqa: A002
        *,
        from_: str | None = None,
        to: str | None = None,
        bucket: Literal["day", "week", "month"] | None = None,
        source: str | None = None,
        language: str | None = None,
        variant: str | None = None,
    ) -> PriceHistory:
        params = _history_params(from_, to, bucket, source, language, variant)
        return cast(PriceHistory, await self._http.get(f"/v1/sealed/{_p(id)}/prices/history", params))

    async def sources(self) -> list[PriceSource]:
        return cast("list[PriceSource]", _data(await self._http.get("/v1/prices/sources")))

    async def coverage(self) -> list[PriceCoverage]:
        return cast("list[PriceCoverage]", _data(await self._http.get("/v1/prices/coverage")))


class AsyncReferenceResource:
    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http
        self._cache: Reference | None = None
        # The lock, not only the value: two concurrent calls share one request instead of making two.
        self._lock = asyncio.Lock()

    async def all(self) -> Reference:
        async with self._lock:
            if self._cache is None:
                self._cache = cast(Reference, _data(await self._http.get("/v1/reference")))
            return self._cache

    async def values(self, key: str) -> list[str]:
        return list((await self.all()).get(key, []))

    async def regions(self) -> list[str]:
        return await self.values("regions")

    async def locales(self) -> list[str]:
        return await self.values("locales")

    async def currencies(self) -> list[str]:
        return await self.values("currencies")
