# Bloomberg API Overrides

The single biggest source of "but I want it in EUR" / "but I want quarterly fundamentals" / "but I want split-adjusted" confusion. The word "override" in Bloomberg context covers three distinct mechanisms with different schema shapes. Confusing them produces requests that silently return the wrong data, which is worse than failing.

## The three mechanisms

Sources: schema_refdata.txt (authoritative for element names and enums); developer_guide.md §15.4 (BDH parameter ↔ Element mapping); MultipleRequestsOverrideExample.py and snippets/requestresponse/ReferenceDataRequests.py (Bloomberg-authored field-override and table-override patterns).

### 1. Top-level request elements

Built-in parameters that are first-class fields on the request itself. Schema-verified, typed (often enums or booleans), sometimes mandatory for the behavior you want.

Examples on `HistoricalDataRequest`: `currency`, `periodicitySelection`, `periodicityAdjustment`, `pricingOption`, `nonTradingDayFillOption`, `nonTradingDayFillMethod`, `adjustmentSplit`, `adjustmentNormal`, `adjustmentAbnormal`, `adjustmentFollowDPDF`, `calendarCodeOverride`, `maxDataPoints`, `overrideOption`.

Set via raw blpapi:

```python
request.set("currency", "EUR")
request.set("periodicitySelection", "WEEKLY")
request.set("adjustmentSplit", True)
```

In xbbg 1.x, these top-level elements are passed as kwargs using their
**canonical Bloomberg element names** (e.g. `currency="EUR"`,
`periodicitySelection="WEEKLY"`, `nonTradingDayFillOption="NON_TRADING_WEEKDAYS"`).

Excel-shorthand aliases (`Currency`, `Per`, `Days`, `Fill`, `Points`,
`CshAdjNormal`, `CshAdjAbnormal`, `CapChg`, `UseDPDF`, `Calendar`,
`PerAdj`, `Quote`, `QuoteType`) map to these elements on xbbg
**1.2.0 and later**. They **do not exist on 1.1.x** and older: passing
them raises `BlpValidationError: Invalid argument: element '<X>' not
found` (after a `UserWarning` about the unknown parameter), because the
alias name is not on the request schema. Default to canonical names;
reach for aliases only when the installed `xbbg.__version__` is 1.2.0
or newer.

Need to verify the canonical name on the user's installed version?

```python
xbbg.bschema(Service.REFDATA, Operation.HISTORICAL_DATA)
# Returns a dict with .['request']['children'] enumerating every
# valid element name plus its enum values.
```

### 2. Field overrides (the `overrides` array)

A sequence of `{fieldId, value}` pairs that change *how a particular response field is computed*. `fieldId` is itself a Bloomberg field name, it's not the field you're requesting, it's a knob that tweaks calculation of the field you're requesting.

Schema (verbatim from `schema_refdata.txt` ReferenceDataRequest and HistoricalDataRequest):

```
ELEMENT overrides {
    TYPE FieldOverride (SEQUENCE) [] {
        ELEMENT fieldId { TYPE STRING }
        ELEMENT value   { TYPE STRING }
    }
}
```

Canonical example (from `developer_guide.md` §15.2 and `MultipleRequestsOverrideExample.py`): when requesting `EQY_WEIGHTED_AVG_PX` (volume-weighted average price), set `VWAP_START_TIME` and `VWAP_END_TIME` overrides to control the time window used for the VWAP calculation:

```python
overrides = request.getElement("overrides")
ov = overrides.appendElement()
ov.setElement("fieldId", "VWAP_START_TIME")
ov.setElement("value",   "9:30")
ov = overrides.appendElement()
ov.setElement("fieldId", "VWAP_END_TIME")
ov.setElement("value",   "11:30")
```

`value` is always a string, even for numeric overrides: Bloomberg parses it on the server side.

In xbbg, field overrides are passed as kwargs whose name matches the fieldId:

```python
df = blp.bdp("IBM US Equity", "EQY_WEIGHTED_AVG_PX",
             VWAP_START_TIME="9:30", VWAP_END_TIME="11:30")
```

### 3. Table overrides (the `tableOverrides` array)

For fields whose override "value" is a multi-row table, used heavily in mortgage analytics, structured products, scenario analysis. Schema (from `schema_refdata.txt`):

```
ELEMENT tableOverrides {
    TYPE FieldOverrideTable (SEQUENCE) [] {
        ELEMENT fieldId { TYPE STRING }
        ELEMENT row {
            TYPE FieldOverrideRow (SEQUENCE) [] {
                ELEMENT value { TYPE STRING [] }
            }
        }
    }
}
```

See `assets/examples/RefDataTableOverrideExample.py` and `snippets/requestresponse/ReferenceDataRequests.py:createTableOverrideRequest` for a working example using `DEFAULT_VECTOR` for mortgage cashflow projections. Skip this section unless the user is doing mortgage / structured-product analytics. Table overrides are uncommon outside that domain.

## Which mechanism for which job

| Goal | Mechanism | Example |
|---|---|---|
| Convert historical prices to a different currency | Top-level `currency` element | `currency="EUR"` on `HistoricalDataRequest` |
| Report fundamental fields in the issuer's reporting currency | Field override | `EQY_FUND_CRNCY="USD"` |
| Pick fundamental period (annual / quarterly / semi-annual / YTD) | Field override | `FUND_PER="Q"`, `FUND_PER="A"`, etc., see "Fundamental period overrides" below |
| Adjust historical price series for splits | Top-level `adjustmentSplit` boolean | `adjustmentSplit=True` |
| Adjust historical price series for cash dividends | Top-level `adjustmentNormal` boolean | `adjustmentNormal=True` |
| Adjust for special dividends / spin-offs | Top-level `adjustmentAbnormal` boolean | `adjustmentAbnormal=True` |
| Have Bloomberg honor your DPDF&lt;GO&gt; setting (and ignore the booleans above) | Top-level `adjustmentFollowDPDF` boolean | `adjustmentFollowDPDF=True` |
| Pick the time window for a VWAP-style field | Field override | `VWAP_START_TIME`, `VWAP_END_TIME` |
| Pick a specific pricing source / venue | Field override | `PRICING_SOURCE="US"` (or vendor-specific code), verify against `apiflds` |
| Use a calendar (trading days for a specific country) on historical data | Top-level `calendarCodeOverride` | `calendarCodeOverride="US"` (CDR&lt;GO&gt; codes) |
| Backdate a screen ("AsOf" date) | Field override on `BeqsRequest` | `PiTDate` = `"YYYYMMDD"` (developer guide §15.7); xbbg 1.8.1's `beqs(asof=)` is broken, see `references/screens_portfolio_bql.md` |

## Currency: conversion vs hedging, the test 2 lesson

The phrase "hedged to EUR" has two distinct meanings, and Bloomberg has different mechanisms for each:

**FX translation** (carries full FX exposure). Cleanest path is the top-level `currency` element on `HistoricalDataRequest`:

```python
df = blp.bdh("SPX Index", "PX_LAST",
             start_date="2021-04-30", end_date="2026-04-30",
             periodicitySelection="WEEKLY",
             currency="EUR",
             backend="pandas")
```

Bloomberg converts each period's value at that period's spot rate. A EUR investor's actual P&L includes both index moves and USD/EUR moves. This is *not* hedging.

**True FX hedging** (FX risk stripped). The clean path is to switch tickers: Bloomberg publishes pre-computed hedged-index series, which carry distinct codes from the plain currency-translated ticker. Always confirm the exact code via security lookup (`//blp/instruments`) rather than assuming a suffix means "hedged":

- A plain currency suffix like `SPXEUR Index` is usually *FX translation*, not hedged (it carries full FX exposure). Do not assume a `<INDEX><CCY>` ticker is hedged; verify it before labeling the result hedged.
- MSCI publishes explicit hedged tickers, e.g. `M1WDH Index` (USD-hedged MSCI World) versus `MXWO Index` / `M1WD Index` (the standard *unhedged* MSCI World). A trailing `H`, or a "Hedged" qualifier in the security description, marks the hedged series.

If you can't find a published hedged index, you'd construct one yourself by combining the unhedged index with a rolling FX forward overlay: that is portfolio engineering, not a single API call. Surface this distinction to the user before writing code.

If the user said "hedged" but it's clear they meant FX translation, say so explicitly and proceed with `currency=`. If they said "hedged" and meant true hedging, ask whether they want a published hedged-index ticker (look it up via `//blp/instruments`) or a manually constructed hedged series.

## Fundamental period overrides: `FUND_PER`

The `FUND_PER` field override controls which reporting period Bloomberg returns for a fundamental field (EPS, revenue, EBITDA, etc.). Used most often on `IS_*`, `BS_*`, `CF_*` fields, plus their `T12M_*` trailing-twelve-month variants.

Standard values:

| `FUND_PER` value | Period |
|---|---|
| `A` | Annual (most-recent fiscal year, equivalent to FY in Excel BDP) |
| `S` | Semi-annual (most-recent reported half-year) |
| `Q` | Quarterly (most-recent reported quarter) |
| `Y` | Year-to-date |
| `LTM` | Last twelve months (trailing, equivalent to T12M) |

For historical time series of a fundamental at a specific period type, pair `FUND_PER` with `periodicityAdjustment="FISCAL"` on `HistoricalDataRequest` so the time-series alignment uses the issuer's fiscal calendar rather than calendar boundaries (see `references/historical.md` §"Periodicity"):

```python
# Historical quarterly diluted EPS for AAPL, fiscal-aligned
df = blp.bdh(
    tickers="AAPL US Equity",
    flds="IS_DIL_EPS_CONT_OPS",
    start_date="2020-01-01", end_date="2026-01-01",
    periodicitySelection="QUARTERLY",
    periodicityAdjustment="FISCAL",
    FUND_PER="Q",                       # field override, see below
    backend="pandas",
)
```

**Forecast / consensus periods are a different mechanism.** For analyst-consensus forward EPS, EBITDA, revenue, etc., use the `BEST_*` field family (`BEST_EPS`, `BEST_EPS_NEXT_YR`, `BEST_EBITDA_FY1`, etc.): these fields have forecast horizons baked into the field name itself, so `FUND_PER` doesn't apply. See `references/reference_data.md` §"Common scalar fields".

The `FUND_PER` codes above are the ones consistently documented in Bloomberg's BDP/BDH usage. For unusual variants (forecast-period overrides on non-`BEST_*` fields, fiscal-period offsets like FY-1, calendar-period overrides), `FieldInfoRequest` against `//blp/apiflds` returns the field's full override-candidate list.

## Adjustment overrides: split / dividend handling

Default behavior of `HistoricalDataRequest` follows the user's DPDF&lt;GO&gt; Terminal setting. The four adjustment booleans (`adjustmentSplit`, `adjustmentNormal`, `adjustmentAbnormal`, `adjustmentFollowDPDF`) interact:

- `adjustmentFollowDPDF=True` (the default): the other three are ignored; Terminal-setting wins.
- `adjustmentFollowDPDF=False`: the other three apply directly. Set whichever combination you want.

For total-return historical series (split + dividend adjusted), the explicit pattern is:

```python
adjustmentFollowDPDF=False,
adjustmentSplit=True,
adjustmentNormal=True,
adjustmentAbnormal=True
```

For raw / unadjusted prices: set all four to `False`.

This matters because the same field (`PX_LAST`) returns different values depending on adjustment settings. Auditability tip: log which combination was used in the script's output, since the values themselves don't tell you.

## Verifying an override exists

Field overrides are field names: not all fields can be used as overrides, and the override-able set evolves. Two ways to check:

1. **Apiflds query**: send a `FieldInfoRequest` against `//blp/apiflds` for the field name. The response `Field Info` block includes a list of override candidates. See `assets/examples/ApiFieldsExample.py` and `assets/schemas/schema_apiflds.txt`.

2. **Trial**: send the request with the override; if the override fieldId is invalid, the response includes a `responseError` with `INVALID_OVERRIDE` (`fieldExceptions` for per-field, see `references/errors.md`). Cheap, definitive.

If you're guessing override names without verifying, you're operating in exactly the failure mode this skill exists to prevent. State the uncertainty in code comments and let the user verify on their Bloomberg machine.

## Cross-references

- `references/historical.md`: periodicity, calendar, fill methods (top-level elements deeper than overrides).
- `references/reference_data.md`: fundamental fields and the `EQY_FUND_CRNCY` override.
- `references/errors.md`: `INVALID_OVERRIDE`, `TOO_MANY_OVERR` response errors.
- `assets/schemas/schema_refdata.txt`: authoritative element list per request type.
- `assets/examples/MultipleRequestsOverrideExample.py`: VWAP field-override pattern.
- `assets/examples/RefDataTableOverrideExample.py`: table-override pattern.
