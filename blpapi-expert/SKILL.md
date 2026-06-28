---
name: blpapi-expert
description: 'Bloomberg API (blpapi) and xbbg expertise. Use this skill ANY time the user mentions Bloomberg, blpapi, xbbg, BDP/BDH/BDS, Bloomberg fields, FLDS, the Bloomberg Terminal as a data source, or uses Bloomberg-style tickers like "AAPL US Equity", "SPX Index", "EURUSD Curncy", "CL1 Comdty". Also trigger on yellow keys (Equity, Comdty, Curncy, Index, Govt, Corp, Mtge, Pfd), overrides (currency hedging, fundamental periods, pricing source, split/dividend adjustment), reference data, historical data, intraday bars, intraday ticks, real-time market data subscriptions, vol surfaces, OVDV, option chains sourced from Bloomberg, security lookup, and any Element-tree response parsing. Without this skill, Claude hallucinates field names, override names, request shapes, and Element parsing patterns: load it whenever Bloomberg is even plausibly the data source, not only when the user says the word "blpapi".'
---

# blpapi-expert

The Bloomberg API is large and full of subtle distinctions that flatten
into hallucination if you wing it. Read the relevant references in this
skill before writing code; don't guess field names, override names, or
response shapes.

## Non-goals

This skill is scoped to the **Desktop API** (Bloomberg Terminal-attached
local sessions). If the user's task is about any of the following,
say so and ask whether they want to adapt the patterns or use a
different reference: the canonical patterns here will not apply
cleanly:

- **B-PIPE / Server API / Platform**: server-side enterprise feeds
  with a different session model and entitlement layer
- **EMSX**: execution and order management
- **Bloomberg Data License (BDLP)**: bulk file delivery, separate
  from blpapi entirely
- **DAPI / Excel COM automation**: `=BDP(...)` Excel formulas
  driven by the Bloomberg Add-in, no Python

`blpapi` can technically connect to non-Desktop sessions with different
`SessionOptions`, but the patterns and references here assume Desktop.
Don't extrapolate without verifying.

## Environment / setup

Preflight before writing or running blpapi code:

1. **Bloomberg Terminal running and logged in** on the same machine.
   Without an authenticated terminal, the Desktop API session does
   not start.
2. **Python packages.** Install:
   ```bash
   pip install --index-url=https://blpapi.bloomberg.com/repository/releases/python/simple/ blpapi
   pip install xbbg
   ```
   `blpapi` is **not** on PyPI: the `--index-url` flag is required.
   Skipping it is the most common cause of `ImportError: blpapi`.
   xbbg 1.x requires Python 3.10+ and links a compiled Rust extension
   against the Bloomberg C++ SDK (provided by the `blpapi` package).
3. **Default connection** is `localhost:8194`. Change only if the user
   has a custom setup (uncommon for analyst desktops).
4. **Print the xbbg version as the first step.** xbbg 1.x materially
   diverges from 0.x (return shapes, default backend, available
   endpoints, kwarg aliases). Within the 1.x line, behavior also
   shifted between 1.0, 1.1, and 1.2: most notably the Excel-shorthand
   alias table (`Per`, `Currency`, `Days`, `Fill`, etc.) was added
   in 1.2.0 and **does not exist on 1.1.x**, where those kwargs are
   rejected as an unrecognized element. Always:
   ```python
   import xbbg
   print(xbbg.__version__)
   ```
   The references in this skill assume xbbg 1.1+ unless stated and
   prefer **canonical Bloomberg element names** (e.g.
   `periodicitySelection="WEEKLY"`, `currency="EUR"`,
   `nonTradingDayFillOption="NON_TRADING_WEEKDAYS"`) over Excel
   aliases for cross-version safety.
5. **First-checks when something fails:**
   - `ImportError: No module named blpapi` → blpapi not installed
     (see step 2, the index URL is the usual fix)
   - `xbbg._core` import fails ("DLL load failed" / "cannot open
     shared object" / "Library not loaded") → xbbg can't find the
     Bloomberg C++ SDK shared library. Reinstall `blpapi` or set
     `BLPAPI_ROOT`; xbbg's error message lists the four fallbacks.
   - A validation error naming an element that is "not found" (an
     unrecognized kwarg/element name) → the kwarg isn't recognized by
     your xbbg version, often an Excel alias on a pre-1.2.0 build.
     Switch to canonical Bloomberg element names (run
     `xbbg.bschema(Service.REFDATA, Operation.HISTORICAL_DATA)` to
     enumerate valid elements for that operation).
   - Session fails to start → Terminal not running, not logged in, or
     port 8194 blocked by firewall.
   - `Failed to open //blp/<service>` → entitlement issue; confirm
     the user can pull the same data via the Bloomberg Excel Add-in.
   - All requests time out (raw blpapi only) → check `nextEvent`
     timeout and that you're draining events until `Event.RESPONSE`,
     not stopping at `PARTIAL_RESPONSE`.

## How to use this skill

Two-tier reference design:

- **Distilled topic references** in `references/`: short, hand-curated.
  Load the one matching the user's question. The pointer table below
  tells you which.
- **Deep fallback** when a distilled reference falls short:
  - `assets/schemas/` -- machine-generated schema dumps. Authoritative
    for every request type, element, datatype, and enum each service
    exposes, plus the real-time `mktdata` field list. They do NOT
    enumerate the reference-data field dictionary (BDP/BDH/BDS
    mnemonics like `PX_LAST`) or valid override names; to verify those,
    query the runtime `//blp/apiflds` service (`xbbg.blp.bflds` /
    `fieldInfo` / `fieldSearch`), not a grep of these files. If the
    folder only contains a README, the dumps haven't been generated
    yet; say so and proceed with your best understanding rather than
    fabricating field names.
  - `references/developer_guide.md` -- full Bloomberg Core Developer
    Guide (text-converted PDF, the 2016 edition). Don't read
    end-to-end; grep for the topic. Where it conflicts with the schema
    dumps, the schema dumps win.
- **Canonical examples** in `assets/examples/`: Bloomberg-authored
  Python examples, untouched. `assets/examples/README.md` indexes them
  by purpose.

When uncertain whether a request element exists or is spelled
correctly, consult the schemas; when uncertain whether a data field or
override name exists, query the runtime `//blp/apiflds` service (the
static dumps don't list reference-data field names). Hallucinated field
names are exactly the failure mode this skill exists to prevent.

## Wrapper choice: xbbg vs raw blpapi

Bloomberg's Python SDK is `blpapi`. `xbbg` 1.x is a Rust-backed,
async-first client that covers BDP/BDH/BDS-style work *and* most of
what previously required raw blpapi (subscriptions, instrument
lookup, schema introspection, equity screening, portfolio data,
field search, technical analysis, BQL). Pick by use case:

- **Default to `xbbg`** for almost everything: point-in-time fields,
  historical time series, bulk fields, intraday bars, intraday ticks,
  real-time subscriptions, security lookup, schema queries, BEQS
  screens, portfolio data. xbbg 1.x exposes both sync (`blp.bdp`,
  `blp.bdh`, …) and native-async (`blp.abdp`, `blp.abdh`, …) variants;
  sync wrappers are auto-generated.
- **Drop to raw `blpapi`** only when:
  - you need custom `SessionOptions` (non-Desktop hosts/ports, custom
    auth, app-name identification)
  - you need precise control over the event loop or a specific
    `EventHandler` shape that xbbg's `Subscription` doesn't expose
  - you're integrating into a legacy `blpapi`-native pipeline and
    want shape parity
  - the operation isn't yet on the xbbg surface (rare in 1.x)

```python
# Default (almost everything)
from xbbg import blp

# Raw (custom session options, blpapi-native event handlers)
import blpapi
```

The 0.x guidance "drop to raw blpapi for streaming / instrument
lookup / schemas" no longer applies in 1.x. `blp.subscribe` /
`blp.asubscribe`, `blp.blkp`, `blp.bschema`, `blp.bops` are all on
the xbbg surface.

## Decision tree: what request type?

Map the user's question to a request type, then to a reference file:

| User's question | Request type | Wrapper | Reference |
|---|---|---|---|
| Snapshot of current/static fields | `ReferenceDataRequest` | `xbbg.blp.bdp` | `references/reference_data.md` |
| Historical time series | `HistoricalDataRequest` | `xbbg.blp.bdh` | `references/historical.md` |
| Bulk / array fields (option chain, holders, index members) | `ReferenceDataRequest` w/ bulk field | `xbbg.blp.bds` | `references/reference_data.md` |
| Intraday bars (e.g. 5-min OHLCV) | `IntradayBarRequest` | `xbbg.blp.bdib` | `references/intraday.md` |
| Tick data (every print) | `IntradayTickRequest` | `xbbg.blp.bdtick` | `references/intraday.md` |
| Real-time streaming | subscription on `//blp/mktdata` | `xbbg.blp.subscribe` / `asubscribe` | `references/subscriptions.md` |
| Field metadata / FLDS-style search | request on `//blp/apiflds` | `xbbg.blp.bflds` / `fieldInfo` / `fieldSearch` | `assets/schemas/schema_apiflds.txt` + `assets/examples/ApiFieldsExample.py` |
| Security lookup / autocomplete | request on `//blp/instruments` | `xbbg.blp.blkp` | `assets/examples/SecurityLookupExample.py` |
| Equity screening (BEQS) | `BeqsRequest` | `xbbg.blp.beqs` | `assets/schemas/schema_refdata.txt` |
| Portfolio data | `PortfolioDataRequest` | `xbbg.blp.bport` | `assets/schemas/schema_refdata.txt` |
| Saved Bloomberg searches (BSRCH) | `ExcelGetGridRequest` on `//blp/exrsvc` | `xbbg.blp.bsrch` | (no dedicated ref, short surface) |
| Runtime schema introspection | per-service | `xbbg.blp.bschema` / `bops` | (use directly) |

Cross-cutting references (tickers, overrides, errors, derivatives) are
listed in the pointer table further down, load them when relevant.

## Canonical patterns

### xbbg: covers most analytical work

xbbg 1.x returns a **`narwhals.stable.v1.DataFrame` over a pyarrow
Table** by default. For most analyst pipelines, request the pandas
backend explicitly so downstream code (`.iloc`, pandas accessors,
matplotlib, etc.) just works:

```python
from xbbg import blp

# Snapshot: current values for fields. backend='pandas' returns
# a real pandas.DataFrame; the default is narwhals.
df = blp.bdp(
    tickers=["AAPL US Equity", "MSFT US Equity"],
    flds=["PX_LAST", "VOLUME", "EQY_FUND_CRNCY"],
    backend="pandas",
)

# Historical time series: canonical Bloomberg element names
# (Excel aliases like Per='W' are 1.2+ only; not on 1.1.x).
df = blp.bdh(
    tickers="SPX Index",
    flds="PX_LAST",
    start_date="2020-01-01",
    end_date="2025-01-01",
    periodicitySelection="WEEKLY",  # DAILY / WEEKLY / MONTHLY / ...
    backend="pandas",
)

# Bulk field: returns one row per array element. Bulk subfield
# column names are preserved verbatim from Bloomberg (often with
# spaces, e.g. "Member Ticker and Exchange Code").
members = blp.bds("SPX Index", "INDX_MEMBERS", backend="pandas")
```

### Default response shape: long format, mixed typing

Default `format=Format.LONG` for every endpoint. Shape:

| Endpoint | Default columns | Notes |
|---|---|---|
| `bdp` | `[ticker, field, value]` | `value` is **string-typed** under `LONG`, coerce with `float()` or use `Format.LONG_TYPED` |
| `bdh` | `[ticker, date, field, value]` | `date` is `date32[day]` (Arrow); `value` is **already double** (typed) |
| `bds` | `[ticker, field, <Bloomberg-verbatim-subfield>]` | Bulk subfield columns preserve Bloomberg labels (spaces, case) |
| `bdib` | `[ticker, time, open, high, low, close, volume, numEvents]` | `time` is `datetime64[us, UTC]`, UTC-tagged, not naive |
| `bdtick` | `[ticker, time, type, value, size]` | `time` is `timestamp[us, tz=UTC]` |

Two ergonomic toggles for analyst workflows:

```python
from xbbg.services import Format

# Typed columns: value splits into value_f64/i64/str/bool/date/ts
df = blp.bdp("AAPL US Equity", ["PX_LAST", "VOLUME"],
             format=Format.LONG_TYPED, backend="pandas")

# Wider shape (ticker + date as index, fields as columns) for
# single-ticker time series, closest to 0.x behavior.
df = blp.bdh("SPX Index", "PX_LAST",
             start_date="2024-01-01",
             format=Format.SEMI_LONG, backend="pandas")
```

### Defensive probe (always run on a new endpoint or after upgrade)

Before building parsing logic on top of any xbbg call, print the
result's actual shape, return types differ across xbbg versions,
formats, and backends:

```python
df = blp.bdp("AAPL US Equity", ["PX_LAST"], backend="pandas")
print(type(df), df.columns.tolist(), df.dtypes.to_dict())
print(df.head(3))
```

This is the single most reliable way to catch a version-specific
shape change before it corrupts downstream calculations.

xbbg accepts Bloomberg field overrides as keyword arguments
(UPPERCASE names like `EQY_FUND_CRNCY`, `FUND_PER`, `VWAP_START_TIME`).
The catalog lives in `references/overrides.md`.

### Raw blpapi: synchronous / blocking

```python
import blpapi

opts = blpapi.SessionOptions()
opts.setServerHost("localhost")  # Desktop API default
opts.setServerPort(8194)         # Desktop API default

session = blpapi.Session(opts)
if not session.start():
    raise RuntimeError("Failed to start session, is the Bloomberg Terminal running?")
try:
    if not session.openService("//blp/refdata"):
        raise RuntimeError("Failed to open //blp/refdata")
    service = session.getService("//blp/refdata")  # always openService BEFORE getService

    request = service.createRequest("ReferenceDataRequest")
    request.append("securities", "AAPL US Equity")
    request.append("fields", "PX_LAST")
    session.sendRequest(request)

    while True:                                 # drain events
        event = session.nextEvent(500)
        for msg in event:
            ...                                 # parse Element tree (next section)
        if event.eventType() == blpapi.Event.RESPONSE:
            break                               # stop ONLY on RESPONSE, not PARTIAL_RESPONSE
finally:
    session.stop()
```

### Raw blpapi: async / event-handler (subscriptions)

```python
import blpapi

class Handler:
    def processEvent(self, event, session):
        for msg in event:
            ...  # dispatch on event.eventType(): SUBSCRIPTION_DATA, SUBSCRIPTION_STATUS, ...
        return True

session = blpapi.Session(blpapi.SessionOptions(), Handler())
# Start and open the service synchronously, THEN subscribe. Data still
# arrives asynchronously via the handler; only setup is blocking. This
# avoids the race where you subscribe before //blp/mktdata is open.
if not session.start():
    raise RuntimeError("Failed to start session")
if not session.openService("//blp/mktdata"):
    raise RuntimeError("Failed to open //blp/mktdata")
# Build a SubscriptionList and call session.subscribe(...). See
# references/subscriptions.md. (If you start fully async with
# startAsync(), subscribe only after the handler sees SessionStarted
# and the service's ServiceOpened event, not immediately.)
```

Don't mix the two flavors: calling `session.nextEvent()` after
passing an `EventHandler` to the constructor raises.

## Element-tree parsing

A Bloomberg `Message` is a tree of `Element` objects, not a dict.
Three rules prevent most parsing bugs:

1. **Check before you read.** Use `msg.hasElement("name")` before
   `msg.getElement("name")`. Bloomberg returns sparse responses; fields
   may be absent for valid reasons (not applicable, partial response,
   per-security or per-field error).

2. **Use typed accessors.** Don't rely on a generic `.getValue()`:
   - `getElementAsString(name)`
   - `getElementAsFloat(name)`
   - `getElementAsInteger(name)`
   - `getElementAsDatetime(name)`
   - `getElementAsBool(name)`

3. **Arrays use `numValues()` then `getValueAsElement(i)`.** Bulk
   fields, security lists, error lists are all sequences. Iterate by
   index.

```python
sec_array = msg.getElement("securityData")
for i in range(sec_array.numValues()):
    sec = sec_array.getValueAsElement(i)
    ticker = sec.getElementAsString("security")
    if sec.hasElement("securityError"):
        continue                          # whole security failed; log/skip
    fields = sec.getElement("fieldData")
    if fields.hasElement("PX_LAST"):
        px = fields.getElementAsFloat("PX_LAST")
```

### The two response shapes (the most common Claude error)

`ReferenceDataRequest` and `HistoricalDataRequest` both wrap their
data in `securityData`, but the shape *inside* `fieldData` is
fundamentally different. Claude routinely conflates them.

**`ReferenceDataRequest`**: `fieldData` is a flat record of
{field-name: value}, one record per security:

```
securityData (sequence, one entry per security)
  [i] = {
    security:  "AAPL US Equity",
    fieldData: { PX_LAST: 195.2, VOLUME: 12_000_000, EQY_FUND_CRNCY: "USD" }
  }
```

Access pattern: `securityData[i].fieldData.PX_LAST`.

**`HistoricalDataRequest`**: `fieldData` is itself a sequence, one
entry per date, each entry carrying that date's values:

```
securityData (sequence, one entry per security)
  [i] = {
    security:  "AAPL US Equity",
    fieldData: [
      { date: 2024-01-02, PX_LAST: 184.5 },
      { date: 2024-01-03, PX_LAST: 186.0 },
      ...
    ]
  }
```

Access pattern: `securityData[i].fieldData[j].PX_LAST`.

If you're iterating `fieldData` for a reference request, or treating
it as flat for a historical request, you've crossed the wires.

`IntradayBarRequest` / `IntradayTickRequest` use yet another wrapper
(`barData.barTickData[i]`, `tickData.tickData[i]`), see
`references/intraday.md`.

## Pointer table: when to load each reference

Don't load reference files preemptively. Load them when the user's
question hits one of these triggers:

| When this is true... | Load this |
|---|---|
| Override mentioned (currency, period, adjustment, pricing source) | `references/overrides.md` |
| Historical time series | `references/historical.md` |
| Intraday bars or ticks | `references/intraday.md` |
| Point-in-time / static / bulk fields | `references/reference_data.md` |
| Real-time streaming | `references/subscriptions.md` |
| Ticker formatting ambiguous, yellow key uncertain | `references/tickers_yellow_keys.md` |
| Response handling, partial responses, errors, retries | `references/errors.md` |
| Vol surface, option chains, Greeks, futures chain | `references/derivatives.md` |
| Request element / enum / datatype uncertain | `assets/schemas/schema_<service>.txt` |
| Reference-data field or override *name* existence uncertain | runtime `//blp/apiflds` (`bflds` / `fieldInfo` / `fieldSearch`); the static dumps don't list field names |
| None of the above resolves it | `references/developer_guide.md` (grep, don't read end-to-end) |

## Top gotchas

- **Yellow keys are required, not optional.** `"AAPL"` is not a valid
  Bloomberg ticker; `"AAPL US Equity"` is. Always include the suffix
  (Equity, Comdty, Curncy, Index, Govt, Corp, Mtge, Pfd, Muni, M-Mkt).
  US equities also need an exchange code: `"AAPL US Equity"` (US
  composite, default), `"AAPL UW Equity"` (NASDAQ), `"AAPL UN Equity"`
  (NYSE). See `references/tickers_yellow_keys.md` if uncertain.

- **xbbg 1.x default backend is narwhals.** Calling `.iloc` or other
  pandas-only accessors on the default return raises `AttributeError`.
  Pass `backend="pandas"` for pipelines that expect pandas, or use
  `set_backend("pandas")` once at startup.

- **xbbg `bdp` returns string values under default `Format.LONG`**:
  `df.value` is dtype `string`, even for numeric fields like
  `PX_LAST`. Either coerce with `float()`/`pd.to_numeric` per cell, or
  use `format=Format.LONG_TYPED` to get typed `value_f64` /
  `value_i64` / `value_str` / `value_bool` / `value_date` / `value_ts`
  columns. `bdh`'s `value` column is **already typed** as `double`
  under default, different default behavior between the two.

- **xbbg 1.1.x rejects Excel-shorthand kwargs.** `Per="W"`,
  `Currency="EUR"`, `Days="W"`, `Fill="P"` are rejected on 1.1.x as
  unrecognized elements (the kwarg name is not on the request schema).
  The alias table was added in 1.2.0. Use canonical Bloomberg element
  names
  (`periodicitySelection="WEEKLY"`, `currency="EUR"`,
  `nonTradingDayFillOption="NON_TRADING_WEEKDAYS"`,
  `nonTradingDayFillMethod="PREVIOUS_VALUE"`). When unsure of the
  canonical name, call `xbbg.bschema(Service.REFDATA,
  Operation.HISTORICAL_DATA)` to enumerate valid elements.

- **Bulk-field subfield columns are Bloomberg-verbatim.** `bds("SPX
  Index", "INDX_MEMBERS")` returns columns `[ticker, field, "Member
  Ticker and Exchange Code"]`, that third column name has spaces
  and matches the Terminal label. Don't `.iloc[:, 0]` blindly;
  inspect `df.columns` first.

- **Date format depends on the request type.**
  `HistoricalDataRequest` wants `"YYYYMMDD"` strings (raw blpapi);
  xbbg accepts `"YYYY-MM-DD"` and translates. Intraday requests use
  `datetime.datetime` objects (or ISO strings via xbbg).

- **Intraday timestamps are UTC-tagged, not naive.** xbbg 1.x's
  `bdib` and `bdtick` return `datetime64[us, UTC]`, different from
  the naive-but-exchange-local convention raw blpapi uses. Convert
  via `.dt.tz_convert(...)` if your pipeline needs exchange-local
  time. Use `request_tz="exchange"` / `output_tz="..."` to control
  this in the call rather than after the fact.

- **Partial responses are normal (raw blpapi).** Drain events until
  `Event.RESPONSE`; `Event.PARTIAL_RESPONSE` arrives first for
  multi-security requests. Don't break on the first event. xbbg
  handles this internally.

- **Per-field errors ≠ request failures.** A `fieldExceptions` entry
  inside an otherwise-valid `securityData` means *that one field* failed
  for *that one security*, usually "Field Not Applicable for Security".
  The rest of the response is valid. See `references/errors.md`.

- **Bloomberg Terminal must be running and logged in** for the Desktop
  API. The session won't start otherwise. Default connection is
  `localhost:8194`; only change those if the user has an unusual setup.

- **Verify field and override names at runtime, not by guessing.**
  Bloomberg field names look guessable but routinely surprise you:
  e.g., `PX_LAST` (refdata service) vs `LAST_PRICE` (mktdata service)
  refer to different things. The static schema dumps enumerate request
  elements, datatypes, enums, and the real-time `mktdata` field list,
  but NOT the reference-data field dictionary or override names. To
  confirm a BDP/BDH/BDS field or an override name exists, query the
  runtime `//blp/apiflds` service (`xbbg.blp.bflds` / `fieldInfo` /
  `fieldSearch`) or `xbbg.bschema(...)`. The `mktdata` dump is the one
  static file you can grep for a (real-time) field name.

- **`openService` before `getService` (raw blpapi only).**
  `getService` raises if the service isn't open. The order is always
  `start()` → `openService(name)` → `getService(name)` → build
  request.

- **xbbg returns DataFrames, raw blpapi returns Element trees.** Don't
  mix them. If the rest of the user's pipeline is pandas, stay in
  xbbg with `backend="pandas"`.
