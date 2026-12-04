# Live tools: the local Bloomberg MCP server

If tools named `bdp`, `bdh`, `bds`, `intraday_bars`, `intraday_ticks`,
`field_search`, `field_info`, `security_lookup`, `run_screen`,
`portfolio_holdings`, `option_surface`, `curve_lookup`, `govt_lookup`,
`comp_table` and `usage` are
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

## Screens and portfolios

- `run_screen(screen_name)` runs a saved EQS screen and returns one
  row per security. Columns are the screen's display labels (`Ticker`,
  `Market Cap`, ...), not mnemonics, and their units are whatever the
  screen shows (often millions). To compare the results on other
  fields, add the yellow key to each ticker (`"AAA US"` becomes
  `"AAA US Equity"`) and pass them to `bdp`. `as_of="YYYY-MM-DD"` runs
  the screen point-in-time. Ask the user for the exact screen name;
  don't guess it.
- `portfolio_holdings(portfolio_id)` returns PORT / PRTU holdings.
  The ID is the PRTU ID (`U12345678-46`), not the display name; ask
  the user for it. `field` picks positions, weights, or the fuller
  `PORTFOLIO_DATA` (market value, cost). `as_of` backdates.

## Option surface, curves and comp tables

- `option_surface(underlying)` returns listed contracts within
  `max_days` and `moneyness_band` of spot, one row each, with
  `ivol_pct` (Bloomberg's number: 32.5 means 32.5%) and
  `ivol_decimal` (0.325). Use `ivol_decimal` in any pricing formula
  and `ivol_pct` when quoting vol to the user; never mix them. The
  default `side="otm"` gives calls above spot and puts below. These
  are raw listed quotes, so expect gaps (`contracts_without_ivol`)
  and bid/ask noise in the wings; it is not Bloomberg's fitted OVDV
  surface. Read `notes`: it reports dropped contracts, SPX/SPXW style
  duplicates merged into one row, and warns if the feed looks like
  decimals. For the skew at one expiry, filter
  the rows by `expiry`; for term structure, take the strike nearest
  `moneyness` 1.0 at each expiry.
- `curve_lookup(country=..., currency=..., curve_type=...)` finds
  yield-curve IDs (`YCGT0025 Index` style); `curve_type` takes
  Bloomberg's values (`GOVT`, `IRS`). Then pull the curve with
  `bds(<curve>, "CURVE_TENOR_RATES")` (tenor, bid/mid/ask yield) or
  its constituents with `bds(<curve>, "CURVE_MEMBERS")`.
  `govt_lookup("T")` finds government bonds by issuer ticker (`T`,
  `DBR`, `UKT`, `JGB`); pass each `parseky` to `bdp` exactly as
  returned (Bunds come back with a ` Corp` key, not ` Govt`).
- `comp_table(tickers=[...])` or `comp_table(peers_of="NVDA US
  Equity")` builds a valuation table in one call: price, market cap
  and EV (both in millions), trailing and forward P/E, EV/EBITDA,
  P/S, P/B, dividend yield, a median row and `sanity_flags`. With
  `peers_of`, the peer set is Bloomberg's `BLOOMBERG_PEERS` list in
  Bloomberg's order; say so, and offer to swap names, because that
  list is broad (it can mix suppliers, customers and megacaps). Pass
  `currency="USD"` when the set spans currencies. Use this instead of
  hand-building the same `bdp` call.

## Sanity checks before reporting numbers

A wrong number stated confidently is the worst outcome here. Before
presenting valuation ratios, estimates or anything the user may act on:

1. **Read `sanity_flags`.** `bdp` adds this list when a ratio is a
   peer outlier (under half or over double the median of the request),
   a P/E is zero or negative, or money fields in one call differ by
   10,000x (raw units vs millions). Never drop a flag silently: either
   resolve it or report it next to the number.
2. **Recompute outliers from their inputs.** For a forward P/E, pull
   `BEST_EPS` with the same `BEST_FPERIOD_OVERRIDE` and `PX_LAST`, and
   check price / EPS. Check the estimate is current: look at
   `BEST_EPS_4WK_UP` / `BEST_EPS_4WK_DN` (revision counts) and whether
   a recent split or fiscal-year change could have left the consensus
   on a different share basis than the price.
3. **Cross-check against S&P Capital IQ when its tools are in the
   same chat** (for example `get_consensus_estimates_from_identifiers`,
   `get_capitalization_from_identifiers`,
   `get_financial_line_item_from_identifiers`). Do this for any flagged
   value, and for the headline figures of a comparison the user will
   present. Match the definitions first: same fiscal period or
   forward window, same currency, same share basis. Then compare:
   - within about 10%: normal vendor difference, report the Bloomberg
     value;
   - 10% to 20%: report both and name the likely cause (different
     estimate sets, period alignment);
   - over 20%: treat the Bloomberg value as unconfirmed. Show both
     figures, say which inputs differ, and don't build conclusions on
     it until the user has looked.
   The two vendors rarely match exactly, so the goal is catching
   outliers, not reconciling to the penny. If Capital IQ isn't
   connected, say the figure wasn't cross-checked.
4. **State what was checked.** One line under the table is enough:
   which values were flagged, what the recompute or cross-check
   showed, and anything left unverified.

Setup and registration for Claude Desktop and Claude Code:
`mcp-server/README.md` in the skill's GitHub repo (sthibod/blpapi-expert).
