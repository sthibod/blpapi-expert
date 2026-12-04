# Reference Data Requests

Point-in-time / static fields, plus bulk (array) fields. Covers `ReferenceDataRequest` against `//blp/refdata`, the workhorse for snapshots, fundamentals, descriptive data, and bulk lookups (index members, option chains, holders).

Sources: schema_refdata.txt §`Operation: ReferenceDataRequest` (authoritative request shape); developer_guide.md §5.4 (handling) and §15.2/15.3 (BDP/BDS); snippets/requestresponse/ReferenceDataRequests.py (Bloomberg-authored response parser).

## Request shape (authoritative, from schema)

Required: `securities` (array), `fields` (array). Everything else optional.

```
ReferenceDataRequest:
  securities:           STRING [], list of Bloomberg tickers (yellow keys required)
  fields:               STRING [], list of Bloomberg field mnemonics
  overrides:            FieldOverride [], see references/overrides.md
  tableOverrides:       FieldOverrideTable [], for mortgage/structured-product use
  returnEids:           BOOL, return entitlement IDs alongside data (rare)
  returnFormattedValue: BOOL, string-format values (e.g., "Call" instead of "C")
  returnNullValue:      BOOL, explicitly mark null fields rather than omitting
  useUTCTime:           BOOL, datetime values in UTC
  forcedDelay:          BOOL, force delayed data even if user is entitled to RT
  gfutOption:           sequence (includeSerialContracts BOOL), for futures chains
  querySnapshot:        BOOL, server-cached snapshot mode
```

## Canonical xbbg patterns

xbbg 1.x returns `narwhals.stable.v1.DataFrame` over Arrow by
default. Pass `backend="pandas"` for analyst pipelines that expect
pandas DataFrames.

```python
from xbbg import blp

# Snapshot: scalar fields, multiple securities. Long-format default:
# columns = [ticker, field, value]. value's dtype under Format.LONG
# depends on the field mix (see below); pivot or coerce accordingly.
df = blp.bdp(
    tickers=["AAPL US Equity", "MSFT US Equity", "GOOGL US Equity"],
    flds=["PX_LAST", "VOLUME", "CUR_MKT_CAP", "EQY_DVD_YLD_IND"],
    backend="pandas",
)

# Bulk: single security, single bulk field, one row per array element.
# Bulk subfield column names are Bloomberg-verbatim (often with spaces).
members  = blp.bds("SPX Index", "INDX_MEMBERS", backend="pandas")
chain    = blp.bds("AAPL US Equity", "OPT_CHAIN", backend="pandas")
holders  = blp.bds("MSFT US Equity", "TOP_20_HOLDERS_PUBLIC_FILINGS", backend="pandas")
```

`bdp` is for scalar fields (one value per (security, field) cell). `bds` is for bulk fields (the field's value is itself a table). Mixing them is a common error: requesting a bulk field with `bdp` returns garbled data.

## Default response shape, long format

Under `Format.LONG` (the default for every endpoint), `bdp` returns
three columns:

```
ticker             field             value
AAPL US Equity     PX_LAST           "282.49"
AAPL US Equity     VOLUME            "51232582"
AAPL US Equity     EQY_FUND_CRNCY    "USD"
```

`value`'s dtype is **mix-dependent** (verified on xbbg 1.1.0 and
1.4.6): an all-numeric field set comes back typed `float64`, but as
soon as any string field (here `EQY_FUND_CRNCY`) is in the request the
shared column becomes a string dtype (`object` on pandas 2, `str` on
pandas 3) and the numbers arrive as strings, as shown above. Don't rely on either behavior; use `Format.LONG_TYPED` or split
the request by type. The 0.x-style wide layout (one column per field,
indexed by ticker) is not the default. Two ways to recover it:

```python
from xbbg.services import Format

# Option 1: typed columns, robust to ANY field mix. value splits into
# value_f64 / value_i64 / value_str / value_bool / value_date /
# value_ts. Strings stay strings; numbers come back as floats.
df = blp.bdp(tickers, flds, format=Format.LONG_TYPED, backend="pandas")
# Then df["value_f64"] is float64; df["value_str"] is object/string

# Option 2: manual pivot from default LONG. Coerce only the columns
# that came back as strings (i.e. when a text field rode along).
df_long = blp.bdp(tickers, flds, backend="pandas")
df_wide = df_long.pivot(index="ticker", columns="field", values="value")
# All cells are strings; coerce numeric columns explicitly:
df_wide["PX_LAST"] = pd.to_numeric(df_wide["PX_LAST"], errors="coerce")
```

`bds` returns one row per bulk-array element with `[ticker, field,
<Bloomberg-verbatim-subfield>, ...]`. The subfield column names match
the Bloomberg Terminal labels exactly, including spaces. Examples:

- `INDX_MEMBERS` → `["ticker", "field", "Member Ticker and Exchange Code"]` (3 columns)
- `OPT_CHAIN` → varies; expect at least one column that holds the option ticker
- `TOP_20_HOLDERS_PUBLIC_FILINGS` → multiple columns (`Holder Name`, `Position`, etc.)

**Always inspect `df.columns` before building a parser.** `iloc[:, 0]`
returns the xbbg-added `ticker` column, not the Bloomberg subfield.

## Common scalar fields (high confidence)

These I'd use without verification. For anything not listed, verify via apiflds (see "Verifying a field" below).

**Pricing / market data:**
- `PX_LAST`: last trade price
- `PX_OPEN`, `PX_HIGH`, `PX_LOW`, `PX_CLOSE_1D`: OHLC for the most recent session
- `PX_BID`, `PX_ASK`, `PX_MID`: current quote
- `VOLUME`: current-session volume
- `EQY_SH_OUT`: shares outstanding (in millions on most equities)
- `CUR_MKT_CAP`: current market capitalization (in millions of `EQY_FUND_CRNCY`)
- `EQY_FUND_CRNCY`: issuer's reporting currency

**Identifiers / descriptive:**
- `NAME`, `LONG_COMP_NAME`, `SHORT_NAME`: issuer name variants
- `ID_ISIN`, `ID_CUSIP`, `ID_BB_GLOBAL`, `ID_SEDOL1`, `TICKER`: identifier crosswalks
- `INDUSTRY_SECTOR`, `INDUSTRY_GROUP`, `INDUSTRY_SUBGROUP`: Bloomberg sector hierarchy
- `GICS_SECTOR_NAME`, `GICS_INDUSTRY_NAME`: GICS classification
- `EXCH_CODE`, `EQY_PRIM_EXCH`: listing exchange
- `COUNTRY_ISO`, `COUNTRY_FULL_NAME`: domicile

**Dividend / yield:**
- `EQY_DVD_YLD_IND`: indicated dividend yield (decimal percent, e.g., 2.45 = 2.45%)
- `EQY_DVD_YLD_12M`: trailing 12-month dividend yield
- `DVD_PAY_DT_NEXT`, `DVD_EX_DT_NEXT`: upcoming dividend dates
- `DVD_HIST_GROSS`: historical dividend payments (bulk field)

**EPS family** (multiple variants exist, pick deliberately, don't guess):
- `IS_EPS`: basic EPS, most recent reported period
- `IS_DIL_EPS_CONT_OPS`: diluted EPS, continuing operations
- `T12M_DIL_EPS_CONT_OPS`: trailing 12-month diluted EPS, continuing operations
- `IS_EPS_DILUTED`: diluted EPS (composition varies by Bloomberg version)
- `TRAIL_12M_EPS_BEF_XO`: trailing 12-month EPS before extraordinary items
- `BEST_EPS`: Bloomberg consensus forward EPS estimate
- `BEST_EPS_NEXT_YR`: forward EPS for next fiscal year (analyst consensus)

State which one you picked. "EPS" alone is ambiguous, even basic vs diluted, trailing vs forward, continuing-ops vs reported, GAAP vs adjusted are all separate fields.

**Valuation ratios:**
- `PE_RATIO`: current P/E
- `BEST_PE_RATIO`: forward P/E (consensus)
- `PX_TO_BOOK_RATIO`: price/book
- `PX_TO_SALES_RATIO`: price/sales
- `EV_TO_T12M_EBITDA`: EV/EBITDA, trailing
- `BEST_EV_TO_BEST_EBITDA`: forward EV/EBITDA

**Fundamental period override:** these fields can be re-keyed to specific periods (annual / quarterly / forward) via the `FUND_PER` override (see `references/overrides.md`).

## Common bulk fields (high confidence)

- `INDX_MEMBERS`: index constituents. Use on index tickers (`SPX Index`, `RTY Index`, etc.). Verified return on xbbg 1.1: columns `["ticker", "field", "Member Ticker and Exchange Code"]`, one row per member, member symbols **without** the `Equity` yellow key (e.g., `"AAPL UW"`, not `"AAPL UW Equity"`). See the yellow-key normalization section below.
- `INDX_MWEIGHT` / `INDX_MWEIGHT_HIST`: index weights
- `OPT_CHAIN`: listed options chain (see `references/derivatives.md`)
- `EQY_FUND_HOLDERS_PUBLIC`: top public holders
- `TOP_20_HOLDERS_PUBLIC_FILINGS`: top 20 institutional holders
- `DVD_HIST_GROSS` / `DVD_HIST_NET`: historical dividend payment table
- `COMPANY_ADDRESS`: registered office address (multi-line)

When inspecting the response of a bulk-field call, the result is a "long" DataFrame, one row per array element. Pivot or filter as needed.

## Yellow-key normalization for bulk-field results

`INDX_MEMBERS` returns tickers without the yellow key (e.g., `"AAPL UW"`,
not `"AAPL UW Equity"`). The actual member symbol is in a Bloomberg-named
column, **not column 0** (column 0 is the xbbg-added `ticker` column,
which holds the *index* you queried, not the member). To use them in
a follow-up `bdp`:

```python
members = blp.bds("SPX Index", "INDX_MEMBERS", backend="pandas")
# Verified column on xbbg 1.1: "Member Ticker and Exchange Code"
member_col = "Member Ticker and Exchange Code"
if member_col not in members.columns:
    # Older or different xbbg version, fall back by skipping xbbg's
    # ticker/field columns and taking the remaining one.
    member_col = [c for c in members.columns if c not in ("ticker", "field")][0]

tickers = members[member_col].tolist()
tickers = [t if t.endswith(" Equity") else t + " Equity" for t in tickers]
```

This is a routine source of "field returns NaN" errors, the bdp call silently returns nothing because the underlying tickers were malformed.

## Response shape

Refer to `SKILL.md`'s "Element-tree parsing" section for the canonical shape and the conflation gotcha. For raw blpapi parsing, see `assets/examples/snippets/requestresponse/ReferenceDataRequests.py:processResponseEvent`, Bloomberg-authored, handles `securityError`, `fieldExceptions`, scalar vs bulk fields cleanly.

Key points specific to ReferenceDataRequest:

- `securityData` is always a sequence (one entry per requested security).
- Inside each entry, `fieldData` is a flat record where each requested field appears as a child element with that field's value.
- Bulk-field values appear in the same `fieldData` but as **array** child elements (use `field.isArray()` or `field.numValues() > 1` to detect, see `developer_guide.md` §5.4.3).
- Per-field errors live in `fieldExceptions` (a sibling sequence inside `securityData`), not inside `fieldData`. A field that errored is *missing* from `fieldData` and *present* in `fieldExceptions`. See `references/errors.md`.
- Per-security errors live in `securityError` (a sibling element). The whole security failed. No `fieldData` to read.

## Verifying a field

If you're uncertain whether a field exists, what its exact spelling is, what overrides it accepts, or what type it returns: use `//blp/apiflds`. xbbg 1.x exposes three thin wrappers:

```python
from xbbg import blp

# Full metadata for a known field name: type, description, override
# candidates. Cheapest way to confirm a field exists.
info = blp.fieldInfo("PE_RATIO", backend="pandas")

# Search by keyword. Field-search semantics vary by xbbg version,
# the live probe on 1.1 returned 0 rows for "dividend yield" while
# the schema shape is correct. If empty results surprise you,
# try alternate phrasings or fall back to FieldSearch via raw blpapi.
hits = blp.bflds("dividend yield", backend="pandas")
hits = blp.fieldSearch("dividend yield", backend="pandas")
```

On xbbg 1.8+, `fieldInfo` and `bflds` results gain a fifth column,
`id` (Bloomberg's field id, e.g. `PR005`). Select columns by name, not
position.

For raw blpapi work, the Bloomberg-authored example is `assets/examples/ApiFieldsExample.py`. The four request types (verified from `assets/schemas/schema_apiflds.txt`):

- `FieldSearchRequest`: search by keyword (e.g., "dividend yield")
- `FieldInfoRequest`: full metadata for a known field name
- `FieldListRequest`: enumerate a category of fields
- `CategorizedFieldSearchRequest`: search constrained to a category

In FLDS terms (the Terminal function), this is what `FLDS<GO>` does interactively. Same data, programmatic access.

## Multi-security batching

A single `ReferenceDataRequest` can take many securities and many fields, Bloomberg has limits (historically ~2000 securities and ~20 fields per request, but this has changed across versions). For S&P 500 + 20 fields, batch in groups of ~50 securities to be safe and avoid `TOO_MANY_FIELDS` / oversize errors:

```python
def batched(iterable, n):
    for i in range(0, len(iterable), n):
        yield iterable[i:i+n]

results = []
for batch in batched(tickers, 50):
    df = blp.bdp(batch, fields)
    results.append(df)
final = pd.concat(results)
```

xbbg may handle batching internally on some versions; check the result row count vs input ticker count to confirm nothing was silently dropped.

## Cross-references

- `references/overrides.md`: when a field needs an override (currency, period, pricing source).
- `references/historical.md`: `HistoricalDataRequest` for time series of these same fields.
- `references/errors.md`: `securityError` vs `fieldExceptions` vs `responseError` semantics.
- `references/derivatives.md`: `OPT_CHAIN` and option-specific bulk patterns.
- `assets/schemas/schema_refdata.txt` §`Operation: ReferenceDataRequest`: authoritative request element list.
- `assets/schemas/schema_apiflds.txt`: operations for verifying field names.
- `assets/examples/snippets/requestresponse/ReferenceDataRequests.py`: canonical request build + response parse.
