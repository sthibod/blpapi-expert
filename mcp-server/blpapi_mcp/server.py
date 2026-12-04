"""Local MCP server that gives Claude live Bloomberg tools through xbbg.

Runs over stdio only: the MCP client (Claude Desktop or Claude Code)
starts it as a child process on the same PC as the logged-in Bloomberg
Terminal. It opens no network port.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict
from statistics import median
from datetime import date, datetime, timedelta
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import sanity
from .guardrails import Limits, LimitExceeded, UsageCounter, check_count, default_usage_path

INSTRUCTIONS = """\
Live Bloomberg data from the user's own Terminal (Desktop API, via xbbg).
Tickers need a yellow key: "AAPL US Equity", "SPX Index", "EURUSD Curncy".
Field mnemonics are easy to get wrong: if you are not sure a field or
override exists, call field_search or field_info first. If you are not
sure of a ticker, call security_lookup. Pull only what the question needs:
every call counts toward a daily data budget (see usage). Data is for the
user's own use; do not suggest exporting or redistributing it."""

mcp = MCPServer("bloomberg", instructions=INSTRUCTIONS)

LIMITS = Limits.from_env()
USAGE = UsageCounter(default_usage_path(), LIMITS.daily_points)

_BLP: Any = None  # xbbg.blp, loaded on first use; tests replace it with a fake

ERROR_FIELD = "__SECURITY_ERROR__"
VALUE_COLUMNS = ("value_f64", "value_i64", "value_str", "value_bool",
                 "value_date", "value_ts", "value_time", "value")


def _blp() -> Any:
    global _BLP
    if _BLP is None:
        try:
            import xbbg
            from xbbg import blp
        except ImportError as exc:
            raise ToolError(
                f"xbbg could not be imported ({exc}). Run `python assets/setup.py` "
                "from the blpapi-expert skill on this PC, then restart the MCP client."
            ) from exc
        try:
            # Name the key column `security` now (xbbg 1.8+), which avoids a
            # FutureWarning and matches the next major release.
            xbbg.configure(key_column="security")
        except TypeError:
            pass  # older xbbg without key_column: the column stays `ticker`
        _BLP = blp
    return _BLP


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _as_list(value: str | list[str]) -> list[str]:
    items = [value] if isinstance(value, str) else list(value)
    out = [s.strip() for s in items if s and s.strip()]
    if not out:
        raise ToolError("At least one value is required.")
    return out


def _key_col(df) -> str:
    for name in ("security", "ticker"):
        if name in df.columns:
            return name
    raise ToolError(f"Unexpected xbbg result shape: no security column in {list(df.columns)}")


def _clean(value: Any) -> Any:
    """Make one cell JSON-safe and readable."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):  # numpy scalar
        return _clean(value.item())
    try:
        import pandas as pd
        if pd.isna(value):
            return None
    except (TypeError, ValueError, ImportError):
        pass
    return value


def _coalesce(row: dict) -> Any:
    """First non-null value column from a LONG / LONG_TYPED row."""
    for col in VALUE_COLUMNS:
        if col in row:
            v = _clean(row[col])
            if v is not None:
                return v
    return None


def _records(df) -> list[dict]:
    return [{k: _clean(v) for k, v in rec.items()} for rec in df.to_dict(orient="records")]


def _table(rows: list[dict], columns: list[str], max_rows: int) -> dict:
    truncated = len(rows) > max_rows
    shown = rows[:max_rows]
    return {
        "columns": columns,
        "rows": [[r.get(c) for c in columns] for r in shown],
        "row_count": len(rows),
        "truncated": truncated,
        **({"note": f"Showing the first {max_rows} of {len(rows)} rows."}
           if truncated else {}),
    }


def _bloomberg_error(exc: Exception) -> ToolError:
    msg = str(exc) or type(exc).__name__
    hint = ""
    low = msg.lower()
    if "session" in low or "connect" in low or "8194" in low:
        hint = " Is the Bloomberg Terminal running and logged in on this PC?"
    elif "not found" in low or "invalid" in low:
        hint = " Check the field or override name with field_search / field_info."
    return ToolError(f"Bloomberg request failed: {msg}.{hint}")


def _overrides(overrides: dict[str, Any] | None) -> dict[str, Any]:
    if not overrides:
        return {}
    if not isinstance(overrides, dict):
        raise ToolError("overrides must be an object like {\"EQY_FUND_CRNCY\": \"USD\"}.")
    return {str(k): v for k, v in overrides.items()}


def _parse_date(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ToolError(f"{name} must be YYYY-MM-DD, got {value!r}.") from exc


def _parse_dt(value: str, name: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ToolError(f"{name} must be 'YYYY-MM-DD HH:MM', got {value!r}.") from exc


def _guard(fn):
    """Turn guardrail refusals into clear tool errors."""
    try:
        return fn()
    except LimitExceeded as exc:
        raise ToolError(str(exc)) from exc


PERIOD_DAYS = {"DAILY": 1, "WEEKLY": 7, "MONTHLY": 30, "QUARTERLY": 91,
               "SEMI_ANNUALLY": 182, "YEARLY": 365}

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool(annotations=READ_ONLY)
async def bdp(
    tickers: str | list[str],
    fields: str | list[str],
    overrides: dict[str, Any] | None = None,
) -> dict:
    """Current / point-in-time values (Bloomberg BDP, ReferenceDataRequest).

    One row per ticker, one column per field. Use for snapshots: price,
    market cap, ratios, descriptive fields, consensus estimates.

    Args:
        tickers: One ticker or a list, with yellow key ("AAPL US Equity").
        fields: One field mnemonic or a list ("PX_LAST", "CUR_MKT_CAP").
        overrides: Bloomberg field overrides, e.g. {"EQY_FUND_CRNCY": "USD"}
            or {"BEST_FPERIOD_OVERRIDE": "1BF"}.
    """
    tks, flds = _as_list(tickers), _as_list(fields)
    _guard(lambda: (check_count("tickers", len(tks), LIMITS.max_tickers, "BLP_MCP_MAX_TICKERS"),
                    check_count("fields", len(flds), LIMITS.max_fields, "BLP_MCP_MAX_FIELDS"),
                    USAGE.check(len(tks) * len(flds))))
    try:
        df = await _blp().abdp(tks, flds, backend="pandas", format="long_typed",
                               include_security_errors=True, **_overrides(overrides))
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    key = _key_col(df)
    wide: dict[str, dict] = {}
    errors = []
    for rec in df.to_dict(orient="records"):
        sec, fld, val = rec[key], rec["field"], _coalesce(rec)
        if fld == ERROR_FIELD:
            errors.append({"security": sec, "message": val})
            continue
        wide.setdefault(sec, {"security": sec})[fld] = val
    rows = [wide.get(t, {"security": t}) for t in tks if t in wide]
    no_data = [t for t in tks if t not in wide and not any(e["security"] == t for e in errors)]
    points = sum(1 for r in rows for f in flds if r.get(f) is not None)
    out = _table(rows, ["security", *flds], LIMITS.max_rows)
    if errors:
        out["security_errors"] = errors
    if no_data:
        out["no_data"] = no_data
    flags = sanity.check(rows, flds)
    if flags:
        out["sanity_flags"] = flags
    out["usage"] = USAGE.record(points, tks)
    return out


@mcp.tool(annotations=READ_ONLY)
async def bdh(
    tickers: str | list[str],
    fields: str | list[str],
    start_date: str,
    end_date: str | None = None,
    periodicity: Literal["DAILY", "WEEKLY", "MONTHLY", "QUARTERLY",
                         "SEMI_ANNUALLY", "YEARLY"] = "DAILY",
    overrides: dict[str, Any] | None = None,
) -> dict:
    """Historical time series (Bloomberg BDH, HistoricalDataRequest).

    One row per security and date, one column per field. Prefer a lower
    periodicity (WEEKLY / MONTHLY) for long windows; it costs far less.

    Args:
        tickers: One ticker or a list, with yellow key.
        fields: One field or a list ("PX_LAST", "PX_VOLUME", "BEST_EPS").
        start_date: YYYY-MM-DD.
        end_date: YYYY-MM-DD; defaults to today.
        periodicity: Sampling frequency (periodicitySelection).
        overrides: Request elements or field overrides, e.g.
            {"currency": "EUR"}, {"adjustmentSplit": true},
            {"nonTradingDayFillOption": "ALL_CALENDAR_DAYS"}.
    """
    tks, flds = _as_list(tickers), _as_list(fields)
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date") if end_date else date.today()
    if end < start:
        raise ToolError("end_date is before start_date.")
    span = (end - start).days + 1
    periods = max(1, math.ceil(span / PERIOD_DAYS[periodicity]))
    if periodicity == "DAILY":
        periods = max(1, math.ceil(span * 5 / 7))  # trading days, roughly
    _guard(lambda: (check_count("tickers", len(tks), LIMITS.max_tickers, "BLP_MCP_MAX_TICKERS"),
                    check_count("fields", len(flds), LIMITS.max_fields, "BLP_MCP_MAX_FIELDS"),
                    check_count("calendar days", span, LIMITS.max_bdh_days, "BLP_MCP_MAX_BDH_DAYS"),
                    USAGE.check(len(tks) * len(flds) * periods)))
    try:
        df = await _blp().abdh(tks, flds, start_date=start.isoformat(), end_date=end.isoformat(),
                               backend="pandas", periodicitySelection=periodicity,
                               **_overrides(overrides))
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    key = _key_col(df)
    wide: dict[tuple, dict] = {}
    for rec in df.to_dict(orient="records"):
        sec, d = rec[key], _clean(rec["date"])
        wide.setdefault((sec, d), {"security": sec, "date": d})[rec["field"]] = _coalesce(rec)
    rows = sorted(wide.values(), key=lambda r: (tks.index(r["security"])
                                                  if r["security"] in tks else len(tks), str(r["date"])))
    points = sum(1 for r in rows for f in flds if r.get(f) is not None)
    out = _table(rows, ["security", "date", *flds], LIMITS.max_rows)
    no_data = [t for t in tks if not any(r["security"] == t for r in rows)]
    if no_data:
        out["no_data"] = no_data
    out["usage"] = USAGE.record(points, tks)
    return out


@mcp.tool(annotations=READ_ONLY)
async def bds(
    ticker: str,
    field: str,
    overrides: dict[str, Any] | None = None,
) -> dict:
    """Bulk / table fields (Bloomberg BDS): one row per array element.

    Examples: INDX_MEMBERS (index constituents), DVD_HIST_ALL (dividend
    history), TOP_20_HOLDERS_PUBLIC_FILINGS, ERN_ANN_DT_AND_PER,
    SUPPLY_CHAIN_SUPPLIERS. Column names are Bloomberg's own labels.

    Args:
        ticker: One ticker with yellow key.
        field: One bulk field mnemonic.
        overrides: e.g. {"DVD_START_DT": "20200101", "DVD_END_DT": "20241231"}.
    """
    tk, fld = _as_list(ticker)[0], _as_list(field)[0]
    _guard(lambda: USAGE.check(1))
    try:
        df = await _blp().abds(tk, fld, backend="pandas", **_overrides(overrides))
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    key = _key_col(df) if len(df.columns) else "security"
    cols = [c for c in df.columns if c not in (key, "field")]
    rows = _records(df[cols]) if cols else []
    out = _table(rows, cols, LIMITS.max_rows)
    out["security"], out["field"] = tk, fld
    out["usage"] = USAGE.record(len(rows), [tk])
    return out


@mcp.tool(annotations=READ_ONLY)
async def intraday_bars(
    ticker: str,
    start_datetime: str,
    end_datetime: str,
    interval_minutes: int = 5,
    event_type: Literal["TRADE", "BID", "ASK", "BID_BEST", "ASK_BEST",
                        "BEST_BID", "BEST_ASK"] = "TRADE",
    timezone: str = "exchange",
) -> dict:
    """Intraday OHLCV bars (Bloomberg IntradayBarRequest, xbbg bdib).

    Bloomberg keeps roughly 140 days of intraday history.

    Args:
        ticker: One ticker with yellow key.
        start_datetime / end_datetime: 'YYYY-MM-DD HH:MM', read in `timezone`.
        interval_minutes: Bar size in minutes (1 to 1440).
        event_type: Which prints to bar.
        timezone: How to read the inputs and label the output times:
            "exchange" (the ticker's exchange, default), "UTC", "local",
            "NY", "LN", "TK", "HK" or an IANA zone like "America/New_York".
    """
    tk = _as_list(ticker)[0]
    start, end = _parse_dt(start_datetime, "start_datetime"), _parse_dt(end_datetime, "end_datetime")
    if end <= start:
        raise ToolError("end_datetime must be after start_datetime.")
    if not 1 <= interval_minutes <= 1440:
        raise ToolError("interval_minutes must be between 1 and 1440.")
    days = (end - start) / timedelta(days=1)
    est = math.ceil((end - start) / timedelta(minutes=interval_minutes))
    _guard(lambda: (check_count("days of bars", math.ceil(days), LIMITS.max_bar_days,
                                "BLP_MCP_MAX_BAR_DAYS"),
                    USAGE.check(min(est, LIMITS.max_rows))))
    try:
        df = await _blp().abdib(tk, start_datetime=start.isoformat(sep=" "),
                                end_datetime=end.isoformat(sep=" "), interval=interval_minutes,
                                typ=event_type, backend="pandas",
                                request_tz=timezone, output_tz=timezone)
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    key = _key_col(df) if len(df.columns) else "security"
    cols = [c for c in df.columns if c not in (key, "value")]
    rows = _records(df[cols]) if cols else []
    out = _table(rows, cols, LIMITS.max_rows)
    out["security"], out["timezone"] = tk, timezone
    out["usage"] = USAGE.record(len(rows), [tk])
    return out


@mcp.tool(annotations=READ_ONLY)
async def intraday_ticks(
    ticker: str,
    start_datetime: str,
    end_datetime: str,
    event_types: list[str] | None = None,
    timezone: str = "exchange",
) -> dict:
    """Tick-level prints (Bloomberg IntradayTickRequest, xbbg bdtick).

    Ticks are heavy: keep windows short (minutes, not days).

    Args:
        ticker: One ticker with yellow key.
        start_datetime / end_datetime: 'YYYY-MM-DD HH:MM', read in `timezone`.
        event_types: Default ["TRADE"]. Others: BID, ASK, BID_BEST,
            ASK_BEST, MID_PRICE, AT_TRADE, BEST_BID, BEST_ASK.
        timezone: Same options as intraday_bars.
    """
    tk = _as_list(ticker)[0]
    start, end = _parse_dt(start_datetime, "start_datetime"), _parse_dt(end_datetime, "end_datetime")
    if end <= start:
        raise ToolError("end_datetime must be after start_datetime.")
    minutes = math.ceil((end - start) / timedelta(minutes=1))
    _guard(lambda: (check_count("minutes of ticks", minutes, LIMITS.max_tick_minutes,
                                "BLP_MCP_MAX_TICK_MINUTES"),
                    # tick counts are unknowable up front; assume ~10 prints a minute
                    USAGE.check(min(minutes * 10, LIMITS.max_rows))))
    try:
        df = await _blp().abdtick(tk, start.isoformat(sep=" "), end.isoformat(sep=" "),
                                  event_types=event_types or ["TRADE"], backend="pandas",
                                  request_tz=timezone, output_tz=timezone)
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    key = _key_col(df) if len(df.columns) else "security"
    cols = [c for c in df.columns if c != key]
    rows = _records(df[cols]) if cols else []
    out = _table(rows, cols, LIMITS.max_rows)
    out["security"], out["timezone"] = tk, timezone
    out["usage"] = USAGE.record(len(rows), [tk])
    return out


@mcp.tool(annotations=READ_ONLY)
async def field_search(query: str, max_results: int = 25) -> dict:
    """Search Bloomberg's field dictionary (like FLDS <GO>) by keyword.

    Use before bdp / bdh whenever a field mnemonic is uncertain.

    Args:
        query: Words describing the data, e.g. "dividend yield", "free cash flow".
        max_results: Rows to return (1 to 100).
    """
    max_results = max(1, min(int(max_results), 100))
    try:
        df = await _blp().abflds(search_spec=query.strip(), backend="pandas")
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc
    rows = _records(df)
    out = _table(rows, list(df.columns), max_results)
    out["usage"] = USAGE.summary()  # field metadata is not market data; not counted
    return out


@mcp.tool(annotations=READ_ONLY)
async def field_info(fields: str | list[str]) -> dict:
    """Metadata for specific field mnemonics: description, data type,
    and whether the field exists. Use to confirm a field before pulling it.

    Args:
        fields: One mnemonic or a list ("PX_LAST", "BEST_EPS").
    """
    flds = _as_list(fields)
    _guard(lambda: check_count("fields", len(flds), 100, "BLP_MCP_MAX_FIELDS"))
    try:
        df = await _blp().abflds(fields=flds, backend="pandas")
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc
    rows = _records(df)
    out = _table(rows, list(df.columns), 100)
    out["usage"] = USAGE.summary()
    return out


YELLOW_KEYS = {
    "all": "YK_FILTER_NONE", "equity": "YK_FILTER_EQTY", "corp": "YK_FILTER_CORP",
    "govt": "YK_FILTER_GOVT", "index": "YK_FILTER_INDX", "curncy": "YK_FILTER_CURR",
    "comdty": "YK_FILTER_CMDT",
}


@mcp.tool(annotations=READ_ONLY)
async def security_lookup(
    query: str,
    asset_class: Literal["all", "equity", "corp", "govt", "index", "curncy", "comdty"] = "all",
    max_results: int = 10,
) -> dict:
    """Find Bloomberg tickers by company name or partial ticker
    (//blp/instruments). Use when the exact ticker or yellow key is unknown.

    Args:
        query: Company name or partial ticker ("Nvidia", "Brent").
        asset_class: Narrow by yellow key.
        max_results: 1 to 50.
    """
    max_results = max(1, min(int(max_results), 50))
    try:
        df = await _blp().ablkp(query.strip(), yellowkey=YELLOW_KEYS[asset_class],
                                max_results=max_results, backend="pandas")
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc
    if "path" in df.columns:  # xbbg 1.8 returns blkp as a flattened tree
        rows, cols = _pivot_tree(df, r"\[(\d+)\]\.([^\[\]]+)$")
    else:
        rows, cols = _records(df), list(df.columns)
    out = _table(rows, cols, max_results)
    out["usage"] = USAGE.summary()
    return out


# ---------------------------------------------------------------------------
# Screens and portfolios (xbbg returns these as a flattened element tree)
# ---------------------------------------------------------------------------

def _tree_value(rec: dict) -> Any:
    num = _clean(rec.get("value_num"))
    return num if num is not None else _clean(rec.get("value_str"))


def _tree_errors(df) -> list[str]:
    if "path" not in df.columns:
        return []
    mask = df["path"].astype(str).str.contains(r"securityError|fieldExceptions|responseError",
                                               regex=True)
    msgs = [str(v) for v in df.loc[mask, "value_str"].dropna().tolist()] if mask.any() else []
    return sorted(set(msgs))


def _pivot_tree(df, pattern: str) -> tuple[list[dict], list[str]]:
    """Rows of a flattened tree -> one dict per array index, columns in first-seen order."""
    if "path" not in df.columns or df.empty:
        return [], []
    parts = df["path"].astype(str).str.extract(pattern)
    by_idx: dict[int, dict] = {}
    cols: list[str] = []
    for (idx, col), rec in zip(parts.itertuples(index=False, name=None),
                               df.to_dict(orient="records")):
        if not isinstance(idx, str) or not isinstance(col, str):
            continue
        if col not in cols:
            cols.append(col)
        by_idx.setdefault(int(idx), {})[col] = _tree_value(rec)
    return [by_idx[i] for i in sorted(by_idx)], cols


def _beqs_point_in_time(screen: str, screen_type: str, group: str | None, yyyymmdd: str):
    """xbbg 1.8.1 cannot backdate beqs (no asOfDate element); Bloomberg's mechanism
    is a PiTDate field override on a raw BeqsRequest."""
    import blpapi

    opts = blpapi.SessionOptions()
    opts.setServerHost("localhost")
    opts.setServerPort(8194)
    session = blpapi.Session(opts)
    if not session.start():
        raise RuntimeError("Session not started on localhost:8194")
    rows: list[dict] = []
    cols: list[str] = []
    errors: list[str] = []
    try:
        if not session.openService("//blp/refdata"):
            raise RuntimeError("Failed to open //blp/refdata")
        req = session.getService("//blp/refdata").createRequest("BeqsRequest")
        req.set("screenName", screen)
        req.set("screenType", screen_type)
        if group and group != "General":
            req.set("Group", group)
        ovr = req.getElement("overrides").appendElement()
        ovr.setElement("fieldId", "PiTDate")
        ovr.setElement("value", yyyymmdd)
        session.sendRequest(req)
        while True:
            ev = session.nextEvent(10000)
            if ev.eventType() == blpapi.Event.TIMEOUT:
                raise RuntimeError("Timed out waiting for the screen")
            for msg in ev:
                if msg.hasElement("responseError"):
                    errors.append(str(msg.getElement("responseError")))
                if not msg.hasElement("data"):
                    continue
                data = msg.getElement("data")
                if not data.hasElement("securityData"):
                    continue
                for sd in data.getElement("securityData").values():
                    row: dict = {}
                    if sd.hasElement("security"):
                        row["security"] = sd.getElementAsString("security")
                    if sd.hasElement("fieldData"):
                        for el in sd.getElement("fieldData").elements():
                            name = str(el.name())
                            row[name] = None if el.isNull() else _clean(el.getValue())
                    for c in row:
                        if c not in cols:
                            cols.append(c)
                    rows.append(row)
            if ev.eventType() == blpapi.Event.RESPONSE:
                break
    finally:
        session.stop()
    return rows, cols, errors


@mcp.tool(annotations=READ_ONLY)
async def run_screen(
    screen_name: str,
    screen_type: Literal["PRIVATE", "GLOBAL"] = "PRIVATE",
    group: str = "General",
    as_of: str | None = None,
) -> dict:
    """Run a saved Bloomberg equity screen (EQS <GO>, BeqsRequest).

    Returns one row per security. Columns are the screen's own display
    labels ("Ticker", "Market Cap", ...), not field mnemonics, and change
    when the screen is edited in EQS. To pull more fields for the
    results, pass the tickers (add the yellow key) to bdp.

    Args:
        screen_name: Exactly as EQS shows it.
        screen_type: PRIVATE for your own screens, GLOBAL for Bloomberg's.
        group: The EQS folder, if the screen is in one.
        as_of: YYYY-MM-DD to run the screen point-in-time; default today.
    """
    name = screen_name.strip()
    if not name:
        raise ToolError("screen_name is required.")
    _guard(lambda: USAGE.check(1))
    try:
        if as_of:
            d = _parse_date(as_of, "as_of")
            import asyncio
            rows, cols, errors = await asyncio.to_thread(
                _beqs_point_in_time, name, screen_type, group, d.strftime("%Y%m%d"))
        else:
            kwargs = {"screen_type": screen_type}
            if group and group != "General":
                kwargs["group"] = group
            df = await _blp().abeqs(name, backend="pandas", **kwargs)
            errors = _tree_errors(df)
            rows, cols = _pivot_tree(df, r"^data\.securityData\[(\d+)\]\.(?:fieldData\.)?(.+)$")
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    if errors and not rows:
        raise ToolError(f"Screen {name!r} failed: {'; '.join(errors)}. Check the exact name, "
                        f"screen_type and group in EQS.")
    out = _table(rows, cols, LIMITS.max_rows)
    out["screen"], out["as_of"] = name, as_of or date.today().isoformat()
    if errors:
        out["errors"] = errors
    if not rows:
        out["note"] = "The screen returned no securities."
    out["usage"] = USAGE.record(sum(len(r) for r in rows), [])
    return out


PORTFOLIO_FIELDS = Literal["PORTFOLIO_MPOSITION", "PORTFOLIO_MWEIGHT",
                           "PORTFOLIO_DATA", "PORTFOLIO_MEMBERS"]


@mcp.tool(annotations=READ_ONLY)
async def portfolio_holdings(
    portfolio_id: str,
    field: PORTFOLIO_FIELDS = "PORTFOLIO_MPOSITION",
    as_of: str | None = None,
) -> dict:
    """Holdings of a PORT / PRTU portfolio your login can see (PortfolioDataRequest).

    Args:
        portfolio_id: The PRTU ID, e.g. "U12345678-46" (the " Client" yellow
            key is added if missing). Not the PORT display name.
        field: PORTFOLIO_MPOSITION (Security, Position), PORTFOLIO_MWEIGHT
            (Security, Weight), PORTFOLIO_DATA (Security, Position, Market
            Value, Cost, Cost Date, Cost Fx Rate) or PORTFOLIO_MEMBERS.
        as_of: YYYY-MM-DD for holdings on a past date; default today.
    """
    pid = portfolio_id.strip()
    if not pid:
        raise ToolError("portfolio_id is required.")
    if not pid.lower().endswith(" client"):
        pid = f"{pid} Client"
    kwargs = {}
    if as_of:
        kwargs["REFERENCE_DATE"] = _parse_date(as_of, "as_of").strftime("%Y%m%d")
    _guard(lambda: USAGE.check(1))
    try:
        df = await _blp().abport(pid, field, backend="pandas", **kwargs)
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    errors = _tree_errors(df)
    rows, cols = _pivot_tree(df, r"fieldData\.PORTFOLIO_\w+\[(\d+)\]\.(.+)$")
    if errors and not rows:
        raise ToolError(f"Portfolio request failed for {pid!r}: {'; '.join(errors)}. Check the "
                        f"PRTU ID (not the PORT display name) and that your login can see it.")
    out = _table(rows, cols, LIMITS.max_rows)
    out["portfolio"], out["field"] = pid, field
    out["as_of"] = as_of or date.today().isoformat()
    if errors:
        out["errors"] = errors
    out["usage"] = USAGE.record(sum(len(r) for r in rows), [pid])
    return out


# ---------------------------------------------------------------------------
# Composite tools: option surface, curve / govt lookup, comp table
# ---------------------------------------------------------------------------

async def _bdp_wide(tickers: list[str], fields: list[str], overrides: dict | None = None,
                    chunk: int = 50) -> tuple[list[dict], list[dict]]:
    """bdp in chunks -> (one dict per security, security errors). No caps or usage."""
    rows: list[dict] = []
    errors: list[dict] = []
    for i in range(0, len(tickers), chunk):
        part = tickers[i:i + chunk]
        df = await _blp().abdp(part, fields, backend="pandas", format="long_typed",
                               include_security_errors=True, **_overrides(overrides))
        key = _key_col(df)
        wide: dict[str, dict] = {}
        for rec in df.to_dict(orient="records"):
            sec, fld, val = rec[key], rec["field"], _coalesce(rec)
            if fld == ERROR_FIELD:
                errors.append({"security": sec, "message": val})
            else:
                wide.setdefault(sec, {"security": sec})[fld] = val
        rows += [wide[t] for t in part if t in wide]
    return rows, errors


OPTION_TICKER = re.compile(
    r"^(?P<root>.+?)\s+(?P<expiry>\d{1,2}/\d{1,2}/\d{2,4})\s+(?P<cp>[CP])(?P<strike>\d+(?:\.\d+)?)"
    r"(?:\s+(?P<yk>Equity|Index|Comdty|Curncy))?\s*$")


def _parse_option_ticker(ticker: str, default_yk: str) -> dict | None:
    m = OPTION_TICKER.match(ticker.strip())
    if not m:
        return None
    mm, dd, yy = (int(x) for x in m["expiry"].split("/"))
    year = yy + 2000 if yy < 100 else yy
    try:
        expiry = date(year, mm, dd)
    except ValueError:
        return None
    full = ticker.strip() if m["yk"] else f"{ticker.strip()} {default_yk}"
    return {"ticker": full, "expiry": expiry, "put_call": m["cp"], "strike": float(m["strike"])}


@mcp.tool(annotations=READ_ONLY)
async def option_surface(
    underlying: str,
    max_days: int = 90,
    moneyness_band: float = 0.2,
    side: Literal["otm", "calls", "puts", "both"] = "otm",
    max_contracts: int = 300,
) -> dict:
    """Listed-option chain and implied vols for one underlying, in one call.

    Pulls OPT_CHAIN, keeps contracts expiring within max_days and with
    strikes inside spot x (1 +/- moneyness_band), then pulls strike,
    expiry, put/call and IVOL_MID for those. One row per contract.

    Implied vol is returned twice so units cannot be confused:
    ivol_pct is Bloomberg's own number (32.5 means 32.5%) and
    ivol_decimal is the same value / 100 (0.325) for pricing models.
    These are raw listed quotes, not Bloomberg's fitted OVDV surface.

    Args:
        underlying: Ticker with yellow key ("NVDA US Equity", "SPX Index").
        max_days: Furthest expiry, in calendar days from today.
        moneyness_band: 0.2 keeps strikes from 80% to 120% of spot.
        side: "otm" (calls above spot, puts below; the usual surface),
            "calls", "puts" or "both".
        max_contracts: Cap on contracts priced (1 to 1000). If the filter
            leaves more, the contracts nearest the money are kept.
    """
    und = _as_list(underlying)[0]
    if max_days < 1 or not 0 < moneyness_band <= 1:
        raise ToolError("max_days must be at least 1 and moneyness_band between 0 and 1.")
    max_contracts = max(1, min(int(max_contracts), 1000))
    default_yk = "Index" if und.endswith(" Index") else "Equity"
    _guard(lambda: USAGE.check(1))
    try:
        spot_rows, spot_err = await _bdp_wide([und], ["PX_LAST"])
        if spot_err or not spot_rows or spot_rows[0].get("PX_LAST") is None:
            msg = spot_err[0]["message"] if spot_err else "no PX_LAST"
            raise ToolError(f"Could not price {und!r}: {msg}. Check the ticker with security_lookup.")
        spot = float(spot_rows[0]["PX_LAST"])
        chain = await _blp().abds(und, "OPT_CHAIN", backend="pandas")
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    key_cols = {"security", "ticker", "field"}
    data_cols = [c for c in chain.columns if c not in key_cols]
    raw = [str(v) for v in chain[data_cols[0]].dropna().tolist()] if data_cols else []
    if not raw:
        raise ToolError(f"{und} has no listed option chain (OPT_CHAIN returned nothing).")
    parsed = [p for p in (_parse_option_ticker(t, default_yk) for t in raw) if p]
    if not parsed:
        raise ToolError(f"Could not read the option tickers for {und}; sample: {raw[:3]}")

    today = date.today()
    lo, hi = spot * (1 - moneyness_band), spot * (1 + moneyness_band)

    def keep(p: dict) -> bool:
        if not (today <= p["expiry"] <= today + timedelta(days=max_days)):
            return False
        if not (lo <= p["strike"] <= hi):
            return False
        if side == "calls":
            return p["put_call"] == "C"
        if side == "puts":
            return p["put_call"] == "P"
        if side == "otm":
            return p["strike"] >= spot if p["put_call"] == "C" else p["strike"] < spot
        return True

    selected = [p for p in parsed if keep(p)]
    # Indexes list the same expiry/strike under two roots (SPX and SPXW). Keep
    # one per contract, preferring the underlying's own root, so max_contracts
    # buys distinct strikes.
    own_root = und.rsplit(" ", 1)[0]
    unique: dict[tuple, dict] = {}
    for p in selected:
        k = (p["expiry"], p["put_call"], p["strike"])
        if k not in unique or p["ticker"].startswith(own_root + " "):
            unique[k] = p
    duplicates = len(selected) - len(unique)
    selected = list(unique.values())
    dropped = 0
    if len(selected) > max_contracts:
        selected.sort(key=lambda p: (abs(p["strike"] - spot), p["expiry"]))
        dropped = len(selected) - max_contracts
        selected = selected[:max_contracts]
    if not selected:
        raise ToolError(f"No contracts for {und} within {max_days} days and +/-"
                        f"{moneyness_band:.0%} of spot {spot:g}. Widen max_days or moneyness_band.")

    _guard(lambda: USAGE.check(len(selected) * 4))
    try:
        quotes, q_err = await _bdp_wide(
            [p["ticker"] for p in selected],
            ["OPT_STRIKE_PX", "OPT_EXPIRE_DT", "OPT_PUT_CALL", "IVOL_MID"], chunk=100)
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    by_ticker = {q["security"]: q for q in quotes}
    rows = []
    for p in selected:
        q = by_ticker.get(p["ticker"], {})
        strike = q.get("OPT_STRIKE_PX") or p["strike"]
        expiry = str(q.get("OPT_EXPIRE_DT") or p["expiry"].isoformat())[:10]
        cp = str(q.get("OPT_PUT_CALL") or p["put_call"])[:1].upper()
        iv = q.get("IVOL_MID")
        iv = float(iv) if isinstance(iv, (int, float)) else None
        rows.append({
            "ticker": p["ticker"], "expiry": expiry,
            "days": (date.fromisoformat(expiry) - today).days,
            "put_call": cp, "strike": strike,
            "moneyness": round(float(strike) / spot, 4),
            "ivol_pct": iv, "ivol_decimal": None if iv is None else round(iv / 100, 6),
        })
    rows.sort(key=lambda r: (r["expiry"], r["strike"], r["put_call"]))
    cols = ["ticker", "expiry", "days", "put_call", "strike", "moneyness", "ivol_pct", "ivol_decimal"]
    out = _table(rows, cols, LIMITS.max_rows)
    priced = [r["ivol_pct"] for r in rows if r["ivol_pct"] is not None]
    out.update({
        "underlying": und, "spot": spot, "side": side,
        "chain_size": len(raw), "contracts_priced": len(priced),
        "contracts_without_ivol": len(rows) - len(priced),
        "units": "ivol_pct is percent as Bloomberg returns it (32.5 = 32.5%); "
                 "ivol_decimal = ivol_pct / 100.",
    })
    notes = []
    if dropped:
        notes.append(f"{dropped} contracts furthest from the money were left out (max_contracts).")
    if duplicates:
        notes.append(f"{duplicates} contracts listed under a second root (e.g. SPXW alongside SPX) "
                     f"were merged into one row per expiry and strike.")
    if len(raw) != len(parsed):
        notes.append(f"{len(raw) - len(parsed)} chain tickers had an unrecognized format and were skipped.")
    if priced and median(priced) < 3:
        notes.append("Median ivol_pct is under 3, which is implausible for percent units; "
                     "the feed may be returning decimals here. Verify before using ivol_decimal.")
    if q_err:
        out["security_errors"] = q_err[:10]
    if notes:
        out["notes"] = notes
    # The chain is a list of tickers (identifiers, not prices): it counts as one
    # point, like the lookups. Each value pulled for a priced contract counts.
    points = 2 + sum(1 for q in quotes for v in q.values() if v is not None) - len(quotes)
    out["usage"] = USAGE.record(points, [und])
    return out


def _instruments_list(request_name: str, params: dict[str, Any]) -> tuple[list[dict], list[str]]:
    """Raw //blp/instruments list request -> (one dict per result, columns).

    xbbg 1.8.1's bcurves / bgovts return empty frames against a live
    Terminal, so these go straight to blpapi."""
    import blpapi

    opts = blpapi.SessionOptions()
    opts.setServerHost("localhost")
    opts.setServerPort(8194)
    session = blpapi.Session(opts)
    if not session.start():
        raise RuntimeError("Session not started on localhost:8194")
    rows: list[dict] = []
    cols: list[str] = []
    try:
        if not session.openService("//blp/instruments"):
            raise RuntimeError("Failed to open //blp/instruments")
        req = session.getService("//blp/instruments").createRequest(request_name)
        for name, value in params.items():
            req.set(name, value)
        session.sendRequest(req)
        while True:
            ev = session.nextEvent(10000)
            if ev.eventType() == blpapi.Event.TIMEOUT:
                raise RuntimeError("Timed out waiting for the instruments service")
            for msg in ev:
                if str(msg.messageType()) == "ErrorResponse":
                    desc = (msg.getElementAsString("description")
                            if msg.hasElement("description") else str(msg))
                    raise RuntimeError(desc)
                if not msg.hasElement("results"):
                    continue
                for res in msg.getElement("results").values():
                    row: dict = {}
                    for el in res.elements():
                        vals = [el.getValueAsString(i) for i in range(el.numValues())]
                        row[str(el.name())] = ", ".join(vals) if vals else None
                    for c in row:
                        if c not in cols:
                            cols.append(c)
                    rows.append(row)
            if ev.eventType() == blpapi.Event.RESPONSE:
                break
    finally:
        session.stop()
    return rows, cols


async def _lookup(request_name: str, params: dict[str, Any], max_results: int) -> dict:
    import asyncio
    try:
        rows, cols = await asyncio.to_thread(
            _instruments_list, request_name, {**params, "maxResults": max_results})
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc
    out = _table(rows, cols, max_results)
    if not rows:
        out["note"] = "No results. Check the codes or widen the filters."
    out["usage"] = USAGE.summary()  # lookups are metadata; not counted
    return out


@mcp.tool(annotations=READ_ONLY)
async def curve_lookup(
    country: str | None = None,
    currency: str | None = None,
    curve_type: str | None = None,
    curve_id: str | None = None,
    max_results: int = 25,
) -> dict:
    """Find Bloomberg yield curves (//blp/instruments curve list, like CRVF <GO>).

    Returns curve IDs (e.g. "YCGT0025 Index") with description, country,
    currency, type and publisher. To get the points on a curve, pass its
    ID to bds with field CURVE_TENOR_RATES, or price its members with bdp.

    Args:
        country: Two-letter code ("US", "GB", "DE").
        currency: Three-letter code ("USD", "EUR").
        curve_type: Bloomberg's own values, e.g. "GOVT" or "IRS" (swaps).
            Omit it if a value is rejected and filter the results instead.
        curve_id: Bloomberg's short curve id ("I25" for YCGT0025).
        max_results: 1 to 100.
    """
    if not any([country, currency, curve_type, curve_id]):
        raise ToolError("Give at least one of country, currency, curve_type or curve_id.")
    max_results = max(1, min(int(max_results), 100))
    given = {"countryCode": country, "currencyCode": currency, "type": curve_type,
             "curveid": curve_id}
    params = {k: v.strip().upper() for k, v in given.items() if v and v.strip()}
    return await _lookup("curveListRequest", params, max_results)


@mcp.tool(annotations=READ_ONLY)
async def govt_lookup(query: str, partial_match: bool = True, max_results: int = 25) -> dict:
    """Find government bonds by issuer ticker or name (//blp/instruments govt list).

    Returns parseky (the identifier to pass to bdp), name and ticker.
    Some sovereigns come back with a Corp yellow key (Bunds, for
    example); use the parseky as returned.

    Args:
        query: Issuer ticker or partial name ("T" for US Treasuries, "DBR"
            for Bunds, "UKT" for Gilts).
        partial_match: False for exact ticker matches only.
        max_results: 1 to 100.
    """
    q = query.strip()
    if not q:
        raise ToolError("query is required.")
    max_results = max(1, min(int(max_results), 100))
    return await _lookup("govtListRequest", {"query": q, "partialMatch": partial_match},
                         max_results)


COMP_FIELDS = ["NAME", "CRNCY", "PX_LAST", "CUR_MKT_CAP", "CURR_ENTP_VAL", "PE_RATIO",
               "BEST_PE_RATIO", "BEST_EPS", "EV_TO_T12M_EBITDA", "BEST_EV_TO_BEST_EBITDA",
               "PX_TO_SALES_RATIO", "PX_TO_BOOK_RATIO", "EQY_DVD_YLD_IND"]


@mcp.tool(annotations=READ_ONLY)
async def comp_table(
    tickers: list[str] | None = None,
    peers_of: str | None = None,
    max_peers: int = 10,
    extra_fields: list[str] | None = None,
    currency: str | None = None,
    forward_period: str = "1BF",
) -> dict:
    """Valuation comp table for a peer set in one call, with sanity flags.

    Give tickers, or peers_of to use Bloomberg's own peer list
    (BLOOMBERG_PEERS) for one company, or both. Returns one row per
    company with: NAME, CRNCY, PX_LAST, CUR_MKT_CAP and CURR_ENTP_VAL
    (both in millions), PE_RATIO (trailing), BEST_PE_RATIO and BEST_EPS
    (consensus, forward_period), EV_TO_T12M_EBITDA,
    BEST_EV_TO_BEST_EBITDA, PX_TO_SALES_RATIO, PX_TO_BOOK_RATIO,
    EQY_DVD_YLD_IND (percent), plus a median row and sanity_flags.

    Args:
        tickers: Companies with yellow key ("AMD US Equity").
        peers_of: One company; its Bloomberg peers are added (the company
            itself is listed first).
        max_peers: How many Bloomberg peers to take, in Bloomberg's order.
        extra_fields: More bdp fields to append (verify with field_info).
        currency: Three-letter code to convert money fields
            (EQY_FUND_CRNCY override). Default: each company's own currency.
        forward_period: BEST_FPERIOD_OVERRIDE for consensus fields
            ("1BF" blended forward 12 months, "1FY", "2FY").
    """
    names = _as_list(tickers) if tickers else []
    peer_source = None
    try:
        if peers_of:
            base = _as_list(peers_of)[0]
            peers_df = await _blp().abds(base, "BLOOMBERG_PEERS", backend="pandas")
            data_cols = [c for c in peers_df.columns if c not in ("security", "ticker", "field")]
            peers = [str(v).strip() for v in peers_df[data_cols[0]].dropna().tolist()] if data_cols else []
            peers = [p if p.endswith(" Equity") else f"{p} Equity" for p in peers]
            max_peers = max(1, min(int(max_peers), LIMITS.max_tickers - 1))
            peer_source = {"company": base, "bloomberg_peers_total": len(peers),
                           "peers_used": min(len(peers), max_peers)}
            names = [base] + peers[:max_peers] + names
        names = list(dict.fromkeys(names))
        if len(names) < 2:
            raise ToolError("Give at least two tickers, or peers_of.")
        fields = list(dict.fromkeys(COMP_FIELDS + [f.strip().upper() for f in (extra_fields or [])
                                                   if f and f.strip()]))
        _guard(lambda: (check_count("tickers", len(names), LIMITS.max_tickers, "BLP_MCP_MAX_TICKERS"),
                        check_count("fields", len(fields), LIMITS.max_fields + len(COMP_FIELDS),
                                    "BLP_MCP_MAX_FIELDS"),
                        USAGE.check(len(names) * len(fields))))
        ovr: dict[str, Any] = {"BEST_FPERIOD_OVERRIDE": forward_period}
        if currency:
            ovr["EQY_FUND_CRNCY"] = currency.strip().upper()
        rows, errors = await _bdp_wide(names, fields, ovr)
    except ToolError:
        raise
    except Exception as exc:
        raise _bloomberg_error(exc) from exc

    # CUR_MKT_CAP arrives in raw currency units, CURR_ENTP_VAL in millions:
    # put both in millions so the table is internally consistent.
    for r in rows:
        if isinstance(r.get("CUR_MKT_CAP"), (int, float)):
            r["CUR_MKT_CAP"] = round(r["CUR_MKT_CAP"] / 1e6, 2)
    points = sum(1 for r in rows for f in fields if r.get(f) is not None)
    flags = sanity.check(rows, [f for f in fields if f not in ("CUR_MKT_CAP", "CURR_ENTP_VAL")])
    for r in rows:
        cap, ev = r.get("CUR_MKT_CAP"), r.get("CURR_ENTP_VAL")
        if isinstance(cap, (int, float)) and isinstance(ev, (int, float)) and cap > 0 \
                and not 0.2 <= ev / cap <= 5:
            flags.append(f"{r['security']}: enterprise value is {ev / cap:.2f}x market cap; "
                         f"check units and net debt before using EV multiples.")
    currencies = sorted({r["CRNCY"] for r in rows if r.get("CRNCY")})
    if len(currencies) > 1 and not currency:
        flags.append(f"Mixed currencies ({', '.join(currencies)}): market cap, EV and price are "
                     f"not comparable across rows. Pass currency= to convert; ratios are unaffected.")
    numeric = [f for f in fields if any(isinstance(r.get(f), (int, float)) for r in rows)
               and f not in ("PX_LAST", "BEST_EPS")]
    med = {"security": "MEDIAN"}
    mixed = len(currencies) > 1 and not currency
    for f in numeric:
        vals = [r[f] for r in rows if isinstance(r.get(f), (int, float))]
        if mixed and f in ("CUR_MKT_CAP", "CURR_ENTP_VAL"):
            vals = []  # a median across currencies would mean nothing
        med[f] = round(median(vals), 4) if vals else None
    out = _table(rows + [med], ["security", *fields], LIMITS.max_rows)
    out["row_count"] = len(rows)
    out["units"] = ("CUR_MKT_CAP and CURR_ENTP_VAL in millions of "
                    + (currency.strip().upper() if currency else "each company's CRNCY")
                    + "; EQY_DVD_YLD_IND in percent; consensus fields use "
                    + f"BEST_FPERIOD_OVERRIDE={forward_period}.")
    if peer_source:
        out["peer_source"] = peer_source
    if errors:
        out["security_errors"] = errors
    missing = [t for t in names if not any(r["security"] == t for r in rows)
               and not any(e["security"] == t for e in errors)]
    if missing:
        out["no_data"] = missing
    if flags:
        out["sanity_flags"] = flags
    out["usage"] = USAGE.record(points, names)
    return out


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
def usage() -> dict:
    """Today's Bloomberg usage through this server and the active limits."""
    return {**USAGE.summary(), "limits": asdict(LIMITS),
            "usage_file": str(USAGE.path)}


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
