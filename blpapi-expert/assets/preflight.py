"""
blpapi-expert preflight probe.

Run this FIRST, before writing any blpapi/xbbg code, on the machine that
will run the code. It grounds the skill's claims in the *installed*
environment instead of trusting prose that drifts across xbbg releases
(return shapes, default backend, the Excel-alias table, and the
bdp value dtype have all changed within the 1.x line).

    python assets/preflight.py

What it reports:
  - Python / blpapi / xbbg versions
  - Whether the xbbg method surface the SKILL claims actually exists
  - The xbbg.services.Format members available on this version
  - Whether Excel-shorthand kwargs (Per=, Currency=, ...) work or raise
    (the 1.1.x-vs-1.2.x fault line)
  - Live response SHAPES + dtypes for bdp / bdh / bds, re-derived against
    your Terminal, so you can trust the "Default response shape" table

It never hangs: the live section runs in a daemon thread with a wall
clock, and degrades gracefully (versions + surface + Format still print)
when no Terminal is reachable.
"""

import sys
import threading

PASS, FAIL, WARN, SKIP = "PASS", "FAIL", "WARN", "SKIP"


def line(tag, msg):
    print(f"  [{tag}] {msg}")


def versions():
    print("=" * 64)
    print("ENVIRONMENT")
    print("=" * 64)
    line("info", f"python  {sys.version.split()[0]}")
    for mod in ("blpapi", "xbbg"):
        try:
            m = __import__(mod)
            line(PASS, f"{mod:6} {getattr(m, '__version__', '?')} imports")
        except Exception as e:  # noqa: BLE001
            line(FAIL, f"{mod:6} import failed -> {type(e).__name__}: {e}")
            if mod == "blpapi":
                line("hint", "pip install --index-url="
                             "https://blpapi.bloomberg.com/repository/releases/python/simple/ blpapi")


def surface_and_format():
    """No Terminal needed: introspect the installed xbbg surface."""
    print("=" * 64)
    print("XBBG SURFACE + FORMAT (no Terminal needed)")
    print("=" * 64)
    try:
        from xbbg import blp
    except Exception as e:  # noqa: BLE001
        line(FAIL, f"from xbbg import blp -> {type(e).__name__}: {e}")
        return
    claimed = ["bdp", "bdh", "bds", "bdib", "bdtick", "subscribe",
               "asubscribe", "abdp", "abdh", "blkp", "bschema", "bops",
               "beqs", "bport", "bsrch", "bflds", "fieldInfo", "fieldSearch"]
    missing = [n for n in claimed if not hasattr(blp, n)]
    if missing:
        line(WARN, f"blp is MISSING: {missing} (SKILL claims these on 1.x)")
    else:
        line(PASS, f"all {len(claimed)} claimed blp.* methods present")
    try:
        from xbbg.services import Format
        members = [m for m in vars(Format).get("_member_names_", [])] or \
                  [m for m in dir(Format) if m.isupper()]
        line(PASS, f"xbbg.services.Format members: {members}")
    except Exception as e:  # noqa: BLE001
        line(WARN, f"xbbg.services.Format import -> {type(e).__name__}: {e}")


def _live(out):
    """Runs in a guarded thread. Touches the Terminal."""
    try:
        from xbbg import blp
        from xbbg.services import Format
    except Exception as e:  # noqa: BLE001
        out.append((FAIL, f"xbbg import in live section: {e}"))
        return

    # Reachability + a trivial pull.
    try:
        df = blp.bdp("AAPL US Equity", "PX_LAST", backend="pandas")
        px = df["value"].iloc[0]
        out.append((PASS, f"Terminal reachable: AAPL PX_LAST = {px}"))
    except Exception as e:  # noqa: BLE001
        out.append((FAIL, f"bdp pull failed ({type(e).__name__}: {e}). "
                          "Terminal not running/logged in, or port 8194 blocked."))
        return

    # bdp dtype is MIX-DEPENDENT, not always string (the SKILL fix).
    num = blp.bdp("AAPL US Equity", ["PX_LAST", "VOLUME"], backend="pandas")
    mix = blp.bdp("AAPL US Equity", ["PX_LAST", "NAME"], backend="pandas")
    out.append((PASS, f"bdp value dtype  homogeneous-numeric={num['value'].dtype}  "
                      f"mixed-with-string={mix['value'].dtype}"))
    out.append(("note", "  -> all-numeric request = typed; add any string field "
                        "= whole 'value' column becomes object (numbers become strings)."))

    # bdh value is already typed double.
    h = blp.bdh("AAPL US Equity", "PX_LAST", start_date="2025-01-02",
                end_date="2025-01-08", backend="pandas")
    out.append((PASS, f"bdh cols={list(h.columns)}  value dtype={h['value'].dtype}"))

    # LONG_TYPED splits value into typed columns.
    t = blp.bdp("AAPL US Equity", ["PX_LAST", "NAME"],
                format=Format.LONG_TYPED, backend="pandas")
    out.append((PASS, f"bdp LONG_TYPED cols={list(t.columns)}"))

    # SEMI_LONG: verify whether it pivots wide on THIS version (no-op on 1.1.x).
    lo = blp.bdh("SPX Index", ["PX_LAST", "PX_VOLUME"], start_date="2025-01-02",
                 end_date="2025-01-06", backend="pandas")
    sl = blp.bdh("SPX Index", ["PX_LAST", "PX_VOLUME"], start_date="2025-01-02",
                 end_date="2025-01-06", format=Format.SEMI_LONG, backend="pandas")
    if list(sl.columns) == list(lo.columns):
        out.append((WARN, f"SEMI_LONG == LONG on this version (cols={list(sl.columns)}); "
                          "it does NOT pivot wide -> use df.pivot() for wide layout."))
    else:
        out.append((PASS, f"SEMI_LONG pivots: cols={list(sl.columns)}"))

    # bds bulk: verbatim subfield column names.
    b = blp.bds("SPX Index", "INDX_MEMBERS", backend="pandas")
    out.append((PASS, f"bds INDX_MEMBERS cols={list(b.columns)} rows={len(b)}"))

    # Excel-alias fault line: works on 1.2+, raises on 1.1.x.
    try:
        blp.bdh("SPX Index", "PX_LAST", start_date="2025-01-02",
                end_date="2025-01-08", Per="W")
        out.append((PASS, "Excel-alias Per='W' accepted -> xbbg >= 1.2 alias table present"))
    except Exception as e:  # noqa: BLE001
        out.append((WARN, f"Excel-alias Per='W' rejected ({type(e).__name__}) "
                          "-> xbbg 1.1.x; use canonical names e.g. periodicitySelection='WEEKLY'"))


def live(timeout=30):
    print("=" * 64)
    print("LIVE RESPONSE SHAPES (needs a logged-in Terminal)")
    print("=" * 64)
    out = []
    th = threading.Thread(target=_live, args=(out,), daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        line(FAIL, f"HUNG > {timeout}s. If raw blpapi: drain events to "
                   "Event.RESPONSE, not PARTIAL_RESPONSE.")
        return False
    if not out:
        line(SKIP, "no live results (see import errors above)")
        return False
    for tag, msg in out:
        line(tag, msg) if tag != "note" else print(msg)
    return any(tag == PASS and "Terminal reachable" in msg for tag, msg in out)


if __name__ == "__main__":
    versions()
    surface_and_format()
    reachable = live()
    print("=" * 64)
    print("Done. Trust THIS output over any hardcoded shape in the references.")
    print("=" * 64)
    # Exit 0 only if a live Terminal was reachable, so setup.py / CI can tell
    # a working environment from an installed-but-disconnected one.
    sys.exit(0 if reachable else 2)
