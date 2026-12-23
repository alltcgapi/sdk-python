"""Response types, written by hand field by field from ``sdk-typescript/src/types.ts``, in the same order.

They are ``TypedDict``: what the API returns is a plain ``dict`` you can index, serialise and pass on,
and the type checker still knows every key. A nullable field is ``X | None``, never missing: the
service always writes the key, and ``None`` means "not known", which is information. The only keys
that may be absent are ``names`` (detail responses only) and ``total_count``.
"""

from __future__ import annotations

import sys
from typing import Any, Literal, TypedDict

if sys.version_info >= (3, 11):
    from typing import NotRequired
else:  # pragma: no cover
    from typing_extensions import NotRequired

#: The ids of ``/v1/games``: the value of ``game=`` everywhere.
GameId = Literal[
    "battlespirits",
    "cyberpunk",
    "digimon",
    "dragoborne",
    "dragonball-fw",
    "dragonball-masters",
    "fab",
    "fftcg",
    "fow",
    "gundam",
    "lorcana",
    "onepiece",
    "pokemon",
    "riftbound",
    "swdestiny",
    "swu",
    "vanguard",
    "weissschwarz",
    "yugioh",
]

#: The nineteen games, in the order of ``/v1/games``.
GAME_IDS: tuple[GameId, ...] = (
    "battlespirits",
    "cyberpunk",
    "digimon",
    "dragoborne",
    "dragonball-fw",
    "dragonball-masters",
    "fab",
    "fftcg",
    "fow",
    "gundam",
    "lorcana",
    "onepiece",
    "pokemon",
    "riftbound",
    "swdestiny",
    "swu",
    "vanguard",
    "weissschwarz",
    "yugioh",
)

#: The print line of a set: Western or Asian.
Region = Literal["WEST", "EAST"]


class Money(TypedDict):
    """Amount and currency always in the same object. The client returns the amount as received."""

    amount: float
    #: ISO 4217.
    currency: str


class ExternalIds(TypedDict):
    """Marketplace ids: the bridge to the inventory you already have."""

    cardmarket: int | None
    tcgplayer: int | None


class Game(TypedDict):
    #: The value to pass as ``game=``.
    id: str
    name: str
    sets: int
    cards: int
    sealed: int


class CardSet(TypedDict):
    id: str
    game: str
    code: str
    slug: str | None
    name: str
    #: The name per language (``{"ja": "…"}``). Detail responses only; ``{}`` when there are none.
    names: NotRequired[dict[str, str]]
    region: Region
    #: ``YYYY-MM-DD``.
    release_date: str | None
    total_cards: int | None
    printed_cards: int | None
    image_url: str | None
    languages: list[str]
    #: Moves only when the data of the object changes.
    version: int
    updated_at: str


class CardSetRef(TypedDict):
    """The set inside a card."""

    id: str
    code: str
    name: str


class Card(TypedDict):
    #: Stable: never changes, never reused.
    id: str
    game: str
    set: CardSetRef
    #: The number as printed: ``OP01-001``, ``MAMS-EN001``.
    number: str
    name: str
    #: The name per language. Detail responses only; ``{}`` when there are none.
    names: NotRequired[dict[str, str]]
    rarity: str | None
    supertype: str | None
    #: The game's rules data: one object for every game, different keys per game.
    attributes: dict[str, Any] | None
    image_url: str | None
    languages: list[str]
    external_ids: ExternalIds
    version: int
    updated_at: str


class SealedSetRef(TypedDict):
    """The set inside a sealed product: its code can be missing."""

    id: str
    code: str | None


class SealedProduct(TypedDict):
    id: str
    game: str | None
    set: SealedSetRef | None
    sku: str
    #: ``BOOSTER_BOX`` and the like.
    kind: str
    name: str
    image_url: str | None
    release_date: str | None
    pack_count: int | None
    languages: list[str]
    external_ids: ExternalIds
    version: int
    updated_at: str


class PriceSeries(TypedDict):
    """One price series: one source, one variant, one language, one condition, one printing, one region,
    and the amount in its currency. It is what a current quote (``Quote``) and a point of the history
    (``PricePoint``) have in common."""

    #: ``CARDMARKET``, ``TCGPLAYER``: ``prices.sources()`` says which are served.
    source: str
    #: What the number measures: ``LOWEST_NEAR_MINT``, ``LOWEST``, ``MARKET``, ``TREND``, ``AVG_7D``, ``AVG_30D``.
    variant: str
    language: str
    condition: str | None
    printing: str | None
    region: str | None
    #: ``True`` when the source counted only the sellers of the European Union.
    eu_only: bool
    price: Money


class Quote(PriceSeries):
    """A current quote: a series and the day the source last quoted it. A card usually has several: the
    API returns them all and does not blend them."""

    #: A day, ``YYYY-MM-DD`` in UTC: not an instant.
    as_of: str


class PricePoint(PriceSeries):
    """A point of the history: the price of a series on a day (or in the week or the month that starts
    on that day)."""

    #: ``YYYY-MM-DD`` in UTC.
    date: str


# The functional form, because ``from`` is a Python keyword and cannot be a class attribute.
PriceHistoryMeta = TypedDict(
    "PriceHistoryMeta",
    {
        "id": str,
        # ``card`` or ``sealed``.
        "kind": str,
        # The window served, which can be shorter than the one asked for: see ``truncated``.
        "from": str,
        "to": str,
        # ``day``, ``week`` or ``month``.
        "bucket": str,
        "count": int,
        # ``True`` when the plan shortened the window asked for. The remedy is a plan with more days.
        "truncated": bool,
        # ``True`` when the series was too long for one response. The remedy is ``bucket="week"`` or a
        # shorter window.
        "capped": bool,
        # The days of history the plan reads; ``None`` means the whole history.
        "plan_window_days": int | None,
    },
)


class PriceHistory(TypedDict):
    """``prices.card_history`` and ``prices.sealed_history``: the points and what the plan made of them."""

    data: list[PricePoint]
    meta: PriceHistoryMeta


class CurrentPricesItem(TypedDict):
    """One item of ``prices.current``, with its current quotes."""

    id: str
    #: ``card`` or ``sealed``.
    kind: str
    quotes: list[Quote]


class CurrentPricesMeta(TypedDict):
    requested: int
    found: int


class CurrentPrices(TypedDict):
    """``prices.current``: an id the API does not know is missing from ``data``, and ``meta`` says how
    many are."""

    data: list[CurrentPricesItem]
    meta: CurrentPricesMeta


class PriceSource(TypedDict):
    code: str
    label: str
    #: How many hours what the API serves is behind the source.
    delay_hours: int
    #: After how many days with no observation a price stops being served as current. The history keeps it.
    max_age_days: int


class PriceCoverage(TypedDict):
    """Per game and source: how many items have a quote, and the day of the newest."""

    game: str
    source: str
    cards: int
    sealed: int
    #: A day, ``YYYY-MM-DD`` in UTC.
    as_of: str


class Plan(TypedDict):
    code: str
    label: str
    #: ``None`` where the price is under contract or the period does not exist.
    price_month: Money | None
    price_year: Money | None
    #: Credits per period; ``None`` means unlimited.
    credits: int | None
    #: Whether the quota renews. For Free it describes the quota after verification.
    renews: bool
    daily_cap: int | None
    rate_limit_rps: int
    rate_limit_rpm: int
    max_keys: int
    history_days: int | None
    purchasable: bool


class RefreshLane(TypedDict):
    lane: str
    finished_at: str
    rows: int


class CatalogStatus(TypedDict):
    """``/v1/status``: how fresh what the API serves is."""

    version: str
    refresh: list[RefreshLane]


class Health(TypedDict):
    """``/v1/health``. No ``data`` envelope: it is a monitor's answer."""

    status: str
    db: bool
    uptime_s: int
    version: str


#: ``/v1/reference``: the closed vocabularies (``regions``, ``locales``, ``currencies``, ``scopes``).
Reference = dict[str, list[str]]


class CollectionMeta(TypedDict):
    limit: int
    count: int
    #: Only where the service really counts: a COUNT(*) on every page would cost more than the page.
    total_count: NotRequired[int]
    has_more: bool
