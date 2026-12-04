"""Offline tests: a fake xbbg stands in for the Terminal.

The fake returns frames shaped like xbbg 1.8.1 pandas output (long
format, `security` key column). Live shapes are checked separately with
`python -m blpapi_mcp.smoke` on a Bloomberg-connected PC.
"""

import asyncio
import importlib
import json
from datetime import date

import pandas as pd
import pytest
from mcp import Client


class FakeBlp:
    def __init__(self):
        self.calls = []

    async def abdp(self, tickers, flds, **kw):
        self.calls.append(("bdp", tickers, flds, kw))
        rows = []
        for t in tickers:
            if t == "BAD US Equity":
                rows.append({"security": t, "field": "__SECURITY_ERROR__", "value_f64": None,
                             "value_str": "Unknown/Invalid security"})
                continue
            for f in flds:
                if f == "NAME":
                    rows.append({"security": t, "field": f, "value_f64": None, "value_str": "APPLE INC"})
                else:
                    rows.append({"security": t, "field": f, "value_f64": 101.5, "value_str": None})
        return pd.DataFrame(rows)

    async def abdh(self, tickers, flds, start_date=None, end_date=None, **kw):
        self.calls.append(("bdh", tickers, flds, start_date, end_date, kw))
        rows = [{"security": t, "date": date(2024, 1, d), "field": f, "value": 100.0 + d}
                for t in tickers for d in (2, 3) for f in flds]
        return pd.DataFrame(rows)

    async def abds(self, ticker, fld, **kw):
        self.calls.append(("bds", ticker, fld, kw))
        return pd.DataFrame({"security": [ticker] * 3, "field": [fld] * 3,
                             "Member Ticker and Exchange Code": ["AAPL UW", "MSFT UW", "NVDA UW"]})

    async def abdib(self, ticker, **kw):
        self.calls.append(("bdib", ticker, kw))
        t = pd.Timestamp("2024-12-02 09:30", tz="America/New_York")
        return pd.DataFrame({"security": [ticker] * 2, "time": [t, t + pd.Timedelta(minutes=5)],
                             "open": [1.0, 2.0], "high": [1, 2], "low": [1, 2], "close": [1, 2],
                             "volume": [10, 20], "numEvents": [3, 4]})

    async def abdtick(self, ticker, start, end, **kw):
        self.calls.append(("bdtick", ticker, start, end, kw))
        t = pd.Timestamp("2024-12-02 09:30", tz="UTC")
        return pd.DataFrame({"security": [ticker], "time": [t], "type": ["TRADE"],
                             "value": [1.0], "size": [100]})

    async def abflds(self, fields=None, search_spec=None, **kw):
        self.calls.append(("bflds", fields, search_spec, kw))
        return pd.DataFrame({"id": ["PX_LAST", "PX_OPEN"], "mnemonic": ["PX_LAST", "PX_OPEN"],
                             "description": ["Last Price", "Open Price"]})

    async def ablkp(self, query, **kw):
        self.calls.append(("blkp", query, kw))
        return pd.DataFrame({"security": ["NVDA US<equity>"], "description": ["NVIDIA Corp"]})


@pytest.fixture
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("BLP_MCP_USAGE_FILE", str(tmp_path / "usage.json"))
    monkeypatch.setenv("BLP_MCP_DAILY_POINTS", "1000")
    monkeypatch.setenv("BLP_MCP_MAX_TICKERS", "5")
    import blpapi_mcp.server as server
    server = importlib.reload(server)
    server._BLP = FakeBlp()
    return server


def call(server, name, args):
    async def run():
        async with Client(server.mcp) as c:
            return await c.call_tool(name, args)
    return asyncio.run(run())


def payload(result):
    assert not result.is_error, result.content
    return result.structured_content or json.loads(result.content[0].text)


def test_lists_all_tools(srv):
    async def run():
        async with Client(srv.mcp) as c:
            return {t.name for t in (await c.list_tools()).tools}
    assert asyncio.run(run()) == {"bdp", "bdh", "bds", "intraday_bars", "intraday_ticks",
                                  "field_search", "field_info", "security_lookup", "usage"}


def test_bdp_wide_and_errors(srv):
    out = payload(call(srv, "bdp", {"tickers": ["AAPL US Equity", "BAD US Equity"],
                                    "fields": ["PX_LAST", "NAME"],
                                    "overrides": {"EQY_FUND_CRNCY": "USD"}}))
    assert out["columns"] == ["security", "PX_LAST", "NAME"]
    assert out["rows"] == [["AAPL US Equity", 101.5, "APPLE INC"]]
    assert out["security_errors"][0]["security"] == "BAD US Equity"
    assert out["usage"]["data_points_today"] == 2
    kw = srv._BLP.calls[0][3]
    assert kw["EQY_FUND_CRNCY"] == "USD" and kw["format"] == "long_typed"


def test_bdh_pivots_by_date(srv):
    out = payload(call(srv, "bdh", {"tickers": "SPX Index", "fields": ["PX_LAST"],
                                    "start_date": "2024-01-01", "end_date": "2024-01-05",
                                    "periodicity": "WEEKLY"}))
    assert out["columns"] == ["security", "date", "PX_LAST"]
    assert out["rows"] == [["SPX Index", "2024-01-02", 102.0], ["SPX Index", "2024-01-03", 103.0]]
    assert srv._BLP.calls[0][5]["periodicitySelection"] == "WEEKLY"


def test_bds_keeps_bloomberg_columns(srv):
    out = payload(call(srv, "bds", {"ticker": "SPX Index", "field": "INDX_MEMBERS"}))
    assert out["columns"] == ["Member Ticker and Exchange Code"]
    assert out["row_count"] == 3


def test_intraday_bars_and_ticks(srv):
    bars = payload(call(srv, "intraday_bars", {"ticker": "AAPL US Equity",
                                               "start_datetime": "2024-12-02 09:30",
                                               "end_datetime": "2024-12-02 16:00"}))
    assert bars["columns"][0] == "time" and bars["rows"][0][0].startswith("2024-12-02T09:30")
    kw = srv._BLP.calls[0][2]
    assert kw["interval"] == 5 and kw["request_tz"] == "exchange"
    ticks = payload(call(srv, "intraday_ticks", {"ticker": "AAPL US Equity",
                                                 "start_datetime": "2024-12-02 09:30",
                                                 "end_datetime": "2024-12-02 09:40"}))
    assert ticks["row_count"] == 1


def test_field_and_security_lookup(srv):
    assert payload(call(srv, "field_search", {"query": "last price"}))["row_count"] == 2
    assert payload(call(srv, "field_info", {"fields": "PX_LAST"}))["row_count"] == 2
    out = payload(call(srv, "security_lookup", {"query": "nvidia", "asset_class": "equity"}))
    assert srv._BLP.calls[-1][2]["yellowkey"] == "YK_FILTER_EQTY"
    assert out["rows"][0][1] == "NVIDIA Corp"


def test_ticker_cap_blocks_before_bloomberg(srv):
    res = call(srv, "bdp", {"tickers": [f"T{i} US Equity" for i in range(6)], "fields": "PX_LAST"})
    assert res.is_error and "per-call cap is 5" in res.content[0].text
    assert srv._BLP.calls == []


def test_daily_budget_blocks(srv):
    # 5 tickers x 1 field x ~2,600 trading days is far over a 1,000-point budget
    res = call(srv, "bdh", {"tickers": "SPX Index", "fields": "PX_LAST", "start_date": "2015-01-01",
                            "end_date": "2024-12-31"})
    assert res.is_error and "Daily budget" in res.content[0].text
    assert srv._BLP.calls == []


def test_tick_window_cap(srv):
    res = call(srv, "intraday_ticks", {"ticker": "AAPL US Equity",
                                       "start_datetime": "2024-12-02 09:30",
                                       "end_datetime": "2024-12-02 16:00"})
    assert res.is_error and "minutes of ticks" in res.content[0].text


def test_usage_persists_and_rolls_over(srv, tmp_path):
    payload(call(srv, "bdp", {"tickers": "AAPL US Equity", "fields": ["PX_LAST", "NAME"]}))
    data = json.loads((tmp_path / "usage.json").read_text())
    assert data["data_points"] == 2 and data["securities"] == ["AAPL US Equity"]
    data["date"] = "2000-01-01"
    (tmp_path / "usage.json").write_text(json.dumps(data))
    assert payload(call(srv, "usage", {}))["data_points_today"] == 0


def test_bloomberg_exception_becomes_readable_error(srv):
    async def boom(*a, **k):
        raise RuntimeError("Session not started on localhost:8194")
    srv._BLP.abdp = boom
    res = call(srv, "bdp", {"tickers": "AAPL US Equity", "fields": "PX_LAST"})
    assert res.is_error and "Terminal running" in res.content[0].text
