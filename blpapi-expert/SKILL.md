---
name: blpapi-expert
description: 'Bloomberg API (blpapi) and xbbg expertise. Use this skill ANY time the user mentions Bloomberg, blpapi, xbbg, BDP/BDH/BDS, Bloomberg fields, FLDS, the Bloomberg Terminal as a data source, or uses Bloomberg-style tickers like "AAPL US Equity", "SPX Index", "EURUSD Curncy", "CL1 Comdty". Also trigger on yellow keys (Equity, Comdty, Curncy, Index, Govt, Corp, Mtge, Pfd), overrides (currency hedging, fundamental periods, pricing source, split/dividend adjustment), reference data, historical data, intraday bars, intraday ticks, real-time market data subscriptions, vol surfaces, OVDV, option chains sourced from Bloomberg, security lookup, and any Element-tree response parsing. Without this skill, Claude hallucinates field names, override names, request shapes, and Element parsing patterns: load it whenever Bloomberg is even plausibly the data source, not only when the user says the word "blpapi". Also load it before calling the local Bloomberg MCP tools (bdp, bdh, bds, intraday_bars, intraday_ticks, field_search, field_info, security_lookup).'
metadata:
  version: "1.3.0"
  last-reviewed: "2026-12-04"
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

`blpapi` can connect to non-Desktop sessions with other `SessionOptions`,
but everything here assumes Desktop; verify before extrapolating.

## Live tools: the local Bloomberg MCP server

If tools named `bdp`, `bdh`, `bds`, `intraday_bars`, `intraday_ticks`,
`field_search`, `field_info`, `security_lookup` and `usage` are
available (from the `blpapi-mcp` server in this repo's `mcp-server/`),
you can pull Bloomberg data directly instead of writing code.

**Call the tools when** the user wants an answer now: a snapshot, a
comparison, a short history, index members, "what's the field for X".
**Write code instead when** the user wants something repeatable or
large: a pipeline, a scheduled job, a backtest over many securities,
anything over the per-call caps, or output that has to be saved to a
file. The patterns below still apply to that code.

Using the tools well:

1. **Tickers need yellow keys** (`"AAPL US Equity"`, `"SPX Index"`).
   If unsure of a ticker, call `security_lookup` first.
2. **Never guess a field or override.** If a mnemonic is not one you
   are certain of, call `field_info` (confirms it exists, gives its
   type) or `field_search` (keyword search, like FLDS). The same goes
   for override names; `references/overrides.md` lists common ones.
3. **Overrides go in `overrides`** as a dict, using Bloomberg names:
   `{"EQY_FUND_CRNCY": "USD"}`, `{"BEST_FPERIOD_OVERRIDE": "1BF"}`. On
   `bdh` the same dict also takes request elements with canonical
   names: `{"currency": "EUR"}`, `{"adjustmentSplit": true}`,
   `{"nonTradingDayFillOption": "ALL_CALENDAR_DAYS"}`. Periodicity is
   its own `periodicity` argument.
4. **Pull only what the question needs.** Every call counts toward a
   daily data budget, and Bloomberg enforces its own limits. Prefer
   `bdp` over `bdh` for current values, WEEKLY or MONTHLY over DAILY
   for long windows, and bars over ticks. Ticks are for windows of
   minutes. Call `usage` if the user asks about consumption or after
   a refusal.
5. **Read the output shape.** `bdp` returns one row per security with
   one column per field. `bdh` returns one row per security and date.
   `bds` keeps Bloomberg's own column labels. Intraday times are in
   the ticker's exchange time zone unless `timezone` says otherwise.
   Check `security_errors` (bad ticker) and `no_data` (valid ticker,
   no values) before drawing conclusions, and say when a field came
   back empty. If `truncated` is true, say so and narrow the request.
6. **Refusals are guardrails, not outages.** A "per-call cap" or
   "Daily budget" error means nothing was sent to Bloomberg; split or
   narrow the request. A "Terminal running" error means the user needs
   to start or log in to the Terminal.
7. **Cite the source and check units.** Label numbers as Bloomberg
   values with the field mnemonic and as-of date or period, so the
   user can audit them. Units differ by field: on a live run
   `CUR_MKT_CAP` came back in raw currency units while
   `CRNCY_ADJ_MKT_CAP` came back in millions. Don't mix fields in one
   comparison without confirming their scale.
8. **The data is for the user's own use.** Don't propose sending it to
   third parties, publishing it, or exposing the server over a network.

Setup and registration for Claude Desktop and Claude Code:
`mcp-server/README.md` in the repo.

## Environment / setup

**One-command setup and validation.** On the machine that will run the
code, `python assets/setup.py` installs `blpapi` and `xbbg` if missing
and validates the whole path against the live Terminal (idempotent;
`--check` validates only; `pwsh assets/setup.ps1` on Windows;
`pip install -r assets/requirements.txt` for automation).

**Preflight probe.** Before writing or running blpapi/xbbg code, run
`python assets/preflight.py`. It reports Python / blpapi / xbbg
versions, checks the xbbg method surface and `Format` members, then
re-derives the live `bdp` / `bdh` / `bds` shapes and dtypes plus the
`SEMI_LONG` and Excel-alias behavior on the installed version. Shapes
drift between xbbg releases: trust the probe over any hardcoded shape
in these docs. It never hangs and degrades gracefully without a Terminal.

The same checks, done manually:

1. **Bloomberg Terminal running and logged in** on the same machine;
   the Desktop API session does not start otherwise. Default
   connection is `localhost:8194` (change only for unusual setups).
2. **Python packages.** Install:
   ```bash
   pip install --index-url=https://blpapi.bloomberg.com/repository/releases/python/simple/ blpapi
   pip install xbbg
   ```
   `blpapi` is **not** on PyPI: the `--index-url` flag is required.
   Skipping it is the most common cause of `ImportError: blpapi`.
   xbbg 1.6+ requires Python 3.11 or newer (pip on 3.10 silently
   installs the last 1.5.x) and links a compiled Rust extension
   against the Bloomberg C++ SDK (provided by `blpapi`).
3. **Print the xbbg version as the first step.** xbbg 1.x is a
   Rust-backed rewrite that diverges materially from 0.x (return
   shapes, default backend, endpoints, kwarg aliases), and the 1.x
   line ships often (1.2 through 1.8.1, current as of 2026-12-04,
   arrived within about six months). Within 1.x, the Excel-shorthand alias
   table (`Per`, `Currency`, `Days`, `Fill`, etc.) arrived in 1.2.0
   and is rejected as an unrecognized element on 1.1.x and older. Always:
   ```python
   import xbbg
   print(xbbg.__version__)
   ```
   References verified live on xbbg 1.1.0 and 1.4.6 (1.5 to 1.8 per
   the xbbg changelog) aim to hold across 1.x: they prefer **canonical
   element names** (`periodicitySelection="WEEKLY"`, `currency="EUR"`,
   `nonTradingDayFillOption="NON_TRADING_WEEKDAYS"`) over Excel
   aliases because canonical names work on every 1.x release.
4. **First-checks when something fails:**
   - `ImportError: No module named blpapi` → blpapi not installed
     (see step 2, the index URL is the usual fix)
   - `xbbg._core` import fails ("DLL load failed" / "cannot open
     shared object" / "Library not loaded") → xbbg can't find the
     Bloomberg C++ SDK shared library. Reinstall `blpapi` or set
     `BLPAPI_ROOT`; xbbg's error message lists the four fallbacks.
   - `BlpValidationError: Invalid argument: element '<X>' not found`
     (often preceded by `UserWarning: Unknown parameter '<X>' ...
     passing to Bloomberg`) → the kwarg isn't recognized by your xbbg
     version, e.g. an Excel alias on 1.1.x. Switch to canonical
     Bloomberg element names (run `xbbg.bschema(Service.REFDATA,
     Operation.HISTORICAL_DATA)` to enumerate valid elements).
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
    `fieldInfo` / `fieldSearch`), not a grep of these files.
  - `references/developer_guide.md` -- full Bloomberg Core Developer
    Guide (text-converted PDF, the 2016 edition). Don't read
    end-to-end; grep for the topic. Where it conflicts with the schema
    dumps, the schema dumps win.
- **Canonical examples** in `assets/examples/`: Bloomberg-authored
  Python examples, untouched. `assets/examples/README.md` indexes them
  by purpose.

Hallucinated field names are exactly the failure mode this skill
exists to prevent: consult the schemas and `//blp/apiflds` before
guessing.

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
  sync wrappers are auto-generated. The 0.x advice to drop to raw
  blpapi for streaming, instrument lookup, or schemas no longer
  applies: `blp.subscribe` / `asubscribe`, `blkp`, `bschema`, `bops`
  are all on the xbbg surface.
- **Drop to raw `blpapi`** only when:
  - you need custom `SessionOptions` (non-Desktop hosts/ports, custom
    auth, app-name identification)
  - you need precise control over the event loop or a specific
    `EventHandler` shape that xbbg's `Subscription` doesn't expose
  - you're integrating into a legacy `blpapi`-native pipeline and
    want shape parity
  - the operation isn't yet on the xbbg surface (rare in 1.x)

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
| Equity screening (BEQS) | `BeqsRequest` | `xbbg.blp.beqs` (returns a flattened tree; pivot) | `references/screens_portfolio_bql.md` |
| Portfolio data / BQL | `PortfolioDataRequest` / `//blp/bqlsvc` | `xbbg.blp.bport` / `bql` (BQL needs an API entitlement) | `references/screens_portfolio_bql.md` |
| Saved Bloomberg searches (BSRCH) | `ExcelGetGridRequest` on `//blp/exrsvc` | `xbbg.blp.bsrch` | (no dedicated ref, short surface) |
| Runtime schema introspection | per-service | `xbbg.blp.bschema` / `bops` | (use directly) |

Cross-cutting references (tickers, overrides, errors, derivatives) are
listed in the pointer table further down, load them when relevant.

## Canonical patterns

### xbbg: covers most analytical work

xbbg 1.x returns a **`narwhals.stable.v1.DataFrame` over a pyarrow
Table** by default; `backend=` also accepts `"pandas"`, `"polars"`,
`"pyarrow"`, `"duckdb"` and others. For most analyst pipelines,
request pandas explicitly so downstream code (`.iloc`, pandas
accessors, matplotlib, etc.) just works:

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

Default `format=Format.LONG` for every endpoint. Shape (security column
`ticker` warns on xbbg 1.8+; `configure(key_column="security")` renames
it `security`, the default from the next major release):

| Endpoint | Default columns | Notes |
|---|---|---|
| `bdp` | `[ticker, field, value]` | `value` dtype is **mix-dependent** under `LONG` (verified xbbg 1.1.0 and 1.4.6): all-numeric field set → `float64`; any string field in the request → whole column becomes a string dtype (`object` on pandas 2, `str` on pandas 3) with numbers as strings. Use `Format.LONG_TYPED` for stable typing |
| `bdh` | `[ticker, date, field, value]` | `date` is `date32[day]` in Arrow, Python `date` objects (dtype `object`) under pandas; `value` is **already double** (typed) |
| `bds` | `[ticker, field, <Bloomberg-verbatim-subfield>]` | Bulk subfield columns preserve Bloomberg labels (spaces, case) |
| `bdib` | `[ticker, time, open, high, low, close, volume, numEvents]` (1.4.6 appends `value`) | `time` is `datetime64[us, UTC]`, UTC-tagged, not naive |
| `bdtick` | `[ticker, time, type, value, size]` | `time` is `timestamp[us, tz=UTC]` |

Format and layout toggles for analyst workflows:

```python
from xbbg.services import Format

# Typed columns: value splits into value_f64/i64/str/bool/date/ts/time.
# Use this whenever a request mixes numeric and string fields.
df = blp.bdp("AAPL US Equity", ["PX_LAST", "NAME"],
             format=Format.LONG_TYPED, backend="pandas")

# LONG_WITH_METADATA: keeps one value column and adds a dtype column.
df = blp.bdp("AAPL US Equity", "PX_LAST",
             format=Format.LONG_WITH_METADATA, backend="pandas")

# Wide layout (fields as columns). Format.SEMI_LONG does this on
# current xbbg (verified 1.4.6: [ticker, date, PX_LAST, PX_VOLUME],
# RangeIndex) but was a no-op on 1.1.x (same long shape as LONG).
# An explicit pivot works on every version; preflight.py reports
# what SEMI_LONG does on yours.
long = blp.bdh("SPX Index", ["PX_LAST", "PX_VOLUME"],
               start_date="2024-01-01", backend="pandas")
wide = long.pivot(index="date", columns="field", values="value")
```

### Defensive probe (always run on a new endpoint or after upgrade)

Before building parsing logic on top of any xbbg call, print the
result's actual shape (types differ across versions and backends):

```python
df = blp.bdp("AAPL US Equity", ["PX_LAST"], backend="pandas")
print(type(df), df.columns.tolist(), df.dtypes.to_dict())
print(df.head(3))
```

This is the single most reliable way to catch a version-specific
shape change before it corrupts downstream calculations.
`assets/preflight.py` runs this probe across `bdp`/`bdh`/`bds` (plus
the `SEMI_LONG` and Excel-alias checks) in one shot.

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
| EQS screens, PORT portfolios, BQL, ASKBB | `references/screens_portfolio_bql.md` |
| Request element / enum / datatype uncertain | `assets/schemas/schema_<service>.txt` |
| Reference-data field or override *name* existence uncertain | runtime `//blp/apiflds` (`bflds` / `fieldInfo` / `fieldSearch`); the static dumps don't list field names |
| Installed versions, live shapes, or alias support in doubt | run `assets/preflight.py` |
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

- **xbbg `bdp` value dtype is mix-dependent under default `Format.LONG`.**
  Verified on xbbg 1.1.0 and 1.4.6: an all-numeric field set
  (`PX_LAST`, or `PX_LAST` + `VOLUME`) comes back already typed
  `float64`; add *any* string field (e.g. `NAME`) and the shared
  `value` column collapses to a string dtype (`object` on pandas 2,
  `str` on pandas 3), numbers rendered as strings (`'304.7'`). So the
  same numeric field can be float in one call and string in another.
  Robust fixes: split the request by type, or pass
  `format=Format.LONG_TYPED` for typed `value_f64` / `value_i64` /
  `value_str` / `value_bool` / `value_date` / `value_ts` columns
  regardless of mix (1.5+ adds `value_time` for time-only fields). (`bdh`'s `value` is always typed `double`.)

- **Excel-shorthand kwargs need xbbg 1.2.0+.** `Per="W"`,
  `Currency="EUR"`, `Days="W"`, `Fill="P"` map to canonical elements
  via an alias table on 1.2.0 and later; on 1.1.x and older they are
  rejected as unrecognized elements. Canonical names
  (`periodicitySelection="WEEKLY"`, `currency="EUR"`,
  `nonTradingDayFillOption="NON_TRADING_WEEKDAYS"`,
  `nonTradingDayFillMethod="PREVIOUS_VALUE"`) work everywhere; when
  unsure of one, `xbbg.bschema(Service.REFDATA,
  Operation.HISTORICAL_DATA)` enumerates valid elements.

- **Bulk-field subfield columns are Bloomberg-verbatim.** `bds("SPX
  Index", "INDX_MEMBERS")` returns `[ticker, field, "Member Ticker and
  Exchange Code"]`; inspect `df.columns` rather than `.iloc[:, 0]`.

- **Date format depends on the request type.**
  `HistoricalDataRequest` wants `"YYYYMMDD"` strings (raw blpapi);
  xbbg accepts `"YYYY-MM-DD"` and translates. Intraday requests use
  `datetime.datetime` objects (or ISO strings via xbbg).

- **Intraday timestamps are UTC-tagged, not naive.** xbbg 1.x's
  `bdib` and `bdtick` return `datetime64[us, UTC]` (raw blpapi returns
  naive exchange-local). Pass `output_tz="exchange"` in the call (gives
  e.g. `America/New_York`), or `.dt.tz_convert(...)` afterwards.

- **Partial responses are normal (raw blpapi).** Multi-security
  requests deliver `PARTIAL_RESPONSE` events first; drain until
  `Event.RESPONSE`. xbbg handles this internally.

- **Per-field errors ≠ request failures.** A `fieldExceptions` entry
  inside an otherwise-valid `securityData` means *that one field* failed
  for *that one security*, usually "Field Not Applicable for Security".
  The rest of the response is valid. See `references/errors.md`.

- **Verify field and override names at runtime, not by guessing.**
  Bloomberg names look guessable but surprise you (`PX_LAST` on
  refdata vs `LAST_PRICE` on mktdata are different things). The
  static schema dumps cover request elements, enums, and the
  real-time `mktdata` field list, not the reference-data field
  dictionary or override names: confirm those via `//blp/apiflds`
  (`xbbg.blp.bflds` / `fieldInfo` / `fieldSearch`).

- **`openService` before `getService` (raw blpapi only).** The order
  is always `start()` → `openService(name)` → `getService(name)`.
