# Intraday Bars and Ticks

Two distinct request types on `//blp/refdata`:

- `IntradayBarRequest`: OHLCV bars at fixed intervals (1-minute, 5-minute, 1-hour, etc.).
- `IntradayTickRequest`: every individual tick (trade, bid, ask) at sub-bar resolution.

Both have a hard depth limit and a different shape than `ReferenceDataRequest` / `HistoricalDataRequest`.

Sources: `schema_refdata.txt` §`Operation: IntradayBarRequest` and `Operation: IntradayTickRequest` (authoritative); `assets/examples/snippets/requestresponse/IntradayBarRequests.py` and `IntradayTickRequests.py` (Bloomberg-authored).

## Hard limits to know up front

- **~140 days of intraday history** is the typical Desktop API depth limit. Requesting older intraday data returns nothing (or `NOT_AVAILABLE`). For year-plus intraday backtests, plan to either use a different data source for the older window or run the script periodically and persist the data yourself.
- **One security per request.** Both intraday request types take a single `security` element (not `securities` array). To pull intraday data for many tickers, loop or parallelize at the request level.
- **Datetimes are `datetime.datetime` objects, not strings.** Both `startDateTime` and `endDateTime` are typed `DATETIME` in the schema. Passing strings to raw blpapi will fail. xbbg accepts strings and converts.
- **Time zones.** blpapi returns naive datetimes that represent **local exchange time** for the security being queried. A request for `AAPL US Equity` returns NY-time bars; `7203 JT Equity` returns Tokyo-time bars. If you're comparing across venues, normalize to UTC yourself.

## IntradayBarRequest

### Schema (authoritative)

```
IntradayBarRequest:
  security              STRING      single ticker, yellow-keyed
  eventType             ENUM        TRADE | BID | ASK | BID_BEST | ASK_BEST
                                    | BID_YIELD | ASK_YIELD | MID_PRICE
                                    | AT_TRADE | BEST_BID | BEST_ASK | SETTLE
  startDateTime         DATETIME
  endDateTime           DATETIME
  interval              INT32       bar size; minutes by default (see intervalHasSeconds)
  intervalHasSeconds    BOOL        if TRUE, interval is in seconds instead of minutes
  gapFillInitialBar     BOOL        backfill the first bar if it has no events
  maxDataPoints         INT32       cap response length
  maxDataPointsOrigin   ENUM        AT_END_TIME | AT_START_TIME
  adjustmentNormal      BOOL        cash dividend adjustment
  adjustmentAbnormal    BOOL        special / capital event adjustment
  adjustmentSplit       BOOL        split / spin-off adjustment
  adjustmentFollowDPDF  BOOL        if TRUE (default), the three above are ignored
  forcedDelay           BOOL        force delayed data even if entitled to RT
  returnEids            BOOL
```

`eventType` is mandatory. `TRADE` is the most common (returns trade prints aggregated into bars). `BID` and `ASK` aggregate quote updates. `MID_PRICE` is mid of the bid/ask quote. `SETTLE` is for futures and only meaningful at session close.

### xbbg pattern

```python
from xbbg import blp
import datetime as dt

# Single-day bars
bars = blp.bdib(
    ticker="AAPL US Equity",
    dt="2026-04-30",        # session date, string or date / datetime
    typ="TRADE",             # event type
    interval=5,              # 5-minute bars (minutes by default)
    backend="pandas",
)

# Multi-day window: use start_datetime / end_datetime instead of dt
bars = blp.bdib(
    ticker="AAPL US Equity",
    start_datetime="2026-04-28 09:30",
    end_datetime="2026-04-30 16:00",
    typ="TRADE",
    interval=5,
    backend="pandas",
)
```

`bdib` parameters on xbbg 1.x:

- `dt`: single-day shorthand. Accepts ISO string, `datetime.date`, `datetime.datetime`.
- `start_datetime` / `end_datetime`: explicit multi-day window.
- `session`: named trading session (default `"allday"`). Ignored when explicit datetimes are given.
- `typ`: event type (`TRADE`, `BID`, `ASK`, `MID_PRICE`, ...).
- `interval`: bar size in minutes (default 1). For sub-minute bars, pass `intervalHasSeconds=True` and `interval` in seconds.
- `request_tz`: how naive input datetimes are interpreted (`"UTC"` default, `"local"`, `"exchange"`, `"NY"`/`"LN"`/`"TK"`/`"HK"`, an IANA zone, or another ticker).
- `output_tz`: relabel the `time` column to this zone (same instants).

Verified xbbg 1.1 return shape (5-minute AAPL bars, single day):

```
columns: [ticker, time, open, high, low, close, volume, numEvents]
dtypes:  ticker=str, time=datetime64[us, UTC],
         open/high/low/close/volume=float64, numEvents=int32
```

Verified xbbg 1.4.6 (30-minute AAPL bars): the same columns plus a
trailing `value` column (the bar's traded value, `sum(price*size)`,
VWAP-friendly), so `[..., numEvents, value]`; `time` still
`datetime64[us, UTC]`, and `output_tz="exchange"` yields
`datetime64[us, America/New_York]` for a US listing.

`time` is **UTC-tagged**, not naive. This differs from the raw-blpapi
convention (naive but exchange-local). Convert downstream with
`.dt.tz_convert(...)` if your pipeline expects exchange-local time,
or set `output_tz="exchange"` in the call.

For multi-day bar requests, prefer the `start_datetime` / `end_datetime`
form over manual session batching. The Rust engine handles session
boundaries internally.

### Response shape (raw blpapi)

If you've dropped to raw blpapi (e.g., you need direct event control),
the bar response wraps everything in `barData.barTickData[i]`:

```
IntradayBarResponse:
  barData:
    barTickData (sequence, one entry per bar):
      [i] = {
        time:        datetime
        open:        float
        high:        float
        low:         float
        close:       float
        volume:      integer
        numEvents:   integer  (number of ticks aggregated into this bar)
        value:       float    (sum of price*size, VWAP-friendly)
      }
```

Note: this is **not** the same shape as `securityData[i].fieldData[j]` for historical requests. A common error is treating intraday responses with the historical parsing pattern. The Bloomberg-authored example in `assets/examples/snippets/requestresponse/IntradayBarRequests.py` uses `Message.toPy()` to convert directly to a dict, a clean parsing approach for this shape.

## IntradayTickRequest

### Schema (authoritative)

```
IntradayTickRequest:
  security                  STRING       single ticker
  startDateTime             DATETIME
  endDateTime               DATETIME
  eventTypes                ENUM []      ARRAY, multiple event types per request
                                         (TRADE, BID, ASK, etc., same enum as bars)

  includeConditionCodes     BOOL         exchange condition codes per tick
  includeNonPlottableEvents BOOL
  includeExchangeCodes      BOOL         which venue printed each tick
  includeBrokerCodes        BOOL
  includeRpsCodes           BOOL         reporting party side
  includeBicMicCodes        BOOL         BIC/MIC market identifier codes
  includeActionCodes        BOOL
  includeSpreadPrice        BOOL
  includeYield              BOOL
  maxDataPoints             INT32
  forcedDelay               BOOL
  returnEids                BOOL
```

`eventTypes` is an array (unlike `IntradayBarRequest`'s single `eventType`). You can request TRADE + BID + ASK in one call and get them all interleaved. The `type` field on each tick tells you which.

The `include*` booleans control how rich each tick's metadata is. For a basic price-and-size feed, all of them can stay false. For tick-level liquidity analysis (which venue, which broker), turn the relevant ones on.

### xbbg pattern

```python
ticks = blp.bdtick(
    ticker="AAPL US Equity",
    start_datetime="2026-04-30 09:30",
    end_datetime="2026-04-30 09:31",
    event_types=["TRADE", "BID", "ASK"],
    backend="pandas",
)
```

xbbg 1.x's `bdtick` takes `start_datetime` / `end_datetime` as
required positional-or-keyword args (no single-day shorthand like
`bdib`'s `dt=`), and `event_types` (plural, list), not the singular
`typ` used by `bdib`. Same `request_tz` / `output_tz` semantics.

Verified xbbg 1.1 return shape:

```
columns: [ticker, time, type, value, size]
dtypes:  ticker=str, time=timestamp[us, tz=UTC],
         type=str, value=float64, size=int64
```

Returns can be very large. A liquid stock has hundreds of thousands
of ticks per session. Filter or aggregate before persisting.

### Response shape

```
IntradayTickResponse:
  tickData:
    tickData (sequence, one entry per tick, yes, the name is repeated):
      [i] = {
        time:           datetime
        type:           string  (TRADE / BID / ASK / ...)
        value:          float   (price)
        size:           integer (volume for trades; quote size for bid/ask)
        conditionCodes: string  (only if includeConditionCodes=True)
        exchangeCode:   string  (only if includeExchangeCodes=True)
        ...other include* fields
      }
```

The repeated `tickData.tickData` naming is intentional. The outer is a sequence wrapper, the inner is the array of tick records. The Bloomberg-authored `IntradayTickRequests.py` parses this with `Message.__getitem__` rather than `toPy()` for performance on large responses.

## Common gotchas

- **Datetime objects, not strings (raw blpapi only).** Raw blpapi: pass `datetime.datetime(2026, 4, 28, 9, 30)`, not `"2026-04-28 09:30"`. Schema is strict on this. xbbg accepts strings and converts.
- **xbbg returns UTC-tagged timestamps; raw blpapi returns naive but exchange-local.** xbbg 1.x's `bdib`/`bdtick` `time` column is `datetime64[us, UTC]`, already timezone-aware UTC. Use `output_tz="exchange"` to relabel to the security's local exchange zone in the call. Raw blpapi returns the older shape: naive datetime that *means* exchange-local. If your downstream pipeline mixes the two, normalize explicitly.
- **140-day depth limit.** Asking for 1-minute bars from 6 months ago returns nothing or `NOT_AVAILABLE`. Plan around this. Periodic snapshot scripts that persist intraday data as it ages out are the typical workaround.
- **`gapFillInitialBar` matters for short ranges.** When the first bar of your window has no events, by default it's omitted. If you want a left-aligned series with the first bar present (even with NaN OHLC), set `gapFillInitialBar=True`.
- **Adjustment defaults follow DPDF.** Same as `HistoricalDataRequest`: by default the user's Terminal `DPDF<GO>` setting governs adjustment. Pin explicitly for reproducibility (see `references/historical.md` §"Adjustment overrides").
- **`SETTLE` event type only meaningful at session close.** Mid-session `eventType=SETTLE` returns nothing. For futures intraday workflows, use `TRADE` for daily activity and pull settle prices from a separate `bdh` call on `PX_SETTLE`.
- **`MID_PRICE` is computed mid, not a quoted mid.** It's the average of the contemporaneous bid and ask. For wide-spread or one-sided markets, this can be noisy or misleading.
- **Cross-venue tick requests.** `AAPL US Equity` returns trades from the US composite consolidated tape. To see venue-by-venue prints, use the primary exchange-coded ticker (`AAPL UW Equity` for NASDAQ) and `includeExchangeCodes=True`.
- **Single-security limit forces parallelism.** A 500-security intraday pull is 500 requests. Run them concurrently (with rate-limit awareness, Bloomberg has per-second request limits) rather than serially.

## Cross-references

- `references/historical.md`: adjustment overrides (same booleans), the partial-response pattern.
- `references/errors.md`: `NO_EVENT_TYPE` error (mandatory `eventType` / `eventTypes`), `NOT_AVAILABLE` for out-of-window queries.
- `references/subscriptions.md`: for *real-time* tick streaming (this file is for historical intraday only).
- `assets/schemas/schema_refdata.txt` §`Operation: IntradayBarRequest` and `Operation: IntradayTickRequest`: authoritative element list with full enum values.
- `assets/examples/snippets/requestresponse/IntradayBarRequests.py`: canonical bar parser using `Message.toPy()`.
- `assets/examples/snippets/requestresponse/IntradayTickRequests.py`: canonical tick parser using `Message.__getitem__`.
