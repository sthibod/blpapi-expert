# blpapi-mcp: live Bloomberg tools for Claude

A small local MCP server that lets Claude call Bloomberg directly from
the Terminal on your PC. It wraps `xbbg` and exposes these tools:

| Tool | Bloomberg equivalent | Use for |
|---|---|---|
| `bdp` | BDP / ReferenceDataRequest | Current values: price, market cap, ratios, estimates |
| `bdh` | BDH / HistoricalDataRequest | Time series at daily to yearly frequency |
| `bds` | BDS (bulk fields) | Index members, dividend history, holders |
| `intraday_bars` | IntradayBarRequest | OHLCV bars, 1 minute and up |
| `intraday_ticks` | IntradayTickRequest | Individual prints over short windows |
| `field_search` | FLDS <GO> | Find the right field mnemonic by keyword |
| `field_info` | FLDS <GO> | Confirm a field exists and see its type |
| `security_lookup` | Security finder | Find a ticker and yellow key by name |
| `run_screen` | EQS <GO> | Run a saved equity screen, today or point-in-time |
| `portfolio_holdings` | PORT / PRTU | Positions, weights or cost data for a portfolio |
| `option_surface` | OMON / OVDV inputs | Listed option chain with implied vols, filtered by expiry and moneyness |
| `curve_lookup` | CRVF <GO> | Find yield-curve IDs by country, currency or type |
| `govt_lookup` | Govt security finder | Find government bonds by issuer ticker |
| `comp_table` | RV <GO> | Peer valuation table with medians and sanity flags |
| `usage` | (none) | Today's data usage against the daily budget |

The `blpapi-expert` skill in this repo teaches Claude how to use these
tools well: which fields and overrides to use and how to read the output.
Install both.

## What it can and cannot reach

- **Local only.** The server talks to Claude over stdio. Claude Desktop
  or Claude Code starts it as a child process and it opens no network
  port. It works only on the PC where the Bloomberg Terminal is
  running and logged in.
- **Not available from** claude.ai in a browser, the mobile app, or
  GitHub Actions. They can't reach your PC's Terminal.
- **Keep it that way.** Bloomberg's Desktop API terms limit data to the
  logged-in user's own use. Do not expose this server over a network,
  tunnel, or shared host.

## Guardrails

Every limit can be changed with an environment variable in the client
config (see below).

| Limit | Default | Variable |
|---|---|---|
| Tickers per call | 50 | `BLP_MCP_MAX_TICKERS` |
| Fields per call | 25 | `BLP_MCP_MAX_FIELDS` |
| Rows returned to Claude per call | 5,000 | `BLP_MCP_MAX_ROWS` |
| `bdh` window | 3,660 calendar days | `BLP_MCP_MAX_BDH_DAYS` |
| `intraday_bars` window | 10 days | `BLP_MCP_MAX_BAR_DAYS` |
| `intraday_ticks` window | 120 minutes | `BLP_MCP_MAX_TICK_MINUTES` |
| Daily data points | 50,000 | `BLP_MCP_DAILY_POINTS` |

How the daily budget works:

- A **data point** is one value returned: one security and field for
  `bdp`, one security, field and date for `bdh`, and one row for `bds`,
  bars and ticks. This is a conservative stand-in for Bloomberg's own
  usage accounting, which Bloomberg doesn't publish.
- Before each request the server estimates its size and refuses it if
  the estimate would push today's total over the budget. Nothing is
  sent to Bloomberg in that case. After the request it records the
  actual count.
- Totals are stored in `%LOCALAPPDATA%\blpapi-mcp\usage.json` by
  default and reset at local midnight. Set `BLP_MCP_USAGE_FILE` to the
  same plain path (outside `%LOCALAPPDATA%`) in both the Claude Desktop
  and Claude Code configs, as shown below. Claude Desktop's packaged
  app redirects `%LOCALAPPDATA%` writes, so without this the two
  clients keep separate counters.
- The counter also records how many unique securities were requested
  today, since Bloomberg limits those as well.
- `field_search`, `field_info` and `security_lookup` return metadata,
  not market data, so they are not counted.
- `run_screen`, `portfolio_holdings`, `option_surface` and
  `comp_table` count one point per value returned. An option surface
  counts the chain pull as one point (it is a list of tickers, not
  prices) plus each value for the contracts it prices. `curve_lookup`
  and `govt_lookup` are metadata and are not counted.

## Install (Windows, on the Terminal PC)

First time? [SETUP.md](../SETUP.md) at the repository root walks
through the whole setup step by step. The short version follows.

You need Python 3.11 or newer with `blpapi` and `xbbg` working. The
skill's setup script handles that and checks the Terminal connection:

```powershell
cd "C:\path\to\blpapi-expert"
python blpapi-expert\assets\setup.py
```

Then give the server its own virtual environment, so your other
scripts keep whatever xbbg version they use. Put it in a plain folder
under your user profile, **not** under `%LOCALAPPDATA%`: when the
install runs from inside the Claude Desktop app (a packaged Windows
app), Windows silently redirects new `%LOCALAPPDATA%` folders into the
app's private storage, where an app reset deletes them.

```powershell
python -m venv "$env:USERPROFILE\blpapi-mcp\venv"
$VPY = "$env:USERPROFILE\blpapi-mcp\venv\Scripts\python.exe"
& $VPY -m pip install --index-url=https://blpapi.bloomberg.com/repository/releases/python/simple/ blpapi
& $VPY -m pip install .\mcp-server
```

`$VPY` is the full Python path the MCP config needs.

(To include your own screen and portfolio in the smoke test, set
`$env:BLP_SMOKE_SCREEN` to a screen name and `$env:BLP_SMOKE_PORTFOLIO`
to a PRTU ID first.)

Run the live smoke test. It makes about 30 data points of tiny
requests through every tool and prints the results:

```powershell
& $VPY -m blpapi_mcp.smoke
```

## Register with Claude Desktop

1. In Claude Desktop, open **Settings > Developer > Edit Config**. That
   opens `claude_desktop_config.json` in the right location for your
   install.
2. Add the server under `mcpServers`, using the Python path from above
   (double the backslashes in JSON):

```json
{
  "mcpServers": {
    "bloomberg": {
      "command": "C:\\Users\\you\\blpapi-mcp\\venv\\Scripts\\python.exe",
      "args": ["-m", "blpapi_mcp"],
      "env": {
        "BLP_MCP_DAILY_POINTS": "50000",
        "BLP_MCP_USAGE_FILE": "C:\\Users\\you\\blpapi-mcp\\usage.json"
      }
    }
  }
}
```

3. Fully quit Claude Desktop from the system tray, not just the window,
   then reopen it. The tools appear under the tools menu in a new chat.

## Register with Claude Code

From a terminal on the same PC:

```powershell
claude mcp add --env BLP_MCP_DAILY_POINTS=50000 BLP_MCP_USAGE_FILE=C:\Users\you\blpapi-mcp\usage.json --transport stdio --scope user bloomberg -- "C:\Users\you\blpapi-mcp\venv\Scripts\python.exe" -m blpapi_mcp
```

In PowerShell, call `claude.cmd` instead of `claude` if you see
`error: unknown option '-m'`: the `claude.ps1` shim swallows the `--`
separator.

`--scope user` makes it available in every project on this PC. Check
it with `claude mcp list`, or run `/mcp` inside a session.

## Sanity flags

`bdp` adds a `sanity_flags` list when something in the result deserves
a second look. It makes no extra Bloomberg calls:

- a ratio-like field (P/E, yield, margin, EV multiples) under half or
  over double the median of the securities in the same request (needs
  three or more);
- a zero or negative P/E;
- two money-like fields for one security that differ by 10,000x or
  more, which usually means one is in raw units and one in millions.

Flags are prompts to check, not verdicts. The skill tells Claude to
recompute a flagged ratio from its inputs and, when the S&P Capital IQ
connector is in the same chat, to cross-check it there.

## Try it

- "Build a comp table for NVDA against its Bloomberg peers, in USD."
- "Show the NVDA implied vol skew for the nearest monthly expiry."
- "Find the US Treasury actives curve and show its tenor rates."
- "Run my EQS screen 'My Value Screen' and compare the 10 largest on EV/EBITDA."
- "Show the positions in portfolio U12345678-46 and their weights."

- "What are AAPL, MSFT and NVDA's last price, market cap and forward P/E?"
- "Pull SPX weekly closes for the last two years and summarize drawdowns."
- "List the top 10 SPX members by weight."
- "Show AAPL 5-minute bars for yesterday's open."
- "What's the Bloomberg field for EV to next-twelve-months EBITDA?"
- "How much Bloomberg data have we used today?"

## Troubleshooting

- **Tools don't appear:** confirm the `command` path exists and that
  `python -m blpapi_mcp.smoke` works from a terminal. Claude Desktop
  logs are under **Settings > Developer**.
- **"xbbg could not be imported":** the config points at a different
  Python than the one with xbbg installed. Use the `sys.executable` path.
- **"Is the Bloomberg Terminal running":** start and log in to the
  Terminal, then retry. You don't need to restart the client.
- **"Daily budget" refusal:** narrow the request, or raise
  `BLP_MCP_DAILY_POINTS` if you know your entitlement allows more.

## Development

```bash
pip install -e "./mcp-server[test]" --no-deps
pip install "mcp>=2.3,<3" pandas pytest
pytest mcp-server/tests
```

The tests use a fake `xbbg` and run anywhere. They don't need a Terminal.
