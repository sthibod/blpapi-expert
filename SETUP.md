# Setup guide: Bloomberg skill and live tools for Claude

This guide takes a new user from nothing to a working setup in which
Claude can write correct Bloomberg API code and, on your Terminal PC,
pull Bloomberg data directly in a chat. Plan on 20 to 30 minutes.

There are two parts. You can install either one on its own.

| Part | What it does | Where it works |
|---|---|---|
| **Skill** (`blpapi-expert.skill`) | Teaches Claude the right Bloomberg fields, overrides, request shapes and xbbg patterns, so the code it writes is correct | claude.ai in a browser, Claude Desktop, Claude Code. No Terminal needed |
| **Live tools** (`mcp-server/`) | Lets Claude call Bloomberg itself (`bdp`, `bdh`, `bds`, screens, portfolios, option surfaces, comp tables and more) and show you the data | Claude Desktop or Claude Code, **only on the PC where your Terminal is logged in** |

If you only want better Bloomberg code from Claude, do sections 1 and 2
and stop. For live data, do everything.

---

## 1. Before you start

You need all of these for the live tools. The skill alone needs only
the first and last items.

- [ ] **A claude.ai account** with code execution turned on: Settings >
  Capabilities > "Code execution and file creation" (called "Create
  and edit files" in newer layouts). On a Team or Enterprise plan, an
  admin must also have Skills enabled for the organization.
- [ ] **A Windows PC with the Bloomberg Terminal installed, running
  and logged in.** The live tools talk to the Terminal's local API on
  that same PC. A browser login, Bloomberg Anywhere on another
  machine, or a Mac will not work.
- [ ] **Claude Desktop for Windows** installed on that PC
  (<https://claude.ai/download>) and signed in. Claude Code also works
  if you use it.
- [ ] **Python 3.11 or newer** from <https://www.python.org/downloads/>.
  In the installer, tick "Add python.exe to PATH". Check it in
  PowerShell with `py --version` or `python --version`.
- [ ] **Network access** from that PC to `pypi.org` and
  `blpapi.bloomberg.com` (Bloomberg's own package index for the
  `blpapi` library). Some corporate proxies block one or the other;
  see Troubleshooting.

### Versions this was tested with

| Component | Tested | Required |
|---|---|---|
| Python | 3.12 and 3.14.2 | 3.11 or newer |
| `xbbg` | 1.8.1 | 1.8.1 up to (not including) 2.0 |
| `blpapi` | 3.26.10.1 | latest 3.26.x from Bloomberg's index |
| `mcp` (Python SDK) | 2.3 | 2.3 up to (not including) 3.0 |

You don't install these one by one. The steps below pull the right
versions.

---

## 2. Install the skill in claude.ai

1. Download the skill file directly:
   **[blpapi-expert.skill](https://github.com/sthibod/blpapi-mcp/raw/main/blpapi-expert.skill)**.
   If you'll also install the live tools, download the whole
   repository instead (it includes the same file): on GitHub, click
   **Code > Download ZIP** and unzip it, or run
   `git clone https://github.com/sthibod/blpapi-mcp`. Put it in an
   ordinary folder, for example `C:\Users\<you>\repos\blpapi-mcp`.
2. In claude.ai (browser or Claude Desktop), go to **Customize > Skills**.
3. Click **+**, then **Create skill**, then **Upload a skill**.
4. Choose `blpapi-expert.skill`. If
   the file picker greys it out, copy it and rename the copy to
   `blpapi-expert.zip`; it is the same file.
5. Make sure the `blpapi-expert` toggle is on.

The skill now loads by itself whenever a chat mentions Bloomberg,
blpapi, xbbg, BDP/BDH/BDS, or tickers like `AAPL US Equity`.

**Updating later:** download the new `blpapi-expert.skill`, remove the
old skill in Customize > Skills, and upload the new one. Claude does
not pick up changes to the repository on its own.

**Claude Code (optional):** copy the `blpapi-expert\` folder into
`%USERPROFILE%\.claude\skills\`.

---

## 3. Install the live tools (Terminal PC only)

Open **PowerShell** (not from inside Claude) and run the blocks below
in order. Replace the first path with wherever you put the repository.

### 3a. Create a separate Python environment

The server gets its own virtual environment ("venv") so it can't
break, or be broken by, any other Python scripts you run.

```powershell
cd "C:\Users\<you>\repos\blpapi-mcp"
py -m venv "$env:USERPROFILE\blpapi-mcp\venv"
$VPY = "$env:USERPROFILE\blpapi-mcp\venv\Scripts\python.exe"
& $VPY --version
```

Keep the venv in a plain folder under your user profile as shown.
**Do not put it under `%LOCALAPPDATA%`**, and do not ask Claude
Desktop to create it for you: Claude Desktop is a packaged Windows
app, and Windows silently redirects new `%LOCALAPPDATA%` folders it
creates into the app's private storage, where they can disappear on
an app reset.

If `py` isn't found, use `python` in its place.

### 3b. Install blpapi and xbbg, and check the Terminal connection

```powershell
& $VPY blpapi-expert\assets\setup.py
```

This installs `blpapi` from Bloomberg's index and `xbbg` from PyPI
into the venv, then runs a live probe against your Terminal. It ends
with a pass/fail summary. If it can't reach the Terminal, start it and
log in, then run the line again.

### 3c. Install the server

```powershell
& $VPY -m pip install .\mcp-server
```

### 3d. Smoke test

```powershell
& $VPY -m blpapi_mcp.smoke
```

This calls every tool once with tiny requests (about 30 data points in
total) and prints what comes back. You should see real prices for
AAPL and MSFT, a few weeks of SPX closes, and an error row for the
deliberately bad ticker `BADTICKER US Equity`. That error row is
expected.

To include your own saved screen and portfolio in the test, set these
first (use your own names, see section 5):

```powershell
$env:BLP_SMOKE_SCREEN = "Your EQS screen name"
$env:BLP_SMOKE_PORTFOLIO = "Your PRTU ID"
```

### 3e. Print the paths you'll need next

```powershell
$VPY
"$env:USERPROFILE\blpapi-mcp\usage.json"
```

---

## 4. Connect the tools to Claude Desktop

1. In Claude Desktop, open **Settings > Developer > Edit Config**. This
   opens `claude_desktop_config.json`.
2. Add a `bloomberg` entry under `mcpServers`, using the two paths from
   step 3e. In JSON every backslash must be doubled (`\\`). If the
   file already has other servers, add this entry next to them, with
   a comma between entries.

```json
{
  "mcpServers": {
    "bloomberg": {
      "command": "C:\\Users\\<you>\\blpapi-mcp\\venv\\Scripts\\python.exe",
      "args": ["-m", "blpapi_mcp"],
      "env": {
        "BLP_MCP_DAILY_POINTS": "50000",
        "BLP_MCP_USAGE_FILE": "C:\\Users\\<you>\\blpapi-mcp\\usage.json"
      }
    }
  }
}
```

3. Save the file. **Fully quit Claude Desktop** from the system tray
   (right-click the icon, Quit), not just the window, then reopen it.
4. Start a new chat and open the tools menu. You should see
   `bloomberg` with about 15 tools.

**Claude Code (optional):** register the same server once for all
projects. In PowerShell, use `claude.cmd` rather than `claude` so the
`--` separator gets through:

```powershell
claude.cmd mcp add --env BLP_MCP_DAILY_POINTS=50000 BLP_MCP_USAGE_FILE="$env:USERPROFILE\blpapi-mcp\usage.json" --transport stdio --scope user bloomberg -- "$VPY" -m blpapi_mcp
```

Using the same `BLP_MCP_USAGE_FILE` in both clients makes them share
one daily counter.

### First prompts to try

- "How much Bloomberg data have we used today?"
- "What are AAPL, MSFT and NVDA's last price, market cap and forward P/E?"
- "Build a comp table for NVDA against its Bloomberg peers, in USD."
- "Pull SPX weekly closes for the last two years and summarize drawdowns."
- "What's the Bloomberg field for EV to next-twelve-months EBITDA?"

---

## 5. What will be different from someone else's setup

The software is the same for everyone. The data behind it belongs to
your Bloomberg login, so expect these differences:

- **Entitlements.** You only get what your Bloomberg subscription
  allows: exchanges, real-time versus delayed prices, estimates,
  and so on. A field that works for a colleague can come back empty or
  as an error for you.
- **Daily budget.** Bloomberg limits API usage per user per day and
  doesn't publish the exact numbers. The server keeps its own
  conservative counter (default 50,000 data points a day) and refuses
  a request that would go over, before anything is sent to Bloomberg.
  Ask Claude "how much Bloomberg data have we used today?" to check.
  The per-call caps are set with `BLP_MCP_*` variables in the `env`
  block of the config:

  | Limit | Default | Variable |
  |---|---|---|
  | Tickers per call | 50 | `BLP_MCP_MAX_TICKERS` |
  | Fields per call | 25 | `BLP_MCP_MAX_FIELDS` |
  | Rows returned per call | 5,000 | `BLP_MCP_MAX_ROWS` |
  | `bdh` window | 3,660 days | `BLP_MCP_MAX_BDH_DAYS` |
  | Intraday bar window | 10 days | `BLP_MCP_MAX_BAR_DAYS` |
  | Intraday tick window | 120 minutes | `BLP_MCP_MAX_TICK_MINUTES` |
  | Daily data points | 50,000 | `BLP_MCP_DAILY_POINTS` |

  Raise a limit only if you know your entitlement allows it.
- **Screens and portfolios are your own.** `run_screen` runs saved
  `EQS<GO>` screens that your login can see, by the name EQS shows.
  `portfolio_holdings` needs your own PRTU portfolio ID (find it in
  `PRTU<GO>`; it looks like `U12345678-46`). Someone else's screen or
  portfolio won't appear unless they share it with you in the
  Terminal.
- **Capital IQ cross-checks are optional.** The skill tells Claude to
  cross-check suspicious ratios against S&P Capital IQ when that
  connector is also in the chat. Without it, Claude recomputes from
  Bloomberg inputs only. Nothing breaks.
- **BQL through the API needs its own entitlement.** Using BQL in the
  Terminal or Excel does not mean the API allows it. If you see
  "User not authorized to use BQL", ask Bloomberg support (`HELP HELP`)
  to enable API BQL for your login. Everything else works without it.

---

## 6. Bloomberg's terms: keep it local

The live tools use the Bloomberg **Desktop API**, which is licensed to
the individual logged-in Terminal user. In practice:

- Use the data yourself, on the PC where your Terminal runs. The
  server only talks to Claude on that PC and opens no network port.
  Don't expose it over a network, tunnel or shared server, and don't
  run it for other people.
- Don't redistribute data you pull (for example, by sending raw
  extracts to people who don't have their own Bloomberg license).
  Each person should pull their own data with their own login.
- Don't use it to feed automated pipelines off your PC (cloud jobs,
  GitHub Actions, shared databases).

This is a summary, not legal advice. Your firm's Bloomberg agreement
governs; check with your compliance team or Bloomberg rep if you're
unsure about a use.

---

## 7. Updating

```powershell
cd "C:\Users\<you>\repos\blpapi-mcp"
git pull                     # or download the ZIP again
$VPY = "$env:USERPROFILE\blpapi-mcp\venv\Scripts\python.exe"
& $VPY -m pip install --upgrade .\mcp-server
```

Then fully quit and reopen Claude Desktop, and re-upload the skill
(section 2) if `blpapi-expert.skill` changed.

---

## 8. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `python` opens the Microsoft Store, or "not recognized" | Python isn't on PATH. Reinstall from python.org with "Add python.exe to PATH" ticked, or use `py`. |
| `pip` can't reach `blpapi.bloomberg.com` or `pypi.org` | Corporate proxy or firewall. Ask IT to allow both hosts, or set `HTTPS_PROXY` to your proxy before running pip. |
| `No module named blpapi` or "xbbg could not be imported" | The config points at a different Python than the venv. `command` must be the venv's `python.exe` from step 3e. |
| Setup or smoke test says it can't connect, or "Is the Bloomberg Terminal running" | Start the Terminal and log in on this PC, then retry. You don't need to restart Claude. |
| `bloomberg` tools don't appear in Claude Desktop | Check the JSON (doubled backslashes, commas between servers), confirm the `command` path exists, then fully quit from the tray and reopen. Logs are under Settings > Developer. |
| The venv folder vanished | It was created under `%LOCALAPPDATA%` or from inside Claude Desktop. Recreate it from PowerShell as in step 3a. |
| "Daily budget" refusal | Narrow the request (fewer tickers, fields or days), or wait for the reset at local midnight. |
| Claude Desktop and Claude Code show different usage totals | Set the same `BLP_MCP_USAGE_FILE` path in both configs. |
| A screen comes back empty or "not found" | Use the name exactly as `EQS<GO>` shows it. Your own screens are `PRIVATE`; Bloomberg's are `GLOBAL`. If it sits in a folder, Claude needs the folder name too. |
| Portfolio returns nothing useful | Use the PRTU ID, not the display name. The server adds the `Client` suffix for you. |
| "User not authorized to use BQL" | API BQL isn't enabled for your login. See section 5. |
| A field comes back empty for you but not for a colleague | Entitlements differ. Ask Claude to run `field_info` on it, or check `FLDS<GO>`. |
| claude.ai rejects the skill upload | Upload `blpapi-expert.skill` exactly as shipped (rename to `.zip` if needed). Don't unzip and re-zip it by hand: the archive must have `SKILL.md` at its top level. |
| `claude mcp add` fails with `unknown option '-m'` | Use `claude.cmd` in PowerShell, as shown in section 4. |

More detail on the server, its guardrails and the sanity flags it adds
to results: [`mcp-server/README.md`](mcp-server/README.md).
