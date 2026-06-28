"""
Bloomberg Service Schema Dumper
================================

Run this on your Bloomberg-Terminal-attached machine. It connects to
the local Bloomberg session, opens the four core services, and writes
each service's schema to a text file.

The output files are authoritative, machine-generated descriptions of
every request type, element, datatype, and enum each service exposes,
plus the real-time mktdata field list. They are the most reliable
reference for request shape. (They do not enumerate the reference-data
field dictionary of BDP/BDH/BDS mnemonics; confirm those at runtime via
//blp/apiflds.)

Output files:
    schema_refdata.txt
    schema_mktdata.txt
    schema_apiflds.txt
    schema_instruments.txt

Upload these to the Cowork session when done. They go in
assets/schemas/ in the skill folder.

Requirements:
    - Bloomberg Terminal running and logged in
    - blpapi installed (`pip install blpapi`)
    - Default localhost:8194 connection (the standard Desktop API setup)
"""

import blpapi
import sys


SERVICES = [
    "//blp/refdata",
    "//blp/mktdata",
    "//blp/apiflds",
    "//blp/instruments",
]


def dump_service(session, service_name):
    """Open a service and write its schema to a text file."""
    short_name = service_name.split("/")[-1]
    output_path = f"schema_{short_name}.txt"

    print(f"Opening {service_name} ...", end=" ", flush=True)
    if not session.openService(service_name):
        print("FAILED to open")
        return False

    service = session.getService(service_name)
    print(f"opened. Writing {output_path} ...", end=" ", flush=True)

    with open(output_path, "w") as f:
        f.write(f"Schema for {service_name}\n")
        f.write("=" * 60 + "\n\n")
        f.write(str(service))
        f.write("\n\n")
        f.write("=" * 60 + "\n")
        f.write("Operations (request types):\n")
        f.write("=" * 60 + "\n\n")
        for i in range(service.numOperations()):
            op = service.getOperation(i)
            f.write(f"Operation: {op.name()}\n")
            f.write("-" * 40 + "\n")
            f.write(str(op.requestDefinition()))
            f.write("\n\n")

    print("done.")
    return True


def main():
    session_options = blpapi.SessionOptions()
    session_options.setServerHost("localhost")
    session_options.setServerPort(8194)

    session = blpapi.Session(session_options)
    print("Starting session ...", end=" ", flush=True)
    if not session.start():
        print("FAILED. Is the Bloomberg Terminal running?")
        sys.exit(1)
    print("started.")

    try:
        all_ok = True
        for svc in SERVICES:
            if not dump_service(session, svc):
                all_ok = False
        print()
        if all_ok:
            print("All four schemas written successfully.")
            print("Upload schema_*.txt files to your Cowork session.")
        else:
            print("Some services failed. Check Bloomberg connection.")
    finally:
        session.stop()


if __name__ == "__main__":
    main()
