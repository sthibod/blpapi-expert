# Tickers and Yellow Keys

The yellow key is the asset-class suffix that turns a raw symbol into a Bloomberg-resolvable ticker. Every blpapi request takes tickers in this form. Without the suffix, the request will either return a security error or — worse — silently resolve to the wrong asset class (because some symbols collide across categories).

This is also a frequent cause of `xbbg.blp.bdp` returning empty DataFrames: the underlying `bds("INDX_MEMBERS")` call returned tickers without yellow keys, and the follow-up `bdp` quietly fails to resolve them.

## The yellow key catalog

| Yellow key | Asset class | Example tickers |
|---|---|---|
| `Equity` | Common stock, ADRs, ETFs, REITs, listed equity options | `AAPL US Equity`, `VOD LN Equity`, `SPY US Equity` (ETF), `O US Equity` (REIT) |
| `Index` | Indices (equity, fixed-income, custom), index options | `SPX Index`, `RTY Index`, `VIX Index`, `MOVE Index`, `M1WD Index`, `LBUSTRUU Index` (Bloomberg US Aggregate) |
| `Comdty` | Commodity futures and forwards (energy, metals, ags), commodity spot | `CL1 Comdty`, `ESM4 Comdty`, `GCZ4 Comdty`, `XBTUSD Comdty` |
| `Curncy` | Currency pairs, FX forwards, interest-rate swaps quoted in IRS form | `EURUSD Curncy`, `USDJPY Curncy`, `EUR1M Curncy` (1-month forward), `USSW10 Curncy` (10Y USD swap) |
| `Govt` | Government bonds (sovereigns) and notes | `T 4 ⅛ 11/15/32 Govt`, `912828YK0 Govt` (CUSIP form), `DBR 0 ⅛ 02/15/32 Govt` (Bunds) |
| `Corp` | Corporate bonds | `AAPL 3.85 08/04/46 Corp`, `037833DE7 Corp` (CUSIP form) |
| `Mtge` | Mortgage-backed securities (agency MBS, CMOs, CMBS) | `FNCL 5.5 Mtge` (TBA), `3133EJX76 Mtge` (specific pool) |
| `Pfd` | Preferred stock | `BAC PRA Pfd` (Bank of America Series A preferred) |
| `Muni` | Municipal bonds | `54465ANC4 Muni` (CUSIP form is most reliable) |
| `M-Mkt` | Money market instruments (commercial paper, CDs, T-bills) | `912796XQ8 M-Mkt` |
| `Cmdty` | Synonym for `Comdty` in some Bloomberg contexts | (rarely seen — prefer `Comdty`) |
| `Ccy` | Synonym for `Curncy` historically | (deprecated — use `Curncy`) |

The yellow key is **case-sensitive in some contexts** (it's typed as displayed: `Equity`, `Index`, `Comdty`, `Curncy`, ...). All lowercase or all uppercase variants may not resolve. The space between the symbol and the yellow key is required.

## Equities — the exchange code

US equity tickers carry a two-character exchange code between the symbol and the yellow key:

| Code | Venue | Notes |
|---|---|---|
| `US` | US composite (default — best venue per Bloomberg's logic) | `AAPL US Equity` — usually what you want |
| `UN` | NYSE primary | `AAPL UN Equity` would resolve to AAPL on NYSE specifically (Apple is NASDAQ-listed though) |
| `UW` | NASDAQ Global Select | `AAPL UW Equity` — Apple's primary listing |
| `UQ` | NASDAQ Global Market | tier below UW |
| `UR` | NASDAQ Capital Market | smaller-cap NASDAQ |
| `UA` | NYSE American (formerly AMEX) |  |
| `UP` | NYSE Arca | many ETFs list here (`SPY US Equity` works; `SPY UP Equity` is exchange-specific) |
| `UV` | NASDAQ ADF / OTC composite |  |
| `UF` | OTC / Pink Sheets |  |

For research workflows, default to `US` (composite). Drop to a primary code only when comparing venue-specific liquidity or when running execution-aware analytics.

International equities follow the same pattern with country codes:

- `LN` London (e.g., `VOD LN Equity` = Vodafone)
- `GR` German Xetra (e.g., `SAP GR Equity`)
- `FP` Paris (e.g., `MC FP Equity` = LVMH)
- `JT` Tokyo (e.g., `7203 JT Equity` = Toyota)
- `HK` Hong Kong (e.g., `700 HK Equity` = Tencent)
- `SS` Stockholm, `IM` Milan, `SM` Madrid, `CN` Toronto, `AU` Australia (ASX), etc.

The full country-code catalog is in the Terminal under `WCAU<GO>` or via the `EXCH_CODE` field on a ticker.

## Futures — continuation tickers

Bloomberg's futures continuation contract syntax is `{root}{N} Comdty`, where `N` is the contract month rank:

- `CL1 Comdty` — front-month WTI
- `CL2 Comdty` — second-month WTI (next nearby)
- `CL3 Comdty` ... etc.
- `ES1 Index` (note: equity index futures use `Index`, not `Comdty`) — front-month S&P E-mini
- `TY1 Comdty` — front-month 10-year Treasury futures
- `GC1 Comdty` — front-month gold

For specific contract months, use the `{root}{month}{year} Comdty` syntax with a single-letter month code:

- F (Jan), G (Feb), H (Mar), J (Apr), K (May), M (Jun), N (Jul), Q (Aug), U (Sep), V (Oct), X (Nov), Z (Dec)

Examples: `CLZ4 Comdty` (Dec 2024 WTI), `ESM4 Index` (Jun 2024 ES), `GCZ24 Comdty` (some products use 2-digit year — `GCZ24` vs `GCZ4` varies).

Continuation tickers are the right choice for time-series backtesting when you want a continuous price series; they implicitly roll. For a specific contract's actual quotes (e.g., the option chain on a specific futures expiry), use the full month-year ticker.

## Currencies and rates — Curncy yellow key

FX spot uses ISO 4217 codes concatenated:

- `EURUSD Curncy` — EUR/USD (number of USD per 1 EUR)
- `USDJPY Curncy` — USD/JPY (number of JPY per 1 USD)
- `GBPUSD Curncy`, `USDCHF Curncy`, etc.

FX forwards add a tenor:

- `EUR1M Curncy` — 1-month EUR forward (returns **forward points**, not outright)
- `EUR1M BGN Curncy` — same with Bloomberg Generic pricing
- `EURUSD3M Curncy` — 3-month forward points
- `EURUSDV1M BGN Curncy` — 1-month implied vol (FX option market)

### FX forward points — units convention

Tenor-suffixed FX tickers (`EUR1M`, `EUR3M`, `JPY1M`, etc.) return
**forward points**, not outright forward rates. To convert to an
outright, divide by the pip scale and add to spot:

| Pair contains | Pip scale | Example |
|---|---|---|
| JPY (or any pair quoted with 2 decimals) | **100** | `USDJPY1M` returns ~`-12.5` → outright = spot − 0.125 |
| Everything else (EUR, GBP, CHF, AUD, CAD, ...) | **10000** | `EUR1M` returns ~`17.3` → outright = spot + 0.00173 |

```python
# Outright EUR/USD 1-month forward
spot = blp.bdp("EURUSD Curncy", "PX_LAST", backend="pandas")  # e.g. 1.0850
points = blp.bdp("EUR1M Curncy", "PX_LAST", backend="pandas")  # e.g. 17.26
outright = spot + points / 10000.0   # 1.0850 + 0.00173 = 1.08673

# Outright USD/JPY 1-month forward
spot_j = blp.bdp("USDJPY Curncy", "PX_LAST", backend="pandas")  # e.g. 152.30
points_j = blp.bdp("JPY1M Curncy", "PX_LAST", backend="pandas")  # e.g. -12.5
outright_j = spot_j + points_j / 100.0   # 152.30 - 0.125 = 152.175
```

This is *not* a Bloomberg quirk — it's standard FX-market convention
— but Claude routinely treats `EUR1M Curncy` as if it were an
outright. State the conversion explicitly in any code that uses
forward-tenor tickers.

Interest-rate swaps:

- `USSW10 Curncy` — 10-year USD swap rate
- `USSO10 Curncy` — 10-year USD OIS swap rate
- `EUSA10 Curncy` — 10-year EUR swap

Rate curves and vol surfaces have their own ticker families. When in doubt, use `assets/examples/snippets/instruments/CurveListRequests.py` to query `//blp/instruments` for the exact ticker.

## Government bonds

Two common formats:

- **Description form** (`CT10 Govt` for the on-the-run 10-year UST, or `T 4 ⅛ 11/15/32 Govt` for a specific issue with coupon and maturity)
- **CUSIP form** (`912828YK0 Govt`) — most reliable for unambiguous lookup

For benchmark on-the-run bonds, Bloomberg has shorthand tickers:
- `CT2 Govt`, `CT5 Govt`, `CT10 Govt`, `CT30 Govt` — current Treasury at each tenor
- `GT10 Govt` — also 10-year benchmark (slightly different vendor depending on context)
- `DBR 10Y Govt` for German bunds, `OAT` for French OATs, `BTP` for Italians, etc.

For specific issues, the description form with coupon and maturity (`T 4 ⅛ 11/15/32 Govt`) is human-readable but fragile (coupon glyphs like `⅛` can copy/paste poorly). CUSIP form is cleanest for code.

## Indices

Index tickers use `Index` regardless of the index type:

- Equity indices: `SPX Index`, `RTY Index`, `MXEA Index` (MSCI EAFE), `M1WD Index` (MSCI World)
- Fixed-income indices: `LBUSTRUU Index` (Bloomberg US Aggregate Total Return), `LF98TRUU Index` (US High Yield)
- Volatility / rates: `VIX Index`, `MOVE Index`, `SKEW Index`
- Currency / commodity: `DXY Index` (dollar index), `BCOM Index` (Bloomberg Commodity)
- Custom and hedged: `M1WDH Index` (MSCI World Hedged USD), country-specific hedged variants

Index members come from `INDX_MEMBERS` (a bulk field — see `references/reference_data.md`). The returned tickers may lack yellow keys depending on xbbg version; normalize before downstream calls.

### Hedged-index ticker families

When the user asks for "X hedged to Y", a switch to a different ticker is usually cleaner than applying a currency override. This is the test-2 / test-6 lesson from the build process: `currency=` on `HistoricalDataRequest` does FX translation, not hedging. To get a true hedged total-return series, find the right ticker.

MSCI publishes hedged variants for most of its widely-used indices. The naming pattern is to append `H` to the base index code, sometimes followed by a base-currency identifier:

| Unhedged | Hedged-USD variant | Notes |
|---|---|---|
| `M1WD Index` (MSCI World) | `M1WDH Index` | World hedged to USD |
| `MXEA Index` / `M1EA Index` (MSCI EAFE) | `M1EAH Index` | EAFE hedged to USD (verify with security lookup — naming has variants) |
| `MXEF Index` / `M1EF Index` (MSCI Emerging Markets) | `M1EFH Index` | EM hedged to USD (same caveat) |
| `MXJP Index` (MSCI Japan) | `M1JPH Index` | Japan hedged to USD (same caveat) |

For hedges to non-USD base currencies (a euro investor wanting EUR-hedged exposure), the convention often appends an explicit currency suffix (`EUR`, `JPY`, `GBP`) — formats vary across MSCI families. **Verify by security lookup** rather than guessing the suffix.

S&P / FTSE / Bloomberg fixed-income indices have their own hedged-variant conventions:

- S&P 500 has currency-translated and hedged variants under the `SP*` family (e.g., `SPXEUR Index` for translation; hedged variants exist under different codes).
- Bloomberg's flagship fixed-income series (`LBUSTRUU Index`, etc.) have hedged variants — patterns vary; verify per index family.

The reliable verification path when the exact ticker is uncertain is `//blp/instruments`:

```python
# Programmatic hedged-ticker discovery — see assets/examples/SecurityLookupExample.py
# request type: instrumentListRequest
# Filter by yellow key (Index) and search by issuer / family name.
```

For interactive lookup, `SECF<GO>` or `WCAU<GO>` in the Terminal both do this. When in doubt, run a quick lookup, hardcode the resulting ticker, and add a comment.

**Don't paper over a "hedged" request with a `currency=` kwarg.** Cross-reference: `references/overrides.md` §"Currency: conversion vs hedging" for the full discussion of why these two mechanisms produce materially different time series.

## Listed options

Listed-option tickers belong to either `Equity` (single-name and ETF options) or `Index` (index options like SPX). The format is:

```
{underlying} {exchange} {expiry} {C|P}{strike} {Equity|Index}
```

Examples (covered in detail in `references/derivatives.md`):

- `NVDA US 12/20/24 C150 Equity`
- `SPX US 06/20/25 C5500 Index` (note: `Index` yellow key, not `Equity`)

Format varies across xbbg versions and across `OPT_CHAIN` returns. See `references/derivatives.md` §"Option ticker format".

## Common gotchas

- **No yellow key, no resolve.** `"AAPL"` alone is not a Bloomberg ticker. The skill description and SKILL.md both flag this; it's the single most common error.
- **Case sensitivity.** `"AAPL US EQUITY"` may not resolve — Bloomberg's tooling is sometimes case-flexible but the canonical form is `Equity` not `EQUITY`. Stick to the canonical capitalization.
- **Spaces and tabs.** Multiple spaces, tabs, or trailing whitespace can break a ticker. Always `.strip()` and use single spaces if you're constructing tickers programmatically.
- **Exchange code defaults.** For US equities, `US` (composite) is almost always what you want. Using `UN` or `UW` constrains to a specific venue and may return less complete data.
- **`SPY` vs `SPY US Equity` vs `SPY UP Equity`.** SPY trades on NYSE Arca; `SPY US Equity` works (composite), `SPY UP Equity` (Arca primary) also works, `SPY UN Equity` (NYSE primary) does not — SPY isn't NYSE-listed.
- **CUSIP / ISIN / SEDOL** can be passed in place of ticker on many requests by appending `Corp` / `Govt` / `Equity`. For fixed-income, CUSIP form is generally cleaner than description form.
- **Yellow key on options.** Single-name and ETF options use `Equity`; index options (SPX, NDX, RUT) use `Index`. Mixing them up returns nothing.
- **`Pfd` vs `Equity` for preferreds.** Most data lookups for preferred stock work under `Pfd`; some workflows expect `Equity` with a specific class identifier. Verify against the security on the Terminal first.

## Cross-references

- `references/derivatives.md` — option ticker format detail and parsing patterns.
- `references/reference_data.md` — `INDX_MEMBERS` and yellow-key normalization for bulk-field results.
- `assets/examples/SecurityLookupExample.py` — programmatic ticker discovery via `//blp/instruments`.
- `assets/examples/snippets/instruments/InstrumentListRequests.py` — security lookup with yellow-key filter.
- `assets/examples/snippets/instruments/GovtListRequests.py` — government bond lookup.
- `assets/examples/snippets/instruments/CurveListRequests.py` — curve/swap discovery.
