# Schema Dumps

This directory holds authoritative schema dumps for the four Bloomberg
services this skill targets. Schemas are machine-generated lists of
every request type, every element, the `overrides` array structure,
and every datatype each service exposes, plus the real-time `mktdata`
field list. They are the ground truth for request-shape and "is this a
valid request element?" questions. They do NOT list the reference-data
field dictionary (BDP/BDH/BDS mnemonics like `PX_LAST`) or valid
override names; confirm those at runtime via `//blp/apiflds`.

## Files (when populated)

- `schema_refdata.txt`: `//blp/refdata` (ReferenceDataRequest, HistoricalDataRequest, IntradayBarRequest, IntradayTickRequest)
- `schema_mktdata.txt`: `//blp/mktdata` (real-time subscriptions)
- `schema_apiflds.txt`: `//blp/apiflds` (field metadata / FLDS-style discovery)
- `schema_instruments.txt`: `//blp/instruments` (security lookup, curve list, govt list)

## Generating the dumps

Schema dumps must be generated on a Bloomberg-Terminal-attached machine
(no Bloomberg connection from elsewhere). Run the included script:

```bash
python dump_schemas.py
```

The script connects to the local Bloomberg session (`localhost:8194`),
opens the four services, and writes each schema to a `.txt` file in
the current directory. Move the resulting files into this directory.

Requirements:
- Bloomberg Terminal running and logged in
- `pip install blpapi` (and the schema dump must run from a Python
  environment where `import blpapi` succeeds)

## Using schemas from inside the skill

When uncertain whether a **request element** exists or is spelled
correctly, **consult the relevant schema file here before guessing**.
For a **data field or override name**, query the runtime
`//blp/apiflds` service instead; these static dumps don't enumerate the
field dictionary (except the real-time `mktdata` fields). Schemas are
authoritative for request shape; the developer guide (in
`../../references/developer_guide.md`) is conceptual.

If schemas are missing (only this README and `dump_schemas.py` are
present), they have not been generated yet. Fall back to:

1. The relevant distilled reference in `../../references/`
2. The Bloomberg Core Developer Guide at `../../references/developer_guide.md`

Be explicit with the user when schemas are missing, say "schemas not
yet generated, my answer is based on the developer guide" rather than
silently guessing field names.
