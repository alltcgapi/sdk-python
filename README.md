# alltcgapi

Python client for [alltcgapi](https://alltcgapi.com/?utm_source=pypi&utm_medium=owned&utm_campaign=sdk-python), the trading card game API: nineteen games, one key, one response shape. Cards, sets, sealed products, current prices with their source and their history, for Pokémon, Yu-Gi-Oh!, One Piece, Lorcana, Digimon, Flesh and Blood, Star Wars: Unlimited and more.

- Sync and async clients over `httpx`, the only dependency.
- Responses typed as `TypedDict`s, errors typed with `code` and `request_id`.
- Pagination that follows `links.next` for you.
- Retries with `Retry-After` on rate limits and 5xx, never on `QUOTA_EXCEEDED` or `TRIAL_EXPIRED`.

```sh
pip install alltcgapi
```

Python 3.10 or later.

## Quick start

Get a key from the [free API key page](https://alltcgapi.com/free-api-key?utm_source=pypi&utm_medium=owned&utm_campaign=sdk-python) and put it in `ALLTCG_API_KEY`.

The free plan covers all 19 games. Verify your email to get 500 credits every month, up to 50 per day. No credit card is required. Commercial use is allowed under the API terms.

```python
from alltcgapi import AllTcgApi

with AllTcgApi() as client:  # reads ALLTCG_API_KEY
    # Find a Yu-Gi-Oh! card by the number printed on it.
    page = client.cards.list(game="yugioh", number="MAMS-EN001")
    card = page.data[0]
    print(card["name"])  # Blue-Eyes White Dragon, the White Phantom Beast
    print(card["set"]["code"], card["rarity"])  # YGO-MAMS Ultra Rare

    # Its current quotes: one row per price series, each with its own amount and currency.
    for quote in client.prices.card(card["id"]):
        print(quote["source"], quote["variant"], quote["price"]["amount"], quote["price"]["currency"])
```

## Prices over time

`as_of` and `date` are days in UTC (`YYYY-MM-DD`), not instants. `prices.sources()` says how many hours each source is delayed.

```python
# One point per series per day; week and month buckets carry the median of their days.
history = client.prices.card_history(card["id"], from_="2026-08-01", bucket="week", source="TCGPLAYER")
for point in history["data"]:
    print(point["date"], point["variant"], point["price"]["amount"], point["price"]["currency"])
if history["meta"]["truncated"]:
    # The plan reads back plan_window_days days: the answer is shorter, not an error.
    print("history starts at", history["meta"]["from"])

# Up to 25 cards and sealed products in one request, for a flat 4 credits.
current = client.prices.current([card["id"], box_id])
print(current["meta"]["found"], "of", current["meta"]["requested"])
```

Without `from_` and `to` the history covers the last 90 days; `from_` is sent as `from`, which Python reserves. `meta["capped"]` is `True` when a series was too long for one response: ask for `bucket="week"` or a shorter window.

## Walk a set

List methods return a `Page`. Iterate it and the SDK requests each `links.next` URL exactly as the API returned it, so you never build a cursor by hand.

```python
for card in client.sets.cards("OP01", limit=250):
    print(card["number"], card["name"])  # OP01-001 Roronoa Zoro, ...

zoro = client.cards.get(card_id)
print(zoro.get("names"))  # {'ja': 'ロロノア・ゾロ'}
```

`page.to_list(max=...)` materialises a list and requires a ceiling: every page costs credits.

### Async

```python
import asyncio
from alltcgapi import AsyncAllTcgApi


async def main() -> None:
    async with AsyncAllTcgApi() as client:
        page = await client.sets.cards("OP01")
        async for card in page:
            print(card["number"], card["name"])


asyncio.run(main())
```

## Errors

Every API error is an `AllTcgApiError` with `status`, `code`, `message`, `details` and `request_id`. Quote the `request_id` in a support request. Three of them look alike and need opposite handling:

```python
from alltcgapi import QuotaExceededError, RateLimitedError, TrialExpiredError

try:
    client.prices.card(card_id)
except TrialExpiredError:
    ...  # 403 TRIAL_EXPIRED: a historical or custom trial has ended or run out of credits. See client.plans().
except QuotaExceededError:
    ...  # 429 QUOTA_EXCEEDED: check details.resets_at if present. Verify your email if the error asks you to.
except RateLimitedError as error:
    ...  # 429 RATE_LIMITED or CONCURRENCY_LIMIT after the retries ran out; error.retry_after
```

| Class | When |
| --- | --- |
| `AuthenticationError` | 401: missing, malformed, revoked or expired key |
| `PermissionDeniedError` | 403: the key may not do this |
| `TrialExpiredError` | 403 `TRIAL_EXPIRED` for historical or custom trials (a `PermissionDeniedError`) |
| `NotFoundError` | 404, or any `*_NOT_FOUND` code |
| `InvalidRequestError` | 400: unknown or repeated parameter, value outside its vocabulary. `error.param` names it |
| `RateLimitedError` | 429 `RATE_LIMITED`, `CONCURRENCY_LIMIT`; `retry_after` in seconds |
| `QuotaExceededError` | 429 `QUOTA_EXCEEDED` |
| `ServerError` | 5xx, including 503 `METER_UNAVAILABLE` |
| `ApiConnectionError`, `ApiTimeoutError` | no answer, or no answer within `timeout` |

## Credits and quota

Every response carries what the call cost and what is left. Read the last one, or count them all:

```python
client = AllTcgApi(on_response=lambda info: print(info.credits_cost, info.quota_remaining))
client.games.list()
print(client.last_response.quota_limit)
```

With `cache="etag"` the client sends `If-None-Match` and serves a `304` from memory: a 304 costs no credits.

## Options

| Option | Default | |
| --- | --- | --- |
| `api_key` | `ALLTCG_API_KEY` from the environment | sent as `X-Api-Key` |
| `base_url` | `https://api.alltcgapi.com` | |
| `timeout` | `30.0` | seconds per attempt |
| `max_retries` | `2` | repeated attempts after the first; `0` disables |
| `cache` | `"none"` | `"etag"` for conditional requests |
| `user_agent` | `alltcgapi-python/<version>` | |
| `transport` | | an `httpx` transport, for tests or proxies |
| `on_response` | | called for every response, errors included |

## Methods

The async client has the same methods; `await` them.

| Method | Route |
| --- | --- |
| `games.list()` | `GET /v1/games` |
| `sets.list(game=, region=, limit=, cursor=)` | `GET /v1/sets` |
| `sets.get(id_or_code)` | `GET /v1/sets/{id}` |
| `sets.cards(id_or_code, name=, number=, limit=, cursor=)` | `GET /v1/sets/{id}/cards` |
| `cards.list(game=, set=, name=, number=, limit=, cursor=)` | `GET /v1/cards` |
| `cards.get(id)` | `GET /v1/cards/{id}` |
| `sealed.list(game=, set=, kind=, limit=, cursor=)` | `GET /v1/sealed` |
| `sealed.get(id)` | `GET /v1/sealed/{id}` |
| `prices.card(id, source=, language=, variant=)` | `GET /v1/cards/{id}/prices` |
| `prices.sealed(id, source=, language=, variant=)` | `GET /v1/sealed/{id}/prices` |
| `prices.current(ids, source=, language=, variant=)` | `GET /v1/prices/current` |
| `prices.card_history(id, from_=, to=, bucket=, source=, language=, variant=)` | `GET /v1/cards/{id}/prices/history` |
| `prices.sealed_history(id, from_=, to=, bucket=, source=, language=, variant=)` | `GET /v1/sealed/{id}/prices/history` |
| `prices.sources()` | `GET /v1/prices/sources` |
| `prices.coverage()` | `GET /v1/prices/coverage` |
| `reference.all()`, `.regions()`, `.locales()`, `.currencies()` | `GET /v1/reference` (one request per client) |
| `plans()` | `GET /v1/billing/plans` |
| `status()` | `GET /v1/status` |
| `health()` | `GET /v1/health` |

The game ids are in `GAME_IDS`: `pokemon`, `yugioh`, `onepiece`, `lorcana`, `digimon`, `dragonball-fw`, `dragonball-masters`, `fab`, `swu`, `swdestiny`, `weissschwarz`, `vanguard`, `riftbound`, `gundam`, `fftcg`, `fow`, `battlespirits`, `cyberpunk`, `dragoborne`.

## Links

- [Documentation](https://alltcgapi.com/docs?utm_source=pypi&utm_medium=owned&utm_campaign=sdk-python)
- [API reference](https://alltcgapi.com/docs/api?utm_source=pypi&utm_medium=owned&utm_campaign=sdk-python)
- [Pricing](https://alltcgapi.com/pricing?utm_source=pypi&utm_medium=owned&utm_campaign=sdk-python)
- [Status](https://alltcgapi.com/status?utm_source=pypi&utm_medium=owned&utm_campaign=sdk-python)

Game names, card names and card images belong to their owners. alltcgapi is independent and is not endorsed by any game publisher or marketplace.

## License

MIT
