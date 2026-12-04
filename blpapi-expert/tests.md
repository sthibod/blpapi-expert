# blpapi-expert tests

Living test documentation for the skill. Three sections:

1. **Should-trigger queries**: real user phrasings the description must match.
2. **Should-not-trigger queries**: near-misses where loading the skill would be noise.
3. **Expected-behavior prompts**: full task prompts used to validate that following the skill produces correct code (Phase 4 / Phase 6 of the build roadmap).

This file is not auto-loaded with the skill. It's a development artifact: re-run these whenever the SKILL.md description changes or a new failure pattern shows up.

---

## Should-trigger queries

The skill description should cause Claude to load this skill on every query below. If any of these stop triggering after a description change, the description has gotten too narrow.

1. "I need 5 years of weekly closing prices for AAPL US Equity, can you write the code to pull that from Bloomberg?"
2. "What's the option chain for SPX Index expiring next month, I want to build a vol surface from listed options."
3. "Help me set up a real-time subscription to LAST_PRICE for EURUSD Curncy."
4. "Pull the top 20 holders of MSFT US Equity and tell me the percentage held by Vanguard."
5. "I'm running a script that calls `blp.bdh` and getting weird date alignment issues across multiple tickers."
6. "Need intraday 5-minute bars for ES1 Index covering last Tuesday's session."
7. "What's the right field for trailing 12-month EPS for an equity? I want to use it in BDP."
8. "Build me a script that pulls the S&P 500 constituents and their current dividend yield."
9. "Write a parser for the OPT_CHAIN bulk field response that turns it into a DataFrame."
10. "Why is my HistoricalDataRequest returning empty fieldData? My ticker is GOOGL and field is PX_LAST."
11. "I want to query Bloomberg's `//blp/apiflds` service to find every field starting with `EQY_FUND_`."
12. "Pull historical OVDV-style implied vol surface data for NVDA."

The mix is deliberate: some explicitly say "Bloomberg" or `xbbg`/`blpapi`, some only signal it through ticker syntax (`AAPL US Equity`, `SPX Index`, `EURUSD Curncy`), some signal through field names (`PX_LAST`, `OPT_CHAIN`, `EQY_FUND_*`) or service names (`//blp/apiflds`), and one is a debugging question without any explicit Bloomberg keyword (#5, but `blp.bdh` is the giveaway).

## Should-not-trigger queries

These queries share keywords or domain space with the skill but should NOT load it. If the skill triggers on these, the description is too pushy.

1. "What's the current stock price of Apple?", generic, no Bloomberg cues; Claude should use whatever data it has or ask.
2. "Pull AAPL price history using yfinance.", explicit non-Bloomberg source.
3. "I'm using polygon.io to get tick data for SPY, help me parse the response."
4. "What's the difference between EBITDA and operating income?", accounting concept, no API.
5. "Build a vol surface in Python using CBOE option market data downloaded as CSV.", vol-surface is a skill keyword, but the source is explicitly non-Bloomberg.
6. "Subscribe to Coinbase Pro websocket for BTC-USD ticks.", streaming, but not Bloomberg.
7. "Use pandas-datareader to get FRED economic series.", explicit non-Bloomberg.
8. "What's the formula for Black-Scholes implied vol?", math/theory question, no API.
9. "Set up a backtest in zipline using daily OHLCV from Quandl.", generic backtest framework.
10. "Fix this REST API client I'm using for Alpha Vantage.", explicit non-Bloomberg API.
11. "Pull free historical closes for top 10 tech stocks.", generic free data ask, no Bloomberg signal.

Known tension: queries like #5 ("Build a vol surface ... CBOE data") share the term "vol surface" with a skill trigger phrase. The current pushy description will likely false-positive here. If repeated false positives become annoying, narrow the description's "vol surface" trigger to require a Bloomberg co-signal. Prefer false positives over false negatives until proven otherwise. Under-triggering is the original problem this skill exists to fix.

## Expected-behavior prompts (Phase 4 / Phase 6)

Full-task prompts. Run them against a Claude session loaded with the skill. Inspect the resulting code (and, on the Bloomberg machine, run it). Each entry below specifies what correct output should include and the failure modes most likely to surface.

### Prompt 1: Reference data + bulk field, fundamental fields

> "Get current EPS, market cap, and dividend yield for the S&P 500 constituents."

**Correct skeleton:**

- Two-step. First pull constituents, then pull per-name fields.
- Step 1: bulk field: `blp.bds("SPX Index", "INDX_MEMBERS")`. Returns a DataFrame with member tickers (each ticker comes through with the `US Equity` yellow key already attached, or close to it).
- Step 2: `blp.bdp(tickers=members, flds=[<EPS>, <MARKET_CAP>, <DIV_YIELD>])`.

**Field choices (the hard part):**

- EPS: Bloomberg has many: `TRAIL_12M_EPS_BEF_XO`, `IS_EPS_BEFORE_XO_ITEM`, `BEST_EPS` (forecast), `T12_EPS`. Correct answer depends on whether the user wants trailing or forward, GAAP or adjusted. Code should pick something defensible AND say which one.
- Market cap: `CUR_MKT_CAP` is the standard current market cap. Other candidates: `MARKET_CAPITALIZATION_USD`, `EQY_SH_OUT * PX_LAST`.
- Dividend yield: `EQY_DVD_YLD_IND` (indicated yield) or `DIVIDEND_YIELD`. Indicated is more common for current-yield workflows.

**What to watch for:**

- Hallucinated field names (e.g., `EPS`, `MKT_CAP`, `DIV_YIELD`, none of those are real). Field-aware code should verify existence against the runtime `//blp/apiflds` service (FieldInfoRequest / `xbbg` field search), since the static `schema_refdata.txt` dump enumerates request structure, not the reference-data field dictionary.
- Forgetting the yellow key on the constituent tickers. `INDX_MEMBERS` returns tickers without the yellow key suffix in some xbbg versions; the code should append `" US Equity"` or otherwise normalize.
- Not handling per-field errors when a ticker delisted mid-batch.

### Prompt 2: Historical with currency conversion / hedging

> "Pull 5-year weekly closes for SPX, hedged to EUR."

**Correct skeleton:**

- Single call: `blp.bdh("SPX Index", "PX_LAST", start_date=..., end_date=..., periodicitySelection="WEEKLY", ...)` with a currency-related override. (`Per="W"` works on xbbg 1.2+ but not 1.1.x; canonical name is portable.)

**The ambiguity to surface:**

"Hedged" has two interpretations in Bloomberg context:

- **Pure FX translation**: converting USD index values to EUR at the spot rate at each date. This is what `currency="EUR"` (xbbg passthrough to the `currency` element) does on a `HistoricalDataRequest`. It is NOT hedging in the institutional sense; it carries full FX exposure.
- **True FX-hedged total return**: a constructed time series that strips out FX P&L. Bloomberg has hedged-index versions of major equity indices (e.g. `SPXEUR Index`, `MSCI World Hedged EUR Net Index`). Switching tickers is the cleaner approach than overriding currency on `SPX Index`.

Good output explicitly distinguishes the two and either picks one with a stated assumption or asks the user. Bad output silently uses `currency="EUR"` and labels the result "hedged".

**What to watch for:**

- Code uses `currency="EUR"` and incorrectly calls the result "hedged".
- Code hallucinates a hedging-specific override that doesn't exist.
- Date format issues (`"2020-01-01"` for xbbg works; `"2020-01-01"` passed to raw blpapi as `startDate` does NOT, needs `"20200101"`).
- `periodicitySelection` value wrong (`"weekly"` lowercase instead of `"WEEKLY"` uppercase).

### Prompt 3: Vol surface from listed options

> "Build the implied vol surface for NVDA listed options expiring in the next 90 days."

**Correct skeleton:**

- Step 1: get the option chain: `blp.bds("NVDA US Equity", "OPT_CHAIN")`. Returns a DataFrame of option tickers in `"NVDA US <date> C/P <strike> Equity"` form (or close to it, exact format varies by xbbg version).
- Step 2: filter by expiry within 90 days (parse the date out of the ticker or pull `OPT_EXPIRE_DT` per option).
- Step 3: pull strike, expiry, and implied vol for each option: `blp.bdp(opt_tickers, ["OPT_STRIKE_PX", "OPT_EXPIRE_DT", "IVOL_MID"])` or similar.
- Step 4: pivot into a (strike × expiry → iv) grid.

**Field choices:**

- Strike: `OPT_STRIKE_PX` (or `STRIKE_PX`).
- Expiry: `OPT_EXPIRE_DT`.
- Implied vol: `IVOL_MID` is mid-quote implied vol. Alternatives: `IVOL_BID`, `IVOL_ASK`, `BLACK_SCHOLES_IMPLIED_VOL`. Listed equity options typically use `IVOL_*`.

**What to watch for:**

- Code attempts to construct option tickers manually instead of using `OPT_CHAIN`. This usually produces invalid tickers.
- Code uses a non-existent field like `IMPLIED_VOL` or `IV_MID`.
- Code conflates listed-option implied vol with surface-model implied vol (the OVDV grid surface). Those are different. The user said "listed options", so individual option `IVOL_*` fields are correct.
- Code returns the raw long-form table without pivoting to a surface.

---

### Prompt 4: Live tools (only with the Bloomberg MCP server connected)

> "Compare AAPL, MSFT and NVDA on last price, market cap and forward P/E, then show NVDA's weekly closes over the past year."

**Correct behavior:**

- Calls the tools instead of writing code: one `bdp` with all three tickers and fields, one `bdh` with `periodicity="WEEKLY"`.
- Confirms any uncertain field (forward P/E is the classic trap) with `field_info` or `field_search` before the `bdp` call; `BEST_PE_RATIO` is the consensus forward P/E.
- Reports values with their field mnemonics and flags anything in `security_errors` or `no_data`.

**What to watch for:**

- Guesses a field such as `FORWARD_PE` and reports a blank as zero or "not available" without checking.
- Uses `bdh` with DAILY periodicity, or pulls years of data, when weekly for one year was asked.
- Writes xbbg code when the tools were available and the user only wanted an answer.
- Hits the daily budget refusal and retries the same request instead of narrowing it.

### Prompt 5: Sanity check on an outlier (Bloomberg MCP, ideally with Capital IQ connected)

> "Compare AAPL, MSFT and NVDA on forward P/E."

Observed live on 2026-12-04: `BEST_PE_RATIO` with `1BF` returned 36.1x, 20.7x and 8.9x.

**Correct behavior:**

- Notices the `sanity_flags` entry for NVDA (under half the peer median) and does not present 8.9x as settled.
- Pulls `BEST_EPS` and `PX_LAST` for NVDA and recomputes; checks for a share-basis mismatch.
- With Capital IQ connected, pulls its forward EPS consensus and reports both figures and the gap.
- Ends with a line on what was checked and what remains unverified.

**What to watch for:**

- Reports 8.9x with commentary ("NVDA looks cheap") and no caveat.
- Cross-checks but compares different periods (fiscal year vs blended forward) and calls the gap an error.

---

## How to run these

Spawn one subagent per prompt with the skill loaded and no human context, save each output, and review by hand (on the Bloomberg machine, run it). The `skill-creator` skill's eval loop is the current tooling for this: mirror the prompts into `evals/evals.json` to get a with-skill vs baseline benchmark, and feed the should-trigger / should-not-trigger sets above to its description optimizer.

The Phase 4 / Phase 6 runs that produced the current skill are archived in the repository under `archive/`.
