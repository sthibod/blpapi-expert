# Real-Time Subscriptions

For streaming market data on `//blp/mktdata`. xbbg 1.x has first-class
subscription support (`blp.subscribe` / `blp.asubscribe`); the older
"must use raw blpapi" advice no longer applies.

If your task is "snapshot of current values" that doesn't actually need streaming, prefer `bdp` on `//blp/refdata` (see `references/reference_data.md`) or `SnapshotRequestTemplate` (see `assets/examples/SnapshotRequestTemplateExample.py`). Subscriptions are for genuinely streaming workflows where you need updates as they arrive.

Sources: `schema_mktdata.txt` (authoritative subscription field catalog); `assets/examples/SubscriptionExample.py` (raw async event-handler pattern); `assets/examples/SubscriptionWithEventPollingExample.py` (raw sync `nextEvent` pattern).

## When to use xbbg vs raw blpapi for subscriptions

- **xbbg `subscribe` / `asubscribe`**: preferred for almost every
  analytical use case. Async-iterator interface, automatic Arrow
  batching, dynamic add/remove, recovery handled by the SDK. Returns
  an iterable `Subscription` object with `topic_states`,
  `unsubscribe()`, and `__aiter__`.
- **Raw blpapi**: when you need a specific `EventHandler` shape
  (legacy code parity), custom session options, or precise control
  over event-loop semantics (e.g., interleaving subscriptions with
  request/response on the same session in a custom way).

## mktdata field naming differs from refdata

This is the single most common source of "my code worked yesterday and now returns nothing" confusion. The `//blp/mktdata` service uses different field names than `//blp/refdata`:

| Concept | `//blp/refdata` (bdp/bdh) | `//blp/mktdata` (subscriptions) |
|---|---|---|
| Last trade price | `PX_LAST` | `LAST_PRICE` |
| Bid price | `PX_BID` | `BID` |
| Ask price | `PX_ASK` | `ASK` |
| Volume | `VOLUME` | `VOLUME` (same name, different semantics, RT cumulative) |
| Open | `PX_OPEN` | `OPEN` |
| High / Low | `PX_HIGH` / `PX_LOW` | `HIGH` / `LOW` |
| Mid | `PX_MID` | `MID` |
| Last trade size | `VOLUME_AVG_30D` (etc.) | `LAST_TRADE` (price + size on the trade element) |

When in doubt, check `assets/schemas/schema_mktdata.txt` directly: the subscription field catalog is enumerated in full there.

## The subscription topic string

Subscriptions are addressed by topic strings rather than raw tickers:

```
//blp/mktdata/ticker/AAPL US Equity?fields=LAST_PRICE,BID,ASK&interval=1.0
```

Components:
- `//blp/mktdata`: service prefix
- `ticker/...`: the topic type (`ticker/`, `cusip/`, `isin/`, etc.)
- `AAPL US Equity`: the security identifier
- `?fields=`: comma-separated subscription field list (mktdata names, not refdata names)
- `&interval=N`: conflation interval in seconds (1.0 = one update per second; 0 = no conflation, every tick)

Other useful query parameters:
- `&delayed=true`: explicitly request delayed data (free with most Terminal entitlements; real-time requires entitlement to the venue)
- `&interval=N&conflated=true`: explicit conflation flag

## Canonical xbbg pattern (preferred)

```python
from xbbg import blp
import asyncio

async def main():
    async with await blp.asubscribe(
        ["AAPL US Equity", "MSFT US Equity"],
        ["LAST_PRICE", "BID", "ASK"],
        backend="pandas",       # batch frames as pandas; or use raw=True for Arrow
        conflate=True,          # quote-update conflation; trades unaffected
    ) as sub:
        async for batch in sub:
            print(batch)        # one DataFrame per emitted batch
            # process the batch, push to a queue, write to disk, etc.

asyncio.run(main())
```

`asubscribe` parameters of note:

- `tickers` / `fields`: the universe and the mktdata field set
  (`LAST_PRICE`, `BID`, `ASK`, `VOLUME`, `OPEN`, `HIGH`, `LOW`,
  `MID`, …). See `assets/schemas/schema_mktdata.txt` for the full
  catalog. **Use mktdata field names**, not refdata names, see
  the table further down.
- `raw=True`: yield raw Arrow `RecordBatch` objects for max
  performance instead of building DataFrames.
- `tick_mode=True`: yield native dict ticks (implies `raw=True`).
- `conflate=True`: request Bloomberg-side conflation for quote
  updates; trades still arrive as received. Equivalent to the
  topic-string `interval=N` parameter in raw blpapi.
- `all_fields=True`: expose every top-level scalar subscription
  field even if not in the explicit `fields` list.
- `flush_threshold`, `stream_capacity`, `overflow_policy`: batching
  / backpressure controls. On xbbg 1.8+ a read combines up to 16
  already-queued updates by default (was 1).

**Rows are deltas, not full images (xbbg 1.4.12+).** A row carries
only the fields that changed. In dict ticks a missing key means
"unchanged" and a present `None` means Bloomberg cleared the value;
Arrow batches add a binary `__xbbg_present` column marking which
fields are present. Forward-fill per topic, or call `sub.latest()`
for one current row per security: columns `topic`, `last_update`,
`live`, `delayed`, then the fields. `latest()` returns a narwhals
frame over a pyarrow Table even with `backend="pandas"`, so call
`.to_pandas()` before pandas-only code.

Every batch also carries unrequested columns: `timestamp` (UTC),
`topic`, `MKTDATA_EVENT_TYPE` and `MKTDATA_EVENT_SUBTYPE`. The first
row per security is the `SUMMARY`/`INITPAINT` image (verified xbbg
1.8.1). In filtered mode (1.5+), rows that
carry none of the requested fields are skipped.

**Data loss ends the stream.** Bloomberg `DATALOSS` or a local queue
overflow delivers what was already queued, then raises
`BlpSubscriptionDataLossError` (its `topic` names the gap; `"*"` means
session-wide). Catch it and resubscribe for a fresh image. Subscription
rows identify securities by `topic`, not `ticker`/`security`.

Subscription recovery is automatic per Bloomberg SDK ≥3.11.6, per-
subscription availability transitions surface in `sub.topic_states`
(per topic: `state`, e.g. `"streaming"`, plus `delayed` and
`feed_topic` on xbbg 1.8.1).

For dynamic add/remove mid-stream:

```python
sub = await blp.asubscribe(["AAPL US Equity"], ["LAST_PRICE"])
async for batch in sub:
    if should_add_msft:
        await sub.add(["MSFT US Equity"], ["LAST_PRICE"])
    if should_drop_aapl:
        await sub.remove(["AAPL US Equity"])
```

There's also a sync `blp.subscribe` (auto-generated wrapper). It
returns the same `Subscription` shape but iterates synchronously.

## Raw blpapi async pattern (for legacy compatibility / custom event handling)

The async event-handler model is what `assets/examples/SubscriptionExample.py` uses and what Bloomberg recommends for subscriptions. The skeleton:

```python
import blpapi

class SubHandler:
    def processEvent(self, event, session):
        try:
            etype = event.eventType()
            if etype == blpapi.Event.SUBSCRIPTION_DATA:
                for msg in event:
                    topic = msg.correlationId().value()
                    # msg has the new field values; iterate elements
                    if msg.hasElement("LAST_PRICE"):
                        px = msg.getElementAsFloat("LAST_PRICE")
                        # ... your handler logic ...
            elif etype == blpapi.Event.SUBSCRIPTION_STATUS:
                for msg in event:
                    mtype = msg.messageType()
                    if mtype == blpapi.Names.SUBSCRIPTION_FAILURE:
                        # That subscription failed; others continue
                        pass
                    elif mtype == blpapi.Names.SUBSCRIPTION_TERMINATED:
                        # Server-initiated termination
                        pass
            else:
                # SESSION_STATUS, ADMIN, handle SlowConsumerWarning, DataLoss
                pass
        except blpapi.Exception as e:
            print(f"Error: {e}")
        return False  # return value is unused; convention is False

opts = blpapi.SessionOptions()
opts.setServerHost("localhost")
opts.setServerPort(8194)
opts.setMaxEventQueueSize(10000)  # raise for high-throughput streams

handler = SubHandler()
session = blpapi.Session(opts, handler.processEvent)

if not session.start():
    raise RuntimeError("session start failed")
if not session.openService("//blp/mktdata"):
    raise RuntimeError("//blp/mktdata open failed")

subs = blpapi.SubscriptionList()
subs.add(
    "//blp/mktdata/ticker/AAPL US Equity",
    "LAST_PRICE,BID,ASK",
    "interval=1.0",
    blpapi.CorrelationId("aapl"),  # used to identify this subscription in incoming events
)
session.subscribe(subs)
```

The handler runs on a Bloomberg-managed thread. Don't do heavy work inside `processEvent`. Push received data onto a queue and process it on a worker thread. If `processEvent` is slow, the event queue backs up and `SlowConsumerWarning` then `DataLoss` follow. See `references/errors.md` §"Subscription-specific errors".

## Synchronous alternative (`SubscriptionWithEventPolling`)

If your workflow is single-threaded and you want explicit control, use the sync pattern (`assets/examples/SubscriptionWithEventPollingExample.py`):

```python
session = blpapi.Session(opts)  # NO handler argument
session.start()
session.openService("//blp/mktdata")

subs = blpapi.SubscriptionList()
subs.add(...)
session.subscribe(subs)

while keep_going:
    event = session.nextEvent(500)  # 500ms timeout
    for msg in event:
        # Same handling logic, but you call it from your loop
        ...
```

**Don't mix the two flavors.** Calling `session.nextEvent()` after passing a handler to the constructor raises an exception. SKILL.md's session boilerplate covers both: match the pattern, don't blend.

## Subscription lifecycle: subscribe / modify / unsubscribe

- **Subscribe**: `session.subscribe(subscription_list)`, sends all subscriptions in one call.
- **Resubscribe**: `session.resubscribe(subscription_list, ...)`, change fields or interval on existing subs without dropping.
- **Unsubscribe**: `session.unsubscribe(subscription_list)`, stops the subscription.

Each subscription has a CorrelationId you set at subscribe time. Use unique IDs (per-ticker, per-subscription-purpose) so you can route incoming events to the right downstream consumer. The `correlationId().value()` pattern in the example above is how you read it back from a message.

## Common gotchas

- **Wrong field names.** `PX_LAST` doesn't exist on `//blp/mktdata`. Use `LAST_PRICE`. The reverse mistake also happens: `LAST_PRICE` doesn't exist on `//blp/refdata`. Check `schema_mktdata.txt` for subscription fields and `schema_refdata.txt` for request fields.
- **Conflation defaults.** Without `interval=N` in the topic string, you get every tick, high-volume securities can flood the queue. Set `interval=1.0` (one update per second) for typical analytical use. For tick-level work, leave it unset and budget for the throughput.
- **Delayed vs real-time entitlement.** Some Terminal users have only delayed-data entitlements for some venues. A subscription that returns nothing or `SubscriptionFailure: NOT_AUTHORIZED` may be a delayed-data security streamed without `&delayed=true`.
- **`processEvent` thread.** Anything blocking, DB writes, HTTP calls, heavy compute, does not belong in the handler. Push to a queue, process on a worker.
- **Snapshot at subscribe time.** A new subscription typically receives an initial recap with current values before live updates begin. Distinguish "first update" from "live update" if your downstream cares (the message type / field set is similar enough that it's easy to miss).
- **Session termination kills all subscriptions.** A `SESSION_TERMINATED` event invalidates everything. On reconnection, you must re-subscribe; nothing is automatically restored.
- **Don't subscribe to too many topics from one session.** Bloomberg has per-session subscription limits (varies by entitlement; typically several hundred to a few thousand). For larger universes, consider partitioning across multiple sessions or evaluating whether you actually need true streaming vs periodic `bdp` snapshots.

## Snapshot via subscription template

If you want subscription-quality data (real-time mid, bid, ask) but don't need a continuous stream, e.g., a one-off cross-asset snapshot, use `SnapshotRequestTemplate`. See `assets/examples/SnapshotRequestTemplateExample.py`. It batches snapshot requests through the subscription service, with explicit caching for repeated lookups. Faster than reopening subscriptions repeatedly.

## Cross-references

- SKILL.md "Wrapper choice" and "Canonical patterns": sync vs async session setup.
- `references/errors.md`: `SubscriptionFailure`, `SlowConsumerWarning`, `DataLoss` semantics.
- `references/reference_data.md`: `bdp` snapshot alternative for non-streaming use.
- `assets/schemas/schema_mktdata.txt`: full subscription-field catalog (LAST_PRICE, BID, ASK, etc.).
- `assets/examples/SubscriptionExample.py`: async event-handler pattern, full example.
- `assets/examples/SubscriptionWithEventPollingExample.py`: sync `nextEvent` pattern.
- `assets/examples/SnapshotRequestTemplateExample.py`: snapshot-via-mktdata for batched one-off lookups.
