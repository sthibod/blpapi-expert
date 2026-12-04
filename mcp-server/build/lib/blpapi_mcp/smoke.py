"""Live smoke test against the logged-in Terminal.

    python -m blpapi_mcp.smoke

Calls every tool once through a real MCP client with tiny requests
(about 30 data points in total) and prints what comes back, so the
output shapes can be checked on the installed xbbg version.
"""

import asyncio
import json
import os
from datetime import date, timedelta

from mcp import Client

from .server import mcp


def _last_weekday(days_back: int = 1) -> date:
    d = date.today() - timedelta(days=days_back)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


async def main() -> int:
    day = _last_weekday().isoformat()
    calls = [
        ("usage", {}),
        ("security_lookup", {"query": "Apple", "asset_class": "equity", "max_results": 3}),
        ("field_info", {"fields": ["PX_LAST", "CUR_MKT_CAP"]}),
        ("field_search", {"query": "dividend yield", "max_results": 5}),
        ("bdp", {"tickers": ["AAPL US Equity", "MSFT US Equity", "BADTICKER US Equity"],
                 "fields": ["PX_LAST", "NAME", "CUR_MKT_CAP"]}),
        ("bdp", {"tickers": "AAPL US Equity", "fields": "CRNCY_ADJ_MKT_CAP",
                 "overrides": {"EQY_FUND_CRNCY": "EUR"}}),
        ("bdh", {"tickers": "SPX Index", "fields": ["PX_LAST"], "start_date":
                 (date.today() - timedelta(days=21)).isoformat(), "periodicity": "WEEKLY"}),
        ("bds", {"ticker": "AAPL US Equity", "field": "DVD_HIST_ALL"}),
        ("intraday_bars", {"ticker": "AAPL US Equity", "start_datetime": f"{day} 10:00",
                           "end_datetime": f"{day} 10:30", "interval_minutes": 10}),
        ("intraday_ticks", {"ticker": "AAPL US Equity", "start_datetime": f"{day} 10:00",
                            "end_datetime": f"{day} 10:01"}),
    ]
    if os.environ.get("BLP_SMOKE_SCREEN"):
        calls.append(("run_screen", {"screen_name": os.environ["BLP_SMOKE_SCREEN"]}))
    if os.environ.get("BLP_SMOKE_PORTFOLIO"):
        calls.append(("portfolio_holdings", {"portfolio_id": os.environ["BLP_SMOKE_PORTFOLIO"]}))
        calls.append(("portfolio_holdings", {"portfolio_id": os.environ["BLP_SMOKE_PORTFOLIO"],
                                             "field": "PORTFOLIO_MWEIGHT"}))
    calls.append(("bdp", {"tickers": ["AAPL US Equity", "MSFT US Equity", "NVDA US Equity"],
                          "fields": ["BEST_PE_RATIO", "BEST_EPS", "PX_LAST"],
                          "overrides": {"BEST_FPERIOD_OVERRIDE": "1BF"}}))
    calls.append(("comp_table", {"peers_of": "NVDA US Equity", "max_peers": 5, "currency": "USD"}))
    calls.append(("option_surface", {"underlying": "NVDA US Equity", "max_days": 45,
                                     "moneyness_band": 0.1, "max_contracts": 40}))
    calls.append(("curve_lookup", {"country": "US", "currency": "USD", "max_results": 5}))
    calls.append(("govt_lookup", {"query": "T", "max_results": 5}))
    calls.append(("usage", {}))
    failures = 0
    async with Client(mcp) as client:
        for name, args in calls:
            res = await client.call_tool(name, args)
            text = res.content[0].text if res.content else ""
            status = "ERROR" if res.is_error else "ok"
            failures += res.is_error
            print(f"\n=== {name} {json.dumps(args)} -> {status}")
            body = res.structured_content or text
            if isinstance(body, dict) and "rows" in body:
                body = {**body, "rows": body["rows"][:3]}
            print(json.dumps(body, indent=1, default=str)[:1500] if isinstance(body, dict) else body[:1500])
    print(f"\n{len(calls) - failures}/{len(calls)} tool calls succeeded")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
