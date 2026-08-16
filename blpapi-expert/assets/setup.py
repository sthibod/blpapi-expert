#!/usr/bin/env python
"""
blpapi-expert one-command setup.

Takes a machine from zero to a validated Bloomberg data environment:
checks Python, installs blpapi (from Bloomberg's private index, NOT PyPI)
and xbbg if they are missing, then runs preflight.py to confirm the whole
path works against your live Terminal.

    python assets/setup.py          # install what's missing, then validate
    python assets/setup.py --check  # validate only, install nothing

Idempotent and safe to re-run: anything already installed is left alone.
The install steps work without a Terminal; the final validation only shows
live data when a Bloomberg Terminal is running and logged in on this machine.
"""
import argparse
import importlib
import os
import subprocess
import sys

BLPAPI_INDEX = "https://blpapi.bloomberg.com/repository/releases/python/simple/"
MIN_PY = (3, 10)


def ok(msg):
    print(f"  [ok]   {msg}")


def info(msg):
    print(f"  [..]   {msg}")


def bad(msg):
    print(f"  [FAIL] {msg}")


def imports(mod):
    try:
        return importlib.import_module(mod)
    except Exception:
        return None


def pip(*args):
    cmd = [sys.executable, "-m", "pip", *args]
    print("         $ " + " ".join(cmd[2:]))
    return subprocess.call(cmd)


def main():
    ap = argparse.ArgumentParser(
        description="Set up and validate the blpapi/xbbg environment.")
    ap.add_argument("--check", action="store_true",
                    help="validate only; do not install anything")
    args = ap.parse_args()

    # Force line buffering so our prints stay ordered relative to the
    # subprocess output (pip, preflight) even when stdout is piped to a log.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    print("=" * 64)
    print("blpapi-expert setup" + ("  (check-only)" if args.check else ""))
    print("=" * 64)

    # 1. Python version.
    if sys.version_info < MIN_PY:
        bad(f"Python {sys.version.split()[0]} is too old; xbbg needs >= "
            f"{MIN_PY[0]}.{MIN_PY[1]}. Install a newer Python and re-run.")
        return 1
    ok(f"Python {sys.version.split()[0]} ({sys.executable})")

    # 2. pip present for THIS interpreter.
    if subprocess.call([sys.executable, "-m", "pip", "--version"],
                       stdout=subprocess.DEVNULL) != 0:
        bad("pip is not available for this interpreter. Run "
            "'python -m ensurepip --upgrade' and re-run.")
        return 1
    ok("pip available")

    # 3. blpapi. NOT on PyPI: it ships from Bloomberg's own index.
    if imports("blpapi"):
        import blpapi
        ok(f"blpapi {getattr(blpapi, '__version__', '?')} already installed")
    elif args.check:
        bad("blpapi not installed (run without --check to install it)")
        return 1
    else:
        info("installing blpapi from Bloomberg's package index ...")
        # --index-url REPLACES PyPI, keeping blpapi isolated from any
        # same-named PyPI package. blpapi currently declares no transitive
        # deps; if a future build needs PyPI packages, add
        # "--extra-index-url=https://pypi.org/simple/" to this call.
        rc = pip("install", "--index-url=" + BLPAPI_INDEX, "blpapi")
        importlib.invalidate_caches()
        if rc != 0 or not imports("blpapi"):
            bad("blpapi install failed. blpapi is NOT on PyPI; it ships from "
                "blpapi.bloomberg.com. Confirm network/proxy access to that "
                "host, then re-run. Corporate proxies commonly block it.")
            return 1
        import blpapi
        ok(f"blpapi {getattr(blpapi, '__version__', '?')} installed")

    # 4. xbbg. On PyPI, but its import loads a compiled extension against the
    #    Bloomberg C++ SDK, so a bad import usually means the SDK is missing.
    xbbg = imports("xbbg")
    if xbbg is None and not args.check:
        info("installing xbbg ...")
        if pip("install", "xbbg") != 0:
            bad("xbbg install failed.")
            return 1
        importlib.invalidate_caches()
        xbbg = imports("xbbg")
    if xbbg is None:
        bad("xbbg is not importable. If the error mentions '_core', a DLL, or "
            "'Library not loaded', xbbg cannot find the Bloomberg C++ SDK that "
            "the blpapi package provides: reinstall blpapi, or set BLPAPI_ROOT "
            "to the SDK location, then re-run.")
        return 1
    ok(f"xbbg {getattr(xbbg, '__version__', '?')} installed")

    # 5. End-to-end validation against the live Terminal.
    here = os.path.dirname(os.path.abspath(__file__))
    preflight = os.path.join(here, "preflight.py")
    print("\n" + "-" * 64)
    print("Validating end-to-end with preflight.py ...")
    print("-" * 64)
    rc = subprocess.call([sys.executable, preflight])

    print("\n" + "=" * 64)
    if rc == 0:
        print("Setup complete: dependencies are installed and the Terminal is")
        print("reachable. You are ready to pull data.")
    else:
        print("Install complete, but the preflight probe could NOT reach a live")
        print("Bloomberg Terminal. Open and log into the Terminal on this")
        print("machine, then re-run the probe to confirm:")
        print(f"        python {os.path.join('assets', 'preflight.py')}")
    print("=" * 64)
    return rc


if __name__ == "__main__":
    sys.exit(main())
