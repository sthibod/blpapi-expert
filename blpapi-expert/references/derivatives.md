# Derivatives: Option Chains, Implied Vol, Vol Surfaces

Scope: listed equity / index options on US exchanges. Vol surface construction from chain data. The most hallucination-prone area of Bloomberg use because option-specific fields don't surface in everyday workflows.

> With the Bloomberg MCP server connected, `option_surface` does the
> chain pull, filtering and IV fetch described below in one call and
> returns vol in both percent and decimal. See `references/mcp_tools.md`.

## Listed options vs surface vs OTC

Three distinct things, often conflated:

- **Listed options** are individual exchange-traded contracts. Each has its own Bloomberg ticker and its own `IVOL_MID`. This is what you query when the user says "the option chain for NVDA" or "vol surface from listed options".
- **Bloomberg-fitted surface** (the OVDV grid in the Terminal) is a smoothed surface that Bloomberg builds from listed quotes plus modeling. Accessed via different fields (e.g., `IVOL_AT_MONEY_TENOR_*`) and can be queried as a regular `bdp` snapshot for specific (delta, tenor) points. Use this when the user wants smooth vol-by-tenor at standard moneyness, not contract-level data.
- **OTC options** are off-exchange, Bloomberg has fields for them but they're a separate workflow and not covered here.

The Phase 4 test 3 prompt ("vol surface for NVDA listed options expiring in the next 90 days") is the listed-options case. That's what this file covers in depth.

## Building the option chain

Bloomberg's `OPT_CHAIN` bulk field returns the list of listed option tickers for an equity (verified from `developer_guide.md` §15.3, `BDS("IBM US Equity", "OPT_CHAIN")`).

```python
from xbbg import blp

chain = blp.bds("NVDA US Equity", "OPT_CHAIN")
```

What you get back: typically a DataFrame with a single column of option-ticker strings, *not* a multi-column table with strike/expiry/IV. xbbg version differences exist; column name has been observed as `Security Description`, `ticker`, or similar. **Verify the actual shape with `chain.head()` / `chain.columns`** before downstream parsing.

If the user is working with index options (`SPX Index`) or futures options (`CL1 Comdty`), `OPT_CHAIN` works the same way, just substitute the underlying ticker.

Underlying-side bulk fields worth knowing:

- `OPT_CHAIN`: full chain (calls and puts, all expiries).
- `OPT_CHAIN_CALL_VOLATILITY_DELTA`: call IV by delta (a fitted-surface flavor; verify via apiflds).
- `OPT_CHAIN_PUT_VOLATILITY_DELTA`: put equivalent.

When the chain is large (NVDA can have thousands of listed contracts), filter early to avoid an oversized `bdp` follow-up call. Filter on expiry by parsing the option ticker, or query a per-option `OPT_EXPIRE_DT` first and filter the dataframe before pulling IV.

## Per-option fields

Once you have option tickers, query them with `bdp` for the surface inputs. The canonical set:

| Field | Meaning | Confidence | Notes |
|---|---|---|---|
| `OPT_STRIKE_PX` | Strike price | High | Standard listed-option strike field |
| `OPT_EXPIRE_DT` | Expiration date | High | Returns a Bloomberg date |
| `OPT_PUT_CALL` | Call/Put indicator | High | Returns `"C"` or `"P"` (or `"Call"` / `"Put"` depending on `returnFormattedValue`) |
| `IVOL_MID` | Implied volatility (mid) | High | **Returned in PERCENT units** (e.g. `32.5` means 32.5% IV, not 0.325). Confirmed live; do not assume decimal. |
| `IVOL_BID` | Implied vol at bid | Medium-high | Percent units, same as IVOL_MID |
| `IVOL_ASK` | Implied vol at ask | Medium-high | Percent units, same as IVOL_MID |
| `OPT_DELTA_MID` | Delta | Medium-high | Useful for delta-based smile fitting |
| `OPT_GAMMA_MID` | Gamma | Medium | Per-option Greek |
| `OPT_VEGA_MID` | Vega | Medium | Per-option Greek |
| `OPT_THETA_MID` | Theta | Medium | Per-option Greek |
| `PX_BID` / `PX_ASK` / `PX_LAST` | Quoted price | High | Standard pricing fields, work for options |
| `OPT_DAYS_EXPIRE` | Calendar days to expiration | Medium | Useful for tenor calculations |

Confidence here is "this is the field name I'd use without verification, but verify via `assets/schemas/schema_apiflds.txt` or a `FieldInfoRequest` if precision matters." Bloomberg's option field naming has variants, `IV_MID` (no leading I) and `IMPL_VOLATILITY` are not standard but get guessed often. Stick with `IVOL_*` and `OPT_*` prefixes.

```python
from xbbg import blp
from xbbg.services import Format

fields = ["OPT_STRIKE_PX", "OPT_EXPIRE_DT", "OPT_PUT_CALL", "IVOL_MID"]

# Long-format default. backend='pandas' for analyst pipelines;
# format=LONG_TYPED to get numeric Greeks/IVs as floats instead of strings.
opt_data = blp.bdp(option_tickers, fields,
                   format=Format.LONG_TYPED, backend="pandas")
```

### Type handling: bdp value dtype is mix-dependent under Format.LONG

Under the default `Format.LONG`, `bdp`'s `value` column is typed only
when every requested field is numeric; the moment a string field such
as `OPT_PUT_CALL` rides along, the whole column becomes a string dtype
(`object` on pandas 2, `str` on pandas 3) and `IVOL_MID` /
`OPT_STRIKE_PX` arrive as strings (verified xbbg 1.1.0 and 1.4.6).
Option requests almost always mix types, so two clean fixes:

```python
# Option 1, Format.LONG_TYPED. Numeric values land in value_f64.
df = blp.bdp(option_tickers, fields,
             format=Format.LONG_TYPED, backend="pandas")
# IVOL_MID rows: df.loc[df.field=="IVOL_MID", "value_f64"] is float

# Option 2, manual coercion after default LONG.
df = blp.bdp(option_tickers, fields, backend="pandas")
df["value"] = pd.to_numeric(df["value"], errors="coerce")
# coerce='ignore' to preserve "Call"/"Put" strings if mixing field types
```

Whichever you pick, **divide IVOL_MID by 100** to convert from percent
to decimal if your downstream model expects decimal IV. Bloomberg
returns `32.5` meaning 32.5%, not 0.325.

If `IVOL_MID` returns NaN for many contracts, possibilities to check:
1. The contract is illiquid (no two-sided quote).
2. The contract expired (filter for `OPT_EXPIRE_DT >= today`).
3. The Terminal's pricing-source default doesn't apply, try the `PRICING_SOURCE` override.
4. The field name is wrong on this Bloomberg version, fall back to apiflds lookup.

## Option ticker format

Bloomberg listed-option tickers historically follow:

```
{underlying} {exchange} {MM/DD/YY} {C|P}{strike} Equity
```

Examples:
- `NVDA US 12/20/24 C150 Equity`
- `AAPL UN 01/17/25 P175 Equity`
- `SPX US 06/20/25 C5500 Index` (index options use `Index` not `Equity` yellow key)
- `SPXW US 06/20/25 C5500 Index` (weekly variant, note `SPXW` underlying)

Caveats from the field:

1. **Format varies by xbbg / blpapi version.** Some return 4-digit years (`12/20/2024`). Some pad strikes (`C00150000` representing $150.00 with implied decimals). Always inspect `chain.head()` before writing a parser.
2. **The yellow key may be omitted** in `OPT_CHAIN` results, you may need to append `" Equity"` (or `" Index"` for index options) before passing to `bdp`.
3. **Whitespace can be irregular**: multiple spaces, tabs, or no spaces between fields. Use a permissive regex over a positional `.split()` if formats are mixed.

A defensive parser:

```python
import re

# Matches "NVDA US 12/20/24 C150 Equity" and "NVDA US 12/20/2024 P00150000 Equity"
PATTERN = re.compile(
    r"^(?P<und>\S+)\s+(?P<exch>\S+)\s+"
    r"(?P<expiry>\d{1,2}/\d{1,2}/\d{2,4})\s+"
    r"(?P<cp>[CP])(?P<strike>\d+(\.\d+)?)\s+"
    r"(?P<yk>Equity|Index)$"
)
```

Easier alternative: skip parsing the ticker entirely and just `bdp` for `OPT_STRIKE_PX`, `OPT_EXPIRE_DT`, `OPT_PUT_CALL`, Bloomberg returns those parsed already, removing the parsing risk.

## Filtering by expiry

Two approaches:

**A. Pull `OPT_EXPIRE_DT` first, filter the dataframe, then pull other fields.** Cheaper if the chain is large.

```python
chain = blp.bds("NVDA US Equity", "OPT_CHAIN")
tickers = chain.iloc[:, 0].tolist()  # adjust column accessor based on actual shape

expiry_df = blp.bdp(tickers, "OPT_EXPIRE_DT")
expiry_df["OPT_EXPIRE_DT"] = pd.to_datetime(expiry_df["OPT_EXPIRE_DT"])

cutoff = pd.Timestamp.today() + pd.Timedelta(days=90)
near_expiry = expiry_df[expiry_df["OPT_EXPIRE_DT"] <= cutoff].index.tolist()
```

**B. Parse the expiry from the ticker string** (no extra round-trip but parsing-format risk).

Use approach A unless you're tightly constrained on API call count.

## Constructing the surface

A "vol surface" is a (strike × expiry → IV) grid. Pivot the long-form result:

```python
# After fetching strike, expiry, IV for the filtered options:
long_df = blp.bdp(near_expiry, ["OPT_STRIKE_PX", "OPT_EXPIRE_DT",
                                "OPT_PUT_CALL", "IVOL_MID"])

# Separate calls and puts (a true surface is usually one or the other,
# or a delta-based blend). Default: use OTM options (calls above spot,
# puts below spot) to mimic the OVDV convention.
calls = long_df[long_df["OPT_PUT_CALL"].str.upper().str.startswith("C")]
puts  = long_df[long_df["OPT_PUT_CALL"].str.upper().str.startswith("P")]

call_surface = calls.pivot_table(
    index="OPT_STRIKE_PX",
    columns="OPT_EXPIRE_DT",
    values="IVOL_MID",
    aggfunc="first",  # in case of duplicate strike/expiry from different exchanges
)
```

Decisions you'll make explicit (don't silently default):

1. **Calls or puts or both?** A simple surface is one set; an OVDV-style "OTM" surface is calls above spot, puts below.
2. **Mid, bid, or ask IV?** Mid is the conventional choice; bid/ask reveal liquidity.
3. **Moneyness or strike?** Strike is what the chain returns; moneyness (`strike / spot`) is more useful for cross-expiry comparison. Convert if the user wants moneyness.
4. **NaN handling.** Some (strike, expiry) cells will be empty (illiquid contracts). Decide whether to drop columns/rows with too many NaNs, interpolate, or leave as-is.

## Vol surface: fitted (OVDV) alternative

If the user wants a clean, dense, fitted surface (OVDV-style) rather than raw listed quotes, the workflow is different:

```python
# Fitted surface points by delta and tenor.
# Field names follow the IVOL_AT_MONEY_TENOR_* / IVOL_DELTA_TENOR_* family.
# Verify exact field names via FieldInfoRequest on //blp/apiflds.

points = blp.bdp("NVDA US Equity",
                 ["IVOL_MID_RR_25D_3M", "IVOL_MID_BF_25D_3M", ...])
```

These fields name a (delta, tenor) point on Bloomberg's fitted surface. Lower hallucination risk than raw listed-option workflow but the field-name family is verbose. The user has to know what risk-reversal / butterfly / ATM points they want. Defer to the user on which fitted-surface fields are needed.

## Cross-references

- `references/reference_data.md`: `bdp` / `bds` semantics and parsing.
- `references/overrides.md`: `PRICING_SOURCE` override (relevant for illiquid contracts).
- `references/tickers_yellow_keys.md`: option ticker format catalog (Equity vs Index yellow key on options).
- `references/errors.md`: handling per-field errors when many contracts are illiquid.
- `assets/schemas/schema_apiflds.txt`: search for `OPT_*` and `IVOL_*` fields to validate names.
- `assets/examples/RefDataTableOverrideExample.py`: demonstrates Bloomberg's `OPT_CHAIN` adjacent patterns.
