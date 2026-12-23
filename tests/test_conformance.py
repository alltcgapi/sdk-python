"""One test per item of packages/CONFORMANCE.md, named after it. The TypeScript and Go suites have the same."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from alltcgapi import (
    DEFAULT_BASE_URL,
    GAME_IDS,
    MAX_CURRENT_IDS,
    AllTcgApi,
    AllTcgApiError,
    ApiConnectionError,
    ApiTimeoutError,
    AuthenticationError,
    CurrentPrices,
    InvalidRequestError,
    NotFoundError,
    PermissionDeniedError,
    QuotaExceededError,
    RateLimitedError,
    ResponseInfo,
    ServerError,
    TrialExpiredError,
    __version__,
    to_api_error,
)
from alltcgapi._http import backoff_seconds, serialize_params

from .conftest import Recorder, fixture_doc, load_fixture, make_client, ok

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    tomllib = None


def path_of(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + ("?" + parts.query if parts.query else "")


def test_params_encoding() -> None:
    assert serialize_params({"game": "yugioh", "limit": 25, "name": "", "set": None}) == {
        "game": "yugioh",
        "limit": "25",
    }
    assert serialize_params(None) == {}

    handler = Recorder(ok({"data": {}}))
    make_client(handler).cards.get("a/b c?d")
    make_client(handler).cards.list(game="yugioh", number="MAMS-EN001", name="")
    make_client(handler).cards.list(name="Blue-Eyes White")
    assert [path_of(u) for u in handler.urls] == [
        "/v1/cards/a%2Fb%20c%3Fd",
        "/v1/cards?game=yugioh&number=MAMS-EN001",
        "/v1/cards?name=Blue-Eyes+White",
    ]


def test_env_key_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    handler = Recorder(ok({"data": []}))
    monkeypatch.setenv("ALLTCG_API_KEY", "from-env")
    AllTcgApi(transport=httpx.MockTransport(handler)).games.list()
    monkeypatch.delenv("ALLTCG_API_KEY")
    AllTcgApi(transport=httpx.MockTransport(handler)).games.list()
    AllTcgApi("explicit", transport=httpx.MockTransport(handler)).games.list()
    assert handler.requests[0].headers["x-api-key"] == "from-env"
    assert "x-api-key" not in handler.requests[1].headers
    assert handler.requests[2].headers["x-api-key"] == "explicit"


def test_headers_sent() -> None:
    if tomllib is not None:
        pyproject = Path(__file__).parents[1] / "pyproject.toml"
        assert tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["name"] == "alltcgapi"

    handler = Recorder(ok({"data": []}))
    make_client(handler).games.list()
    make_client(handler, user_agent="my-bot/1.0").games.list()
    headers = handler.requests[0].headers
    assert headers["accept"] == "application/json"
    assert headers["x-api-key"] == "test"
    assert headers["user-agent"] == f"alltcgapi-python/{__version__}"
    assert handler.requests[1].headers["user-agent"] == "my-bot/1.0"
    assert str(handler.requests[0].url).startswith(DEFAULT_BASE_URL + "/")


def test_response_info() -> None:
    handler = Recorder("games", ok({"data": []}, **{"x-credits-cost": "abc", "x-quota-reset": "2026-12-01T00:00:00Z"}))
    client = make_client(handler)
    client.games.list()
    assert client.last_response == ResponseInfo(
        url=f"{DEFAULT_BASE_URL}/v1/games",
        status=200,
        request_id="00000000000000000000000000000001",
        error_code=None,
        credits_cost=1,
        quota_limit=500,
        quota_remaining=499,
        quota_reset="2026-12-01T00:00:00Z",
        rate_limit_limit=5,
        rate_limit_remaining=4,
    )
    client.games.list()
    assert client.last_response is not None
    assert client.last_response.credits_cost is None
    assert client.last_response.quota_reset == "2026-12-01T00:00:00Z"
    assert client.last_response.request_id is None


def test_on_response_called_on_errors() -> None:
    seen: list[ResponseInfo] = []
    client = make_client(Recorder("404-card-not-found"), on_response=seen.append)
    with pytest.raises(NotFoundError):
        client.cards.get("00000000-0000-4000-8000-000000000000")
    assert len(seen) == 1
    assert seen[0].status == 404
    assert seen[0].error_code == "CARD_NOT_FOUND"
    assert client.last_response is not None and client.last_response.error_code == "CARD_NOT_FOUND"


@pytest.mark.parametrize(
    ("name", "cls", "code"),
    [
        ("429-quota-exceeded", QuotaExceededError, "QUOTA_EXCEEDED"),
        ("403-trial-expired", TrialExpiredError, "TRIAL_EXPIRED"),
        ("429-rate-limited", RateLimitedError, "RATE_LIMITED"),
        ("429-concurrency-limit", RateLimitedError, "CONCURRENCY_LIMIT"),
        ("401-missing-key", AuthenticationError, "MISSING_API_KEY"),
        ("404-card-not-found", NotFoundError, "CARD_NOT_FOUND"),
        ("400-invalid-parameter", InvalidRequestError, "INVALID_PARAMETER"),
        ("400-limit-exceeded", InvalidRequestError, "LIMIT_EXCEEDED"),
        ("503-meter-unavailable", ServerError, "METER_UNAVAILABLE"),
    ],
)
def test_error_mapping_table(name: str, cls: type[AllTcgApiError], code: str) -> None:
    doc = fixture_doc(name)
    with pytest.raises(cls) as info:
        make_client(Recorder(name)).games.list()
    error = info.value
    assert isinstance(error, AllTcgApiError)
    assert error.code == code
    assert error.status == doc["status"]
    assert error.request_id == doc["body"]["error"]["request_id"]
    assert str(error) == f"{code}: {doc['body']['error']['message']}"


def test_error_mapping_table_by_status() -> None:
    assert isinstance(to_api_error(403, {"code": "TRIAL_EXPIRED", "message": "x"}), PermissionDeniedError)
    scope = to_api_error(403, {"code": "INSUFFICIENT_SCOPE", "message": "x"})
    assert isinstance(scope, PermissionDeniedError) and not isinstance(scope, TrialExpiredError)
    assert isinstance(to_api_error(400, {"code": "SET_NOT_FOUND", "message": "x"}), NotFoundError)
    limited = to_api_error(429, {"code": "RATE_LIMITED", "message": "x"}, 7)
    assert isinstance(limited, RateLimitedError) and limited.retry_after == 7
    assert type(to_api_error(302, {"code": "HTTP_302", "message": "x"})) is AllTcgApiError


def test_error_body_fallback() -> None:
    with pytest.raises(ServerError) as info:
        make_client(Recorder("502-html")).games.list()
    assert info.value.code == "HTTP_502"
    assert info.value.status == 502
    assert str(info.value) == "HTTP_502: Bad Gateway"
    assert info.value.request_id is None


def test_param_accessor() -> None:
    with pytest.raises(InvalidRequestError) as info:
        make_client(Recorder("400-invalid-parameter")).sets.list(game="one-piece")
    assert info.value.param == "game"
    assert info.value.details is not None and info.value.details["allowed"] == list(GAME_IDS)
    assert to_api_error(400, {"code": "LIMIT_EXCEEDED", "message": "x", "details": {"max": 250}}).param is None
    assert to_api_error(400, {"code": "INVALID_PARAMETER", "message": "x", "details": {"param": 7}}).param is None


def test_retry_policy(no_sleep: list[float]) -> None:
    # 429 with Retry-After, then 200: one wait of exactly Retry-After seconds.
    handler = Recorder("429-rate-limited", "games")
    assert len(make_client(handler, max_retries=2).games.list()) == len(GAME_IDS)
    assert len(handler.requests) == 2
    assert no_sleep == [1.0]

    handler = Recorder("429-concurrency-limit", "games")
    make_client(handler, max_retries=2).games.list()
    assert len(handler.requests) == 2

    # 5xx every time: max_retries + 1 attempts, then the error surfaces.
    handler = Recorder("502-html")
    with pytest.raises(ServerError):
        make_client(handler, max_retries=2).games.list()
    assert len(handler.requests) == 3

    handler = Recorder("503-meter-unavailable", "games")
    make_client(handler, max_retries=2).games.list()
    assert len(handler.requests) == 2

    # Quota is a 429 with a Retry-After of hours: never retried.
    no_sleep.clear()
    handler = Recorder("429-quota-exceeded")
    with pytest.raises(QuotaExceededError):
        make_client(handler, max_retries=2).games.list()
    assert len(handler.requests) == 1
    assert no_sleep == []

    # Other 4xx are not retried either.
    for name in ("404-card-not-found", "400-invalid-parameter", "401-missing-key"):
        handler = Recorder(name)
        with pytest.raises(AllTcgApiError):
            make_client(handler, max_retries=2).games.list()
        assert len(handler.requests) == 1, name

    # Connection failures and 408 are.
    calls = 0

    def flaky(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("boom", request=request)
        if calls == 2:
            return httpx.Response(408, json={"error": {"code": "REQUEST_TIMEOUT", "message": "slow"}})
        return ok({"data": []})

    make_client(flaky, max_retries=2).games.list()
    assert calls == 3

    # max_retries=0 means a single attempt.
    handler = Recorder("429-rate-limited")
    with pytest.raises(RateLimitedError):
        make_client(handler, max_retries=0).games.list()
    assert len(handler.requests) == 1


def test_retry_policy_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    assert backoff_seconds(0, 5) == 5.0
    assert backoff_seconds(3, 3600) == 60.0
    monkeypatch.setattr("alltcgapi._http.random.random", lambda: 1.0)
    assert backoff_seconds(0, None) == 0.5
    assert backoff_seconds(1, None) == 1.0
    assert backoff_seconds(4, None) == 8.0
    assert backoff_seconds(9, None) == 8.0
    monkeypatch.setattr("alltcgapi._http.random.random", lambda: 0.0)
    assert backoff_seconds(2, None) == 0.0


def test_trial_expired_not_retried(no_sleep: list[float]) -> None:
    handler = Recorder("403-trial-expired")
    client = make_client(handler, max_retries=5)
    with pytest.raises(TrialExpiredError) as info:
        client.prices.card("7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94")
    error = info.value
    assert isinstance(error, PermissionDeniedError)
    assert error.code == "TRIAL_EXPIRED"
    assert error.request_id == "00000000000000000000000000000017"
    assert error.details is not None and error.details["plans"] == "/v1/billing/plans"
    assert len(handler.requests) == 1
    assert no_sleep == []
    assert client.last_response is not None and client.last_response.quota_remaining == 0


def test_pagination_follows_links_next() -> None:
    first = fixture_doc("sets-page-1")
    handler = Recorder("sets-page-1", "sets-page-2")
    page = make_client(handler).sets.list(game="onepiece", limit=2)
    assert page.has_more
    assert page.next_url == first["body"]["links"]["next"]
    assert page.meta == {"limit": 2, "count": 2, "has_more": True}

    second = page.next_page()
    assert handler.urls[1] == first["body"]["links"]["next"]
    assert second is not None and not second.has_more and second.next_url is None
    assert second.next_page() is None
    assert len(handler.requests) == 2

    walk = Recorder("set-cards-page-1", "set-cards-page-2")
    numbers = [card["number"] for card in make_client(walk).sets.cards("OP01", limit=2)]
    assert numbers == ["OP01-001", "OP01-002", "OP01-003"]
    assert walk.urls == [
        f"{DEFAULT_BASE_URL}/v1/sets/OP01/cards?limit=2",
        fixture_doc("set-cards-page-1")["body"]["links"]["next"],
    ]


def test_to_list_max() -> None:
    handler = Recorder("set-cards-page-1", "set-cards-page-2")
    two = make_client(handler).sets.cards("OP01", limit=2).to_list(max=2)
    assert [c["number"] for c in two] == ["OP01-001", "OP01-002"]
    assert len(handler.requests) == 1

    handler = Recorder("set-cards-page-1", "set-cards-page-2")
    assert len(make_client(handler).sets.cards("OP01", limit=2).to_list(max=100)) == 3
    assert len(handler.requests) == 2


def test_etag_304() -> None:
    handler = Recorder("sets-page-1", "304", "sets-page-1")
    client = make_client(handler, cache="etag")
    one = client.sets.list(game="onepiece", limit=2)
    two = client.sets.list(game="onepiece", limit=2)
    assert "if-none-match" not in handler.requests[0].headers
    assert handler.requests[1].headers["if-none-match"] == '"s3ts-1"'
    assert two.data == one.data
    assert client.last_response is not None and client.last_response.status == 304
    client.sets.list(game="onepiece", limit=3)
    assert "if-none-match" not in handler.requests[2].headers

    handler = Recorder("sets-page-1")
    client = make_client(handler)
    client.sets.list()
    client.sets.list()
    assert all("if-none-match" not in r.headers for r in handler.requests)


def test_reference_single_request() -> None:
    handler = Recorder("reference")
    client = make_client(handler)
    assert client.reference.regions() == ["WEST", "EAST"]
    assert client.reference.locales() == ["en", "it", "es", "fr", "de", "ja", "zh", "ko"]
    assert client.reference.currencies() == ["EUR", "USD", "GBP", "JPY", "CHF"]
    assert client.reference.values("nope") == []
    assert list(client.reference.all()) == ["regions", "locales", "currencies", "scopes"]
    assert len(handler.requests) == 1

    # An error is not remembered: the next call retries.
    flaky = Recorder("502-html", "reference")
    client = make_client(flaky)
    with pytest.raises(ServerError):
        client.reference.all()
    assert client.reference.regions() == ["WEST", "EAST"]
    assert len(flaky.requests) == 2


def test_envelope_unwrap() -> None:
    def api(name: str) -> AllTcgApi:
        return make_client(Recorder(name))

    games = api("games").games.list()
    assert [g["id"] for g in games] == list(GAME_IDS)
    assert next(g for g in games if g["id"] == "pokemon")["name"] == "Pokémon TCG"

    set_ = api("set-op01").sets.get("OP01")
    assert set_["code"] == "OP01" and set_["region"] == "WEST"
    assert set_.get("names") == {"en": "Romance Dawn", "ja": "ROMANCE DAWN"}

    card = api("card-mams-en001").cards.get("9e1c4a27-3b5d-4e8f-a6c1-2d7b9f0e3c58")
    assert card["number"] == "MAMS-EN001"
    assert card["name"] == "Blue-Eyes White Dragon, the White Phantom Beast"
    assert card["set"]["code"] == "YGO-MAMS"
    assert card.get("names") == {}
    assert card["attributes"] is not None and card["attributes"]["attack"] == 3000
    assert card["external_ids"] == {"cardmarket": None, "tcgplayer": 662107}

    found = api("cards-yugioh-mams-en001").cards.list(game="yugioh", number="MAMS-EN001")
    assert "names" not in found.data[0]
    assert not found.has_more

    zoro = api("card-op01-001").cards.get("7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94")
    assert zoro["name"] == "Roronoa Zoro"
    assert zoro.get("names") == {"ja": "ロロノア・ゾロ"}

    sealed = api("sealed-op01-booster-box").sealed.get("c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15")
    assert sealed["kind"] == "BOOSTER_BOX"
    assert sealed["set"] == {"id": "2c8e5f1a-7b3d-4a9e-8f2c-6d1b4e7a9c03", "code": "OP01"}
    assert api("sealed-page").sealed.list(game="onepiece", limit=1).data[0]["pack_count"] == 24

    quotes = api("prices-card").prices.card("7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94")
    assert [(q["source"], q["variant"], q["price"]["currency"]) for q in quotes] == [
        ("CARDMARKET", "LOWEST_NEAR_MINT", "EUR"),
        ("CARDMARKET", "TREND", "EUR"),
        ("TCGPLAYER", "MARKET", "USD"),
    ]
    assert quotes[0]["price"]["amount"] == 0.35
    assert quotes[0]["eu_only"] is False
    assert quotes[0]["as_of"] == "2026-11-18"
    assert api("prices-sealed").prices.sealed("c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15")[0]["condition"] is None

    sources = api("prices-sources").prices.sources()
    assert [s["code"] for s in sources] == ["CARDMARKET", "TCGPLAYER"]
    assert (sources[0]["delay_hours"], sources[0]["max_age_days"]) == (24, 90)
    coverage = api("prices-coverage").prices.coverage()
    assert (coverage[0]["game"], coverage[0]["as_of"]) == ("lorcana", "2026-11-18")

    plans = api("plans").plans()
    assert [p["code"] for p in plans] == ["FREE", "DEVELOPER", "GROWTH", "PROFESSIONAL", "ENTERPRISE"]
    assert plans[0]["price_month"] == {"amount": 0, "currency": "EUR"}
    assert plans[0]["label"] == "Free"
    assert plans[0]["credits"] == 500
    assert plans[0]["daily_cap"] == 50
    assert plans[0]["renews"] is True
    assert plans[0]["purchasable"] is False
    assert plans[1]["purchasable"] is True
    assert plans[4]["credits"] is None

    assert [lane["lane"] for lane in api("status").status()["refresh"]] == ["catalog", "prices"]
    assert api("health").health() == {"status": "ok", "db": True, "uptime_s": 86400, "version": "v0.1.0"}


def test_prices_current_batch() -> None:
    zoro = "7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94"
    box = "c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15"
    missing = "00000000-0000-4000-8000-000000000000"

    handler = Recorder("prices-current")
    result = make_client(handler).prices.current([zoro, box, missing], source="CARDMARKET")
    assert [path_of(u) for u in handler.urls] == [
        f"/v1/prices/current?ids={zoro}%2C{box}%2C{missing}&source=CARDMARKET",
    ]
    assert result["meta"] == {"requested": 3, "found": 2}
    assert [(item["id"], item["kind"], len(item["quotes"])) for item in result["data"]] == [
        (zoro, "card", 2),
        (box, "sealed", 1),
    ]
    assert result["data"][0]["quotes"][1]["price"]["currency"] == "USD"

    # No answer queued: a request here would fail the test by itself.
    idle = Recorder()
    nothing: CurrentPrices = {"data": [], "meta": {"requested": 0, "found": 0}}
    assert make_client(idle).prices.current([]) == nothing
    with pytest.raises(ValueError, match=f"at most {MAX_CURRENT_IDS} ids"):
        make_client(idle).prices.current([zoro] * (MAX_CURRENT_IDS + 1))
    assert idle.requests == []


def test_prices_history() -> None:
    zoro = "7a3d9e2b-5c1f-4b8a-9e6d-3f2a1c8b7e94"
    box = "c4e1a9f3-2d7b-4c5e-8a1f-9b3d6e2c7a15"

    handler = Recorder("prices-history-card", "prices-history-sealed")
    client = make_client(handler)
    card = client.prices.card_history(zoro)
    sealed = client.prices.sealed_history(box, from_="2026-09-01", to="2026-11-19", bucket="month", variant="LOWEST")
    assert [path_of(u) for u in handler.urls] == [
        f"/v1/cards/{zoro}/prices/history",
        f"/v1/sealed/{box}/prices/history?from=2026-09-01&to=2026-11-19&bucket=month&variant=LOWEST",
    ]

    # A Free key asks for 90 days and gets 7, with the field that reports the cut.
    assert card["meta"] == {
        "id": zoro,
        "kind": "card",
        "from": "2026-11-12",
        "to": "2026-11-19",
        "bucket": "day",
        "count": 5,
        "truncated": True,
        "capped": False,
        "plan_window_days": 7,
    }
    assert len(card["data"]) == 5
    first = card["data"][0]
    assert (first["date"], first["source"], first["variant"], first["price"]["amount"], first["eu_only"]) == (
        "2026-11-16",
        "CARDMARKET",
        "TREND",
        0.5,
        False,
    )

    assert sealed["meta"]["plan_window_days"] is None
    assert (sealed["meta"]["bucket"], sealed["meta"]["truncated"], sealed["meta"]["capped"]) == ("month", False, False)
    assert [point["date"] for point in sealed["data"]] == ["2026-09-01", "2026-10-01", "2026-11-01"]


def test_route_table() -> None:
    ident = "ID"
    handler = Recorder(ok({"data": [], "meta": {"limit": 50, "count": 0, "has_more": False}, "links": {"next": None}}))
    client = make_client(handler)
    client.health()
    client.status()
    client.reference.all()
    client.plans()
    client.prices.sources()
    client.prices.coverage()
    client.games.list()
    client.sets.list()
    client.sets.get(ident)
    client.sets.cards(ident)
    client.cards.list()
    client.cards.get(ident)
    client.sealed.list()
    client.sealed.get(ident)
    client.prices.card(ident)
    client.prices.sealed(ident)
    client.prices.current([ident])
    client.prices.card_history(ident)
    client.prices.sealed_history(ident)
    hit = [
        "GET " + "/".join("{id}" if seg == ident else seg for seg in r.url.path.split("/")) for r in handler.requests
    ]
    assert sorted(hit) == sorted(fixture_doc("routes"))
    assert len(set(hit)) == len(hit)


def test_timeout_maps_to_timeout_error() -> None:
    attempts = 0

    def hang(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(ApiTimeoutError) as info:
        make_client(hang, max_retries=1, timeout=0.01).games.list()
    assert isinstance(info.value, ApiConnectionError)
    assert attempts == 2


def test_fixtures() -> None:
    assert load_fixture("games").status_code == 200
    doc: Any = fixture_doc("routes")
    assert isinstance(doc, list) and len(doc) == 19
