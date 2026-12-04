# Historical Data Requests

Time-series data via `HistoricalDataRequest` against `//blp/refdata`. The natural xbbg call is `blp.bdh()`. Most user questions about "5-year weekly closes", "monthly fundamentals over the cycle", or "daily prices adjusted for splits" land here.

Sources: `schema_refdata.txt` §`Operation: HistoricalDataRequest` (authoritative); `developer_guide.md` §15.4 (BDH parameter ↔ Element mapping); `assets/examples/snippets/requestresponse/HistoricalDataRequest.py` (Bloomberg-authored).

## Request shape (authoritative, from schema)

```
HistoricalDataRequest:
  securities                  STRING []      yellow-keyed Bloomberg tickers
  fields                      STRING []      Bloomberg field mnemonics
  startDate                   STRING         "YYYYMMDD" raw blpapi; "YYYY-MM-DD" via xbbg
  endDate                     STRING         same format as startDate

  periodicitySelection        ENUM           DAILY | WEEKLY | MONTHLY | QUARTERLY | SEMI_ANNUALLY | YEARLY
  periodicityAdjustment       ENUM           ACTUAL | CALENDAR | FISCAL

  currency                    STRING         3-letter ISO; FX-translates response values
  pricingOption               ENUM           PRICING_OPTION_PRICE | PRICING_OPTION_YIELD
  overrideOption              ENUM           OVERRIDE_OPTION_CLOSE | OVERRIDE_OPTION_GPA

  nonTradingDayFillOption     ENUM           NON_TRADING_WEEKDAYS | ALL_CALENDAR_DAYS | ACTIVE_DAYS_ONLY
  nonTradingDayFillMethod     ENUM           PREVIOUS_VALUE | NIL_VALUE | NEXTDAY_VALUE
  calendarCodeOverride        STRING         two-character CDR<GO> calendar code
  calendarOverridesInfo       SEQUENCE       multi-calendar union/intersection (rare)

  adjustmentFollowDPDF        BOOL           if TRUE (default), the three below are ignored
  adjustmentNormal            BOOL           regular cash dividend adjustment
  adjustmentAbnormal          BOOL           special / capital-event adjustment
  adjustmentSplit             BOOL           split / spin-off / stock-dividend adjustment

  maxDataPoints               INT32          cap response length
  returnRelativeDate          BOOL
  returnEids                  BOOL
  returnDataIndicator         BOOL
  returnFundamentalPeriodicDateFormat BOOL
  forcedDelay                 BOOL

  overrides                   FieldOverride []  see references/overrides.md
```

`startDate` and `endDate` are typed STRING in the schema, not DATETIME, Bloomberg parses them server-side. Required for any meaningful request (the schema marks them optional, but a request with neither will fail or return nothing useful).

## Canonical xbbg pattern

xbbg 1.x: use **canonical Bloomberg element names** as kwargs. They
work on every 1.x release. Excel-shorthand aliases (`Per`, `Currency`,
`Days`, `Fill`) exist from 1.2.0 on; on 1.1.x and older they are
rejected as an unrecognized element.

```python
from xbbg import blp

# 5-year weekly closes, canonical names, pandas backend.
df = blp.bdh(
    tickers="SPX Index",
    flds="PX_LAST",
    start_date="2021-04-30",
    end_date="2026-04-30",
    periodicitySelection="WEEKLY",   # DAILY / WEEKLY / MONTHLY / ...
    backend="pandas",
)
```

xbbg accepts `start_date` and `end_date` in `"YYYY-MM-DD"` form and translates to Bloomberg's expected `"YYYYMMDD"`. Raw blpapi requires `"YYYYMMDD"` directly:

```python
request.set("startDate", "20210430")  # not "2021-04-30"
request.set("endDate",   "20260430")
```

This is a recurring trip-up when switching between layers.

## Default response shape: long format

`bdh` returns four columns under the default `Format.LONG`:

```
ticker            date         field      value
SPX Index         2026-03-02   PX_LAST    264.72
SPX Index         2026-03-03   PX_LAST    263.75
...
```

Unlike `bdp`, `bdh`'s `value` column is **already typed** as `double`
under default `LONG`, no per-cell coercion needed for numeric
fields. `date` is `date32[day]` (pyarrow date type) under narwhals;
under `backend="pandas"` it surfaces as a Python date object
(dtype `object`).

For the older 0.x-style wide MultiIndex layout (one column per
`(ticker, field)` pair, indexed by date), pivot the long result.
`format=Format.SEMI_LONG` gives fields-as-columns on current xbbg
(verified 1.4.6: `[ticker, date, <one column per field>]` with a
RangeIndex, `ticker` and `date` staying as columns) but was a no-op on
1.1.x (byte-identical to `LONG`, verified). Pivoting the long result
works on every version; run `assets/preflight.py` to confirm what
`SEMI_LONG` does on yours. On xbbg 1.5+, `SEMI_LONG` date and time
field columns are typed (Date32, Time64, or UTC timestamps) rather than
text. On 1.8+ the `ticker` column can be `security` instead (see the
`key_column` note in SKILL.md).

```python
from xbbg.services import Format

df_long = blp.bdh(["SPX Index", "RTY Index"], "PX_LAST",
                  start_date="2021-04-30", end_date="2026-04-30",
                  periodicitySelection="WEEKLY", backend="pandas")
df_wide = df_long.pivot(index="date", columns=["ticker", "field"],
                        values="value")
```

## Periodicity: two interacting elements

`periodicitySelection` picks the bucket size (daily / weekly / monthly / quarterly / semi-annually / yearly). `periodicityAdjustment` picks how the buckets align, ACTUAL (calendar dates as-is), CALENDAR (align to standard calendar boundaries), or FISCAL (align to the issuer's fiscal year). Default is CALENDAR.

The ACTUAL vs CALENDAR distinction matters most for monthly-and-above requests:

- `MONTHLY` + `CALENDAR` returns end-of-month values (Mar 31, Apr 30, May 31, ...).
- `MONTHLY` + `ACTUAL` returns one value per *period of 30 days* starting from `startDate`. If `startDate` is 2024-01-15, you get 2024-01-15, 2024-02-15, 2024-03-15, ..., anchored on your start date, not the calendar.

For most analyst workflows you want CALENDAR. For backtests anchored on a specific date you may want ACTUAL.

`FISCAL` is for fundamental fields where the natural alignment is the issuer's fiscal year (e.g., Apple's fiscal year ends in September). Use with `periodicitySelection=QUARTERLY` to get genuine fiscal quarters.

**Excel-shorthand kwarg compatibility on xbbg 1.x.** `Per`, `PerAdj`,
`Currency`, `Days`, `Fill`, `Points`, `CshAdjNormal`, `CshAdjAbnormal`,
`CapChg`, `UseDPDF`, `Calendar` all map to canonical Bloomberg
elements via xbbg's alias table on **1.2.0 and later**. On 1.1.x and
older they raise `BlpValidationError: Invalid argument: element '<X>'
not found` (after a `UserWarning` about the unknown parameter). Always
prefer canonical names (`periodicitySelection`,
`periodicityAdjustment`, `currency`, `nonTradingDayFillOption`,
`nonTradingDayFillMethod`, `maxDataPoints`, `adjustmentNormal`,
`adjustmentAbnormal`, `adjustmentSplit`, `adjustmentFollowDPDF`,
`calendarCodeOverride`) for cross-version safety. Run
`xbbg.bschema(Service.REFDATA, Operation.HISTORICAL_DATA)` to
enumerate every valid element on the user's installed version.

## Currency conversion (FX translation only)

The top-level `currency` element converts response values to a target ISO currency at each period's spot rate. For SPX → EUR:

```python
df = blp.bdh("SPX Index", "PX_LAST",
             start_date="2021-04-30", end_date="2026-04-30",
             periodicitySelection="WEEKLY", currency="EUR",
             backend="pandas")
```

This is FX translation, **not hedging**. A EUR investor's actual P&L using these values still includes USD/EUR moves. For a true FX-hedged series, switch to a published hedged-index ticker (e.g., index family + `H` suffix or vendor-specific like `M1WDH Index`). See `references/overrides.md` §"Currency: conversion vs hedging" for the full discussion.

`currency` is a top-level element, not a field override. Don't confuse with `EQY_FUND_CRNCY` (a field override that controls what currency *fundamental fields* report in, a different concept).

## Adjustment overrides: split / dividend / DPDF

Default behavior follows the user's `DPDF<GO>` Terminal setting. xbbg 1.x
exposes two equivalent ways to control it.

### `adjust=` shorthand (xbbg 1.x, both 1.1 and 1.2)

```python
df = blp.bdh("AAPL US Equity", "PX_LAST",
             start_date="2020-01-01", end_date="2026-01-01",
             periodicitySelection="DAILY",
             adjust="all",          # 'all' / 'dvd' / 'split' / '-' / None
             backend="pandas")
```

| `adjust=` value | Effect |
|---|---|
| `"all"` | Total return: split + normal + abnormal dividends adjusted |
| `"dvd"` | Cash dividends only (normal + abnormal) |
| `"split"` | Splits only |
| `"-"` | Raw / unadjusted prices |
| `None` (omit) | Honor user's Terminal `DPDF<GO>` setting |

Verified on xbbg 1.1: `adjust="all"` returns the same shape as the
explicit four-boolean form below.

### Explicit four-boolean form

To set each adjustment knob independently, set
`adjustmentFollowDPDF=False` then set the three booleans:

| Goal | Settings |
|---|---|
| Total return (split + cash dividends) | `adjustmentFollowDPDF=False, adjustmentSplit=True, adjustmentNormal=True, adjustmentAbnormal=True` |
| Split-only adjusted | `adjustmentFollowDPDF=False, adjustmentSplit=True, adjustmentNormal=False, adjustmentAbnormal=False` |
| Raw / unadjusted prices | `adjustmentFollowDPDF=False, adjustmentSplit=False, adjustmentNormal=False, adjustmentAbnormal=False` |
| Honor user's Terminal default | `adjustmentFollowDPDF=True` (or omit, it's the default) |

`adjustmentAbnormal` covers special dividends, capital gains, return of capital, rights redemptions, spin-off cash. `adjustmentNormal` covers regular cash dividends. They're separate so you can include/exclude each independently, but most "total-return" workflows want both.

Auditability tip: the same field returns *different values* depending on adjustment settings. Log which combination you used in the script's output, since the values themselves don't tell you.

## Non-trading day handling

`nonTradingDayFillOption` decides which dates appear in the response:

- `ACTIVE_DAYS_ONLY` (typical default): only dates with actual trading data.
- `NON_TRADING_WEEKDAYS`: includes weekday holidays (Christmas, Thanksgiving) and forward-fills.
- `ALL_CALENDAR_DAYS`: includes weekends too.

`nonTradingDayFillMethod` decides what values fill non-trading dates:

- `PREVIOUS_VALUE`: forward-fill the last trading day's value.
- `NIL_VALUE`: leave as null.
- `NEXTDAY_VALUE`: backfill with the next trading day's value (useful for some signal pipelines).

For most analyst workflows, leave both at default (`ACTIVE_DAYS_ONLY` + nothing to fill). Adjust when aligning across multiple securities with different trading calendars (e.g., comparing US and EU equities week-by-week).

For multi-security alignment, `calendarCodeOverride` is a cleaner solution: pin all securities to a specific country's trading calendar:

```python
request.set("calendarCodeOverride", "US")  # CDR<GO> codes
```

## Pricing option (debt instruments)

`pricingOption` is for fixed-income time series. Default is `PRICING_OPTION_YIELD` for bonds (returns yields), `PRICING_OPTION_PRICE` returns clean prices. For equities and indices this element is ignored.

## Response shape: raw blpapi

For `HistoricalDataRequest` at the raw blpapi layer:

```
securityData (sequence, one entry per security)
  [i] = {
    security: "AAPL US Equity",
    fieldData (sequence): [
      { date: 2024-01-02, PX_LAST: 184.5 },
      { date: 2024-01-03, PX_LAST: 186.0 },
      ...
    ],
    fieldExceptions: [...]   # per-field errors, see references/errors.md
  }
```

`fieldData` is itself a sequence (one entry per date). Each entry is a record with the date plus all requested fields. This is the opposite of `ReferenceDataRequest`, where `fieldData` is a flat record. SKILL.md has the full explanation; the practical rule is: if you're iterating `fieldData` for a reference request, or treating it flat for a historical one, you've crossed the wires.

When using xbbg 1.x, the parsing is done for you, `bdh` returns a long-format DataFrame with columns `[ticker, date, field, value]` (see "Default response shape" above). The 0.x-style multi-level columns (`(ticker, field)`) layout is reachable via `format=Format.SEMI_LONG` or by pivoting the long result.

## Multi-security historical requests

`HistoricalDataRequest` accepts multiple securities. The response gets larger, and PARTIAL_RESPONSE events become routine (drain to RESPONSE, see SKILL.md). Each security gets its own `securityData[i]` with its own `fieldData` sequence.

When tickers have different trading calendars (US equity vs European equity vs EM), the dates won't align without `calendarCodeOverride` or `nonTradingDayFillOption`. xbbg's `bdh` will return a DataFrame with NaN cells where dates don't align, easy to overlook, hard to debug downstream.

For very large multi-security requests, batch (~50 securities per request) similar to `ReferenceDataRequest`. See `references/reference_data.md` §"Multi-security batching".

## Common gotchas

- **Date format mismatch.** xbbg accepts `"2024-01-15"`; raw blpapi wants `"20240115"`. Mixing the two layers without translating fails silently (raw blpapi treats the dashed string as invalid and returns nothing).
- **Default DPDF behavior.** With no adjustment settings, you inherit the user's Terminal DPDF setting, which means *the same script gives different values for different users*. Set `adjustmentFollowDPDF=False` and pin the three booleans explicitly for reproducibility.
- **Empty `fieldData` is not always an error.** A historical request for a field that doesn't apply to a security (e.g., `EQY_DVD_YLD_IND` on an index) returns no data points without raising. Check `fieldExceptions` (see `references/errors.md`).
- **5 days of weekly data.** A request for 5 weeks of weekly data with `endDate=today` may return 4 or 6 rows depending on whether the period boundary lands on a non-trading day. Don't assume exact row count; iterate by date.
- **Adjustment settings change values, not row count.** A split-adjusted series and an unadjusted series have the same dates and the same shape, but different values. If you're caching, key the cache on the adjustment combination too.
- **FISCAL adjustment with non-fundamental fields.** `periodicityAdjustment=FISCAL` on `PX_LAST` doesn't crash but doesn't do anything meaningful either. Only useful with fundamental fields.

## Cross-references

- `references/overrides.md`: currency translation vs hedging, adjustment overrides, fundamental period overrides.
- `references/reference_data.md`: point-in-time fields and the field catalog.
- `references/errors.md`: `fieldExceptions`, `PARTIAL_RESPONSE` handling.
- `references/tickers_yellow_keys.md`: ticker formatting, especially for index and futures continuation tickers.
- `assets/schemas/schema_refdata.txt` §`Operation: HistoricalDataRequest`: authoritative element list.
- `assets/examples/snippets/requestresponse/HistoricalDataRequest.py`: canonical request build + response parse.
