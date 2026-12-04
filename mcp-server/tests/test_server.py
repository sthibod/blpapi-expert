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
                                  "field_search", "field_info", "security_lookup", "usage",
                                  "run_screen", "portfolio_holdings", "option_surface",
                                  "curve_lookup", "govt_lookup", "comp_table"}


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


# --- screens, portfolios, sanity flags -------------------------------------

def _tree(paths_vals):
    return pd.DataFrame([{"path": p, "type": "x",
                          "value_str": v if isinstance(v, str) else None,
                          "value_num": v if not isinstance(v, str) else float("nan")}
                         for p, v in paths_vals])


def test_run_screen_pivots_tree(srv):
    async def abeqs(screen, **kw):
        srv._BLP.calls.append(("beqs", screen, kw))
        return _tree([
            ("data.fieldDisplayUnits.Market Cap", "Millions"),
            ("data.securityData[0].security", "AAA US"),
            ("data.securityData[0].fieldData.Ticker", "AAA US"),
            ("data.securityData[0].fieldData.Market Cap", 120.5),
            ("data.securityData[1].security", "BBB US"),
            ("data.securityData[1].fieldData.Ticker", "BBB US"),
            ("data.securityData[1].fieldData.Market Cap", 80.0),
        ])
    srv._BLP.abeqs = abeqs
    out = payload(call(srv, "run_screen", {"screen_name": "My Screen"}))
    assert out["columns"] == ["security", "Ticker", "Market Cap"]
    assert out["rows"] == [["AAA US", "AAA US", 120.5], ["BBB US", "BBB US", 80.0]]
    assert srv._BLP.calls[-1][2] == {"screen_type": "PRIVATE", "backend": "pandas"}


def test_run_screen_as_of_uses_raw_pitdate(srv, monkeypatch):
    seen = {}
    def fake(screen, screen_type, group, ymd):
        seen.update(screen=screen, ymd=ymd)
        return [{"security": "AAA US", "Ticker": "AAA US"}], ["security", "Ticker"], []
    monkeypatch.setattr(srv, "_beqs_point_in_time", fake)
    out = payload(call(srv, "run_screen", {"screen_name": "My Screen", "as_of": "2026-11-04"}))
    assert seen == {"screen": "My Screen", "ymd": "20261104"}
    assert out["as_of"] == "2026-11-04" and out["row_count"] == 1


def test_portfolio_adds_client_suffix_and_backdates(srv):
    async def abport(pid, field, **kw):
        srv._BLP.calls.append(("bport", pid, field, kw))
        return _tree([
            ("securityData[0].security", pid),
            ("securityData[0].fieldData.PORTFOLIO_MPOSITION[0].Security", "AAPL US Equity"),
            ("securityData[0].fieldData.PORTFOLIO_MPOSITION[0].Position", 100.0),
            ("securityData[0].fieldData.PORTFOLIO_MPOSITION[1].Security", "MSFT US Equity"),
            ("securityData[0].fieldData.PORTFOLIO_MPOSITION[1].Position", 50.0),
        ])
    srv._BLP.abport = abport
    out = payload(call(srv, "portfolio_holdings", {"portfolio_id": "U1-2", "as_of": "2026-11-04"}))
    assert out["columns"] == ["Security", "Position"]
    assert out["rows"] == [["AAPL US Equity", 100.0], ["MSFT US Equity", 50.0]]
    _, pid, field, kw = srv._BLP.calls[-1]
    assert pid == "U1-2 Client" and field == "PORTFOLIO_MPOSITION"
    assert kw["REFERENCE_DATE"] == "20261104"


def test_portfolio_error_rows_become_tool_error(srv):
    async def abport(pid, field, **kw):
        return _tree([("securityData[0].securityError.category", "BAD_SEC"),
                      ("securityData[0].securityError.message", "Unknown/Invalid Security")])
    srv._BLP.abport = abport
    res = call(srv, "portfolio_holdings", {"portfolio_id": "nope"})
    assert res.is_error and "Unknown/Invalid Security" in res.content[0].text


def test_sanity_flags():
    from blpapi_mcp import sanity
    rows = [{"security": "AAPL", "BEST_PE_RATIO": 36.1, "CUR_MKT_CAP": 5.0e12, "CRNCY_ADJ_MKT_CAP": 4.6e6},
            {"security": "MSFT", "BEST_PE_RATIO": 20.7, "CUR_MKT_CAP": 3.3e12, "CRNCY_ADJ_MKT_CAP": 3.1e6},
            {"security": "NVDA", "BEST_PE_RATIO": 8.86, "CUR_MKT_CAP": 3.3e12, "CRNCY_ADJ_MKT_CAP": 3.0e6},
            {"security": "LOSS", "BEST_PE_RATIO": -4.0, "CUR_MKT_CAP": 1e9, "CRNCY_ADJ_MKT_CAP": 1e3}]
    flags = sanity.check(rows, ["BEST_PE_RATIO", "CUR_MKT_CAP", "CRNCY_ADJ_MKT_CAP"])
    text = "\n".join(flags)
    assert "NVDA BEST_PE_RATIO" in text and "outlier" in text
    assert "MSFT BEST_PE_RATIO" not in text
    assert "LOSS BEST_PE_RATIO" in text and "negative" in text
    assert "raw units and others in millions" in text
    assert sanity.check(rows[:2], ["PX_LAST"]) == []


def test_security_lookup_pivots_tree(srv):
    async def ablkp(query, **kw):
        return _tree([("results[0].security", "AAPL US<equity>"),
                      ("results[0].description", "Apple Inc (U.S.)"),
                      ("results[1].security", "AAPL LN<equity>"),
                      ("results[1].description", "Apple Inc (London)")])
    srv._BLP.ablkp = ablkp
    out = payload(call(srv, "security_lookup", {"query": "Apple"}))
    assert out["columns"] == ["security", "description"]
    assert out["rows"][0] == ["AAPL US<equity>", "Apple Inc (U.S.)"]


# --- option surface, curve / govt lookup, comp table ------------------------

def _install_options(srv, spot=100.0, iv=32.5):
    from datetime import timedelta
    near = (date.today() + timedelta(days=30)).strftime("%m/%d/%y")
    far = (date.today() + timedelta(days=400)).strftime("%m/%d/%y")
    chain = [f"XYZ US {near} C{k} Equity" for k in (90, 100, 110, 150)]
    chain += [f"XYZ US {near} P{k} Equity" for k in (90, 100, 110)]
    chain += [f"XYZ US {far} C100 Equity", "garbage"]

    async def abds(ticker, fld, **kw):
        srv._BLP.calls.append(("bds", ticker, fld, kw))
        return pd.DataFrame({"security": [ticker] * len(chain), "field": [fld] * len(chain),
                             "Security Description": chain})

    async def abdp(tickers, flds, **kw):
        srv._BLP.calls.append(("bdp", tickers, flds, kw))
        rows = []
        for t in tickers:
            for f in flds:
                if f == "PX_LAST":
                    rows.append({"security": t, "field": f, "value_f64": spot, "value_str": None})
                elif f == "IVOL_MID" and "P90" not in t:
                    rows.append({"security": t, "field": f, "value_f64": iv, "value_str": None})
        return pd.DataFrame(rows, columns=["security", "field", "value_f64", "value_str"])
    srv._BLP.abds, srv._BLP.abdp = abds, abdp


def test_option_surface_filters_and_units(srv):
    _install_options(srv)
    out = payload(call(srv, "option_surface", {"underlying": "XYZ US Equity"}))
    got = {(r[3], r[4]) for r in out["rows"]}
    # otm: calls at/above spot, puts below; C150 is outside the 20% band; far expiry dropped
    assert got == {("C", 100.0), ("C", 110.0), ("P", 90.0)}
    cols = out["columns"]
    c110 = dict(zip(cols, next(r for r in out["rows"] if r[4] == 110.0)))
    assert c110["ivol_pct"] == 32.5 and c110["ivol_decimal"] == 0.325 and c110["moneyness"] == 1.1
    assert out["contracts_without_ivol"] == 1 and out["chain_size"] == 9
    assert any("unrecognized format" in n for n in out["notes"])
    assert "percent" in out["units"]


def test_option_surface_flags_decimal_feed(srv):
    _install_options(srv, iv=0.31)
    out = payload(call(srv, "option_surface", {"underlying": "XYZ US Equity", "side": "both"}))
    assert any("decimals" in n for n in out["notes"])


def test_option_surface_merges_second_root_and_chain_is_one_point(srv):
    from datetime import timedelta
    near = (date.today() + timedelta(days=10)).strftime("%m/%d/%y")
    chain = [f"{root} {near} C{k} Index" for k in (100, 105) for root in ("SPXW", "SPX")]
    _install_options(srv)

    async def abds(ticker, fld, **kw):
        return pd.DataFrame({"security": [ticker] * len(chain), "field": [fld] * len(chain),
                             "Security Description": chain})
    srv._BLP.abds = abds
    before = srv.USAGE.summary()["data_points_today"]
    out = payload(call(srv, "option_surface", {"underlying": "SPX Index"}))
    assert [r[0] for r in out["rows"]] == [f"SPX {near} C100 Index", f"SPX {near} C105 Index"]
    assert any("second root" in n for n in out["notes"])
    # spot + chain + one IVOL_MID per priced contract; not one point per chain ticker
    assert out["usage"]["data_points_today"] - before == 4


def test_curve_and_govt_lookup(srv, monkeypatch):
    seen = []

    def fake(request_name, params):
        seen.append((request_name, params))
        if request_name == "curveListRequest":
            return ([{"curve": "YCGT0025 Index", "description": "US Treasury Actives Curve",
                      "type": "GOVT"}], ["curve", "description", "type"])
        return [{"parseky": "91282CRX Govt", "name": "United States Treasury Note/Bond",
                 "ticker": "T"}], ["parseky", "name", "ticker"]
    monkeypatch.setattr(srv, "_instruments_list", fake)
    out = payload(call(srv, "curve_lookup", {"country": "us", "curve_type": "govt"}))
    assert out["rows"] == [["YCGT0025 Index", "US Treasury Actives Curve", "GOVT"]]
    assert seen[-1] == ("curveListRequest", {"countryCode": "US", "type": "GOVT", "maxResults": 25})
    out = payload(call(srv, "govt_lookup", {"query": "T", "max_results": 5}))
    assert out["columns"] == ["parseky", "name", "ticker"]
    assert seen[-1] == ("govtListRequest", {"query": "T", "partialMatch": True, "maxResults": 5})
    assert call(srv, "curve_lookup", {}).is_error


def test_comp_table_peers_units_and_flags(srv):
    data = {"AAA US Equity": {"NAME": "AAA", "CRNCY": "USD", "PX_LAST": 10.0, "CUR_MKT_CAP": 5e9,
                              "CURR_ENTP_VAL": 6000.0, "BEST_PE_RATIO": 30.0},
            "BBB US Equity": {"NAME": "BBB", "CRNCY": "USD", "PX_LAST": 20.0, "CUR_MKT_CAP": 2e9,
                              "CURR_ENTP_VAL": 2500.0, "BEST_PE_RATIO": 20.0},
            "CCC LN Equity": {"NAME": "CCC", "CRNCY": "GBp", "PX_LAST": 300.0, "CUR_MKT_CAP": 1e9,
                              "CURR_ENTP_VAL": 1100.0, "BEST_PE_RATIO": 8.0}}

    async def abds(ticker, fld, **kw):
        assert fld == "BLOOMBERG_PEERS"
        return pd.DataFrame({"security": [ticker] * 3, "field": [fld] * 3,
                             "Peer Ticker": ["BBB US", "CCC LN", "DDD US"]})

    async def abdp(tickers, flds, **kw):
        srv._BLP.calls.append(("bdp", tickers, flds, kw))
        rows = []
        for t in tickers:
            for f, v in data.get(t, {}).items():
                num = isinstance(v, float)
                rows.append({"security": t, "field": f, "value_f64": v if num else None,
                             "value_str": None if num else v})
        return pd.DataFrame(rows, columns=["security", "field", "value_f64", "value_str"])
    srv._BLP.abds, srv._BLP.abdp = abds, abdp

    out = payload(call(srv, "comp_table", {"peers_of": "AAA US Equity", "max_peers": 2}))
    cols = out["columns"]
    first = dict(zip(cols, out["rows"][0]))
    assert first["security"] == "AAA US Equity" and first["CUR_MKT_CAP"] == 5000.0
    assert out["rows"][-1][0] == "MEDIAN"
    assert dict(zip(cols, out["rows"][-1]))["BEST_PE_RATIO"] == 20.0
    assert out["row_count"] == 3 and out["peer_source"]["peers_used"] == 2
    flags = "\n".join(out["sanity_flags"])
    assert "CCC LN Equity BEST_PE_RATIO" in flags and "Mixed currencies" in flags
    assert "raw units and others in millions" not in flags
    assert "pull BEST_EPS" in flags
    assert dict(zip(cols, out["rows"][-1]))["CUR_MKT_CAP"] is None  # mixed currencies
    assert srv._BLP.calls[-1][3]["BEST_FPERIOD_OVERRIDE"] == "1BF"
