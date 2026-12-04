# Live tools: the local Bloomberg MCP server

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
`mcp-server/README.md` in the skill's GitHub repo (sthibod/blpapi-expert).
