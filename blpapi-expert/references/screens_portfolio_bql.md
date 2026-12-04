# Equity Screens (BEQS), Portfolios (BPORT) and BQL

Three request types that sit outside the BDP/BDH/BDS core. Each has a
thin xbbg wrapper, and each behaves differently enough that you should
read this section before writing code.

Status as of 2026-12-04 (xbbg 1.8.1, blpapi 3.26.10.1):

| Surface | Live-verified? | Notes |
|---|---|---|
| `beqs` (current screen) | Yes | Returns a flattened element tree, not a table. Pivot it (recipe below) |
| `beqs(asof=...)` | **Broken in xbbg 1.8.1** | Use raw blpapi with the `PiTDate` override |
| `bport` | Yes | Flattened tree like `beqs`; needs the `Client` suffix; `REFERENCE_DATE` backdating works |
| `bql` | Not yet | The API needs its own BQL entitlement; Terminal BQL (BQNT, Excel) does not imply it |
| ASKBB | Not available | No Desktop API service or xbbg function exposes it |

## BEQS: running a saved EQS screen

```python
from xbbg import blp

raw = blp.beqs("US Profitable Micro and Small Caps", backend="pandas")
# defaults: screen_type="PRIVATE" (your own screens), group="General"
# screen_type="GLOBAL" for Bloomberg-provided screens
```

Use the screen name exactly as `EQS<GO>` shows it. If the screen sits in
a folder, pass that folder name as `group=`.

### Return shape: a flattened element tree

On xbbg 1.8.1, `beqs` does **not** return one row per security. It
returns the response's element tree flattened to one row per leaf:

| column | dtype | content |
|---|---|---|
| `path` | str | e.g. `data.securityData[0].fieldData.Market Cap` |
| `type` | str | Bloomberg datatype of the leaf |
| `value_str` | str | the value when it is text |
| `value_num` | float64 | the value when it is numeric |

There are also `data.fieldDisplayUnits.*` rows describing units. The
field names are the screen's **column display labels** (`Ticker`,
`Short Name`, `Market Cap`, `NI / Profit T12M`, ...), not Bloomberg
field mnemonics, and they change whenever the screen is edited in EQS.
Verified live: a 455-security screen came back as 4,904 rows.

Pivot to one row per security:

```python
import pandas as pd

pat = r"^data\.securityData\[(\d+)\]\.(?:fieldData\.)?(.+)$"
parts = raw["path"].str.extract(pat)
rows = raw.assign(idx=parts[0], col=parts[1]).dropna(subset=["idx"])
rows["val"] = rows["value_num"].where(rows["value_num"].notna(),
                                      rows["value_str"])
screen = (rows.pivot(index="idx", columns="col", values="val")
              .sort_index(key=lambda s: s.astype(int))
              .reset_index(drop=True))
```

Check `screen.columns` before you use specific labels. Don't hardcode
them from memory.

### Backdating a screen (point-in-time)

`blp.beqs(..., asof="2026-11-04")` fails on xbbg 1.8.1 with
`BlpValidationError: Invalid argument: element 'asOfDate' not found`,
because `BeqsRequest` has no such element. Passing `PiTDate` as a kwarg
or through `overrides=` fails the same way. Bloomberg's mechanism
(developer guide §15.7) is a **field override** with `fieldId="PiTDate"`
and `value="YYYYMMDD"`. Until xbbg fixes this, use raw blpapi:

```python
import blpapi

opts = blpapi.SessionOptions()
opts.setServerHost("localhost"); opts.setServerPort(8194)
session = blpapi.Session(opts)
session.start(); session.openService("//blp/refdata")
svc = session.getService("//blp/refdata")

req = svc.createRequest("BeqsRequest")
req.set("screenName", "US Profitable Micro and Small Caps")
req.set("screenType", "PRIVATE")          # or "GLOBAL"
# req.set("Group", "General")             # only if the screen is in a group
ovr = req.getElement("overrides").appendElement()
ovr.setElement("fieldId", "PiTDate")
ovr.setElement("value", "20261104")       # YYYYMMDD
session.sendRequest(req)

while True:
    ev = session.nextEvent(5000)
    for msg in ev:
        if msg.hasElement("data"):
            for sd in msg.getElement("data").getElement("securityData").values():
                if sd.hasElement("security"):
                    print(sd.getElementAsString("security"))
                fd = sd.getElement("fieldData")   # screen columns by label
    if ev.eventType() == blpapi.Event.RESPONSE:
        break
session.stop()
```

Verified live: the same screen returned 436 securities as of
2026-11-04, against 455 on 2026-12-04.

## BPORT: portfolio holdings (PORT / PRTU)

Live-verified on xbbg 1.8.1 against a real PRTU portfolio.

```python
from xbbg import blp

raw = blp.bport("U12345678-46 Client", "PORTFOLIO_MPOSITION", backend="pandas")
```

- **The ID needs the `Client` yellow key**: `"U12345678-46 Client"`. A bare
  `"U12345678-46"` does not raise; it comes back as rows carrying
  `BAD_SEC` / `Unknown/Invalid Security` (code 15).
- **Fields** (all bulk, confirmed with `fieldInfo`):

| Field | Subfields returned |
|---|---|
| `PORTFOLIO_MEMBERS` (plural; `PORTFOLIO_MEMBER` does not exist) | `Security` |
| `PORTFOLIO_MPOSITION` | `Security`, `Position` |
| `PORTFOLIO_MWEIGHT` | `Security`, `Weight` |
| `PORTFOLIO_DATA` | `Security`, `Position`, `Market Value`, `Cost`, `Cost Date`, `Cost Fx Rate` |

- **Backdating works**: pass `REFERENCE_DATE="YYYYMMDD"` as a keyword
  or in `overrides={"REFERENCE_DATE": ...}`. Both forms give the same
  result, and an older date returned a different holdings list. (Unlike
  `beqs(asof=)`, nothing here is broken.)
- **Errors arrive as rows, not exceptions.** A bad ID (`BAD_SEC`) or a
  bad field (`BAD_FLD` / `Field not valid` / `INVALID_FIELD`) shows up
  inside the returned frame. Check for them before trusting an empty
  or short result.
- You can only read portfolios your login sees in PORT. The request is
  read-only.

### Return shape: flattened tree, like `beqs`

Columns `path`, `type`, `value_str`, `value_num`, with paths such as
`securityData[0].fieldData.PORTFOLIO_MPOSITION[3].Position`. Pivot to
one row per holding (request one bulk field per call so the indexes
don't collide):

```python
pat = r"fieldData\.(PORTFOLIO_\w+)\[(\d+)\]\.(.+)$"
parts = raw["path"].str.extract(pat)
rows = raw.assign(field=parts[0], idx=parts[1], col=parts[2]).dropna(subset=["idx"])
rows["val"] = rows["value_num"].where(rows["value_num"].notna(),
                                      rows["value_str"])
holdings = (rows.pivot(index="idx", columns="col", values="val")
                .sort_index(key=lambda s: s.astype(int))
                .reset_index(drop=True))
# e.g. columns: Security, Position
errors = raw[raw["path"].str.contains("securityError|fieldExceptions", regex=True)]
if not errors.empty:
    raise ValueError(errors[["path", "value_str"]].to_string())
```

## BQL

Not yet live-verified. On the Terminal tested, every query failed with:

```
BlpRequestError: Request failed on //blp/bqlsvc::sendQuery [...]:
Error: User not authorized to use BQL. Please contact customer service.
```

The service opens, but API access to BQL is a separate entitlement from
BQL inside the Terminal (BQNT, Excel `BQL.Query`). If a user hits this
error, tell them it is an entitlement issue for Bloomberg support to
resolve, not a code bug, and fall back to `bdp`/`bdh`/`bds` plus
`beqs` for universe screening.

When entitled, the call is:

```python
from xbbg import blp

df = blp.bql("get(px_last) for('AAPL US Equity')", backend="pandas")
# columns: id, <one column per requested item>; time-series queries
# (e.g. px_last(dates=range(-5d,0d))) add secondary columns such as
# DATE and CURRENCY
```

Bloomberg reports bad BQL items through `responseExceptions`. xbbg
surfaces these as errors such as `Undefined item: <NAME>`.

## ASKBB

ASKBB (Bloomberg's AI assistant) is Terminal-only. No Desktop API
service exposes it: on 2026-12-04, `//blp/askbb`, `//blp/ask`,
`//blp/ai` and similar names all failed with `ServiceOpenFailure`
(`The request schema or service doesn't exist`), and xbbg has no
function for it. Don't write code that claims to query ASKBB.
