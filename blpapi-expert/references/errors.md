# Errors and Partial Responses

Bloomberg distinguishes four error scopes, one above the other. The hardest debugging cases come from confusing them — treating a per-field error as a request failure, or vice versa. The taxonomy:

| Scope | Where it lives | Meaning | What to do |
|---|---|---|---|
| `responseError` | Top-level on the response message | Whole request failed (bad args, unauthorized, request timeout, invalid override field) | Log and abort. Nothing in this response is usable. |
| `securityError` | Inside `securityData[i]` | Whole security failed (invalid identifier, not entitled to that security) | Skip that one security. The rest of the response is valid. |
| `fieldExceptions` | Inside `securityData[i]` (sibling of `fieldData`) | One or more fields failed *for this one security* (e.g., "Field Not Applicable") | Note which fields failed, use what came back. Don't drop the security. |
| Event-level (`SESSION_TERMINATED`, `SessionStartupFailure`, etc.) | The Event itself, not in a response | Transport-level failure; no response will arrive | Reconnect / restart session. |

Sources: `developer_guide.md` §9 (error code tables), §11 (handling reference errors with worked examples); `assets/examples/snippets/requestresponse/ReferenceDataRequests.py` (canonical handler); `schema_refdata.txt` (shape).

## Detecting each scope

```python
# Per-message handling, after pulling event, msg from the event loop.

if msg.hasElement("responseError"):
    # Whole request failed.
    err = msg.getElement("responseError")
    raise RuntimeError(
        f"{err.getElementAsString('category')} / "
        f"{err.getElementAsString('subcategory')}: "
        f"{err.getElementAsString('message')}"
    )

securities = msg.getElement("securityData")
for i in range(securities.numValues()):
    sec = securities.getValueAsElement(i)
    ticker = sec.getElementAsString("security")

    if sec.hasElement("securityError"):
        # That ticker failed; skip and continue.
        log.warning(f"securityError on {ticker}: "
                    f"{sec.getElement('securityError').getElement('message')}")
        continue

    # Process fieldData...
    fields = sec.getElement("fieldData")

    # Then check per-field errors, separately:
    if sec.hasElement("fieldExceptions"):
        excs = sec.getElement("fieldExceptions")
        for k in range(excs.numValues()):
            exc = excs.getValueAsElement(k)
            field_id = exc.getElementAsString("fieldId")
            err_info = exc.getElement("errorInfo")
            log.info(f"{ticker}: {field_id} not available — "
                     f"{err_info.getElement('subcategory')}")
```

The Bloomberg-authored `ReferenceDataRequests.processResponseEvent` (in `assets/examples/snippets/requestresponse/`) implements exactly this pattern.

## Common `responseError` codes (from dev guide §9.2.5)

For all `//blp/refdata` requests:

| Category | Subcategory | Meaning |
|---|---|---|
| `LIMIT` | `DAILY_LIMIT_REACHED` | User's daily request limit exhausted |
| `LIMIT` | `MONTHLY_LIMIT_REACHED` | User's monthly request limit exhausted |
| `NO_AUTH` | `INVALID_USER` | ASID/user not recognized |
| `NOT_ENTITLED` | `NOT_ENTITLED_FIELD` | User not entitled to a requested field/security |
| `BAD_SEC` | `INVALID_SECURITY_IDENTIFIER` | Security can't be parsed |
| `UNCLASSIFIED` | `UNKNOWN` | Internal error — usually transient, retry-eligible |

Specific to `HistoricalDataRequest`:

| Category | Subcategory | Meaning |
|---|---|---|
| `BAD_ARGS` | `INVALID_START_END` | startDate / endDate malformed or inverted |
| `BAD_ARGS` | `INVALID_CURRENCY` | Bad ISO currency code in `currency` |
| `BAD_ARGS` | `NO_FIELDS` | `fields` array was empty |
| `BAD_ARGS` | `TOO_MANY_FIELDS` | Field list exceeds Bloomberg's limit |
| `BAD_FLD` | `INVALID_FIELD` | Field name doesn't exist |
| `BAD_FLD` | `INVALID_OVERRIDE_FIELD` | Override `fieldId` doesn't exist |
| `BAD_FLD` | `NOT_APPLICABLE_TO_HIST_DATA` | Field exists but not as a historical time series |
| `BAD_FLD` | `NOT_APPLICABLE_TO_SECTOR` | Field exists but not for this market sector |
| `NOT_AVAILABLE` | `NOT_AVAILABLE_API` | Data not currently available |

Specific to `ReferenceDataRequest`:

| Category | Subcategory | Meaning |
|---|---|---|
| `NOT_AVAILABLE` | `INVALID_FIELD_DATA` | Field exists but data malformed |
| `BAD_ARGS` | `TOO_MANY_OVERRIDES` | Override list exceeds limit |
| `BAD_FLD` | `INVALID_OVERRIDE_FIELD` | Override `fieldId` doesn't exist |
| `BAD_FLD` | `NOT_APPLICABLE_TO_REF_DATA` | Field exists but not on `bdp` |

`IntradayBarRequest` / `IntradayTickRequest` add `BAD_ARGS / NO_EVENT_TYPE` (the `eventType` enum is required — TRADE, BID, ASK, etc.).

`RequestFailure` (a separate event type, `Event.REQUEST_STATUS`) typically means the request timed out before reaching the data backend. Treat as retry-eligible.

## Common `fieldExceptions`

Per-field errors that don't sink the whole security:

- `Field Not Applicable for Security` — by far the most common. Asking for `EQY_DVD_YLD_IND` on a non-dividend-paying stock or a bond returns this. Not a bug; it's the API saying "this field doesn't make sense here." Log and proceed.
- `INVALID_FIELD` (per-field, when the field name is malformed) — the rest of the security's `fieldData` is still valid. Fix the field name in the next request.
- `NOT_AUTHORIZED` — user not entitled to that field for that security. Same handling: skip the field, keep the security.

In the response tree, `fieldData` will be missing the failed fields, and `fieldExceptions` will have an entry for each. Don't crash if `fieldData` is shorter than expected — check `fieldExceptions` to find out what's missing and why.

## `PARTIAL_RESPONSE` vs `RESPONSE`

For multi-security requests, Bloomberg ships data progressively:

```
Event.PARTIAL_RESPONSE     ← arrives first, contains some securityData entries
Event.PARTIAL_RESPONSE     ← may arrive multiple times
Event.RESPONSE             ← always arrives last; signals "request fully served"
```

**Always drain to `RESPONSE`.** Stopping at the first `PARTIAL_RESPONSE` returns a partial dataset and looks like a complete response, leading to silent data loss. The pattern:

```python
while True:
    event = session.nextEvent(timeout_ms)
    for msg in event:
        # Process (PARTIAL_RESPONSE messages still contain real data)
        process_message(msg)
    if event.eventType() == blpapi.Event.RESPONSE:
        break
```

This is also why event handlers for analytical requests are usually overkill — a synchronous drain loop is simpler and harder to misuse.

## Session-level / transport errors

These arrive on `SESSION_STATUS` events, separate from response data:

| Message | Meaning | Action |
|---|---|---|
| `SessionStarted` | Session connected successfully | Continue — info only |
| `SessionStartupFailure` (`IO_ERROR`) | Couldn't connect at all | Check Terminal is running and logged in; check port 8194 |
| `SessionTerminated` (`IO_ERROR`) | Connection lost mid-session | Restart session and any pending requests |
| `SessionConnectionDown` | Transport down — pending requests will fail | Wait for `SessionConnectionUp` or restart |
| `SessionConnectionUp` | Transport restored | Resume |
| `ServiceOpened` | `openService` succeeded | Continue — info only |
| `ServiceOpenFailure` (`IO_ERROR`) | `openService` failed at the transport level | Retry; if persistent, check entitlements |

If you see `SessionConnectionDown` followed by `SessionConnectionUp` within a few seconds, that's typically a Bloomberg-side blip — recoverable. Sustained `SessionConnectionDown` past ~30 seconds usually means the Terminal disconnected (machine sleep, Terminal logout, network change).

## Subscription-specific errors

Real-time streaming has its own error envelope on `SUBSCRIPTION_STATUS` events:

- `SubscriptionFailure` — that one subscription failed (bad ticker, no entitlement). The session continues; other subscriptions are unaffected.
- `SubscriptionTerminated` — that subscription was terminated by the server.
- `SubscriptionStarted` — info-level success.

Plus admin events specific to streaming:

- `SlowConsumerWarning` — your application is processing events too slowly; the event queue is backing up. Drain the queue or risk `DataLoss`.
- `DataLoss` — the queue overflowed and Bloomberg dropped events. Already-received data is fine; you're missing whatever was dropped. Often non-recoverable for that data window.
- `SlowConsumerWarningCleared` — back to healthy.

See `references/subscriptions.md` for handling patterns.

## xbbg's silent-NaN behavior

xbbg wraps blpapi and turns most error conditions into NaN cells in the returned DataFrame. That's convenient but hides errors:

- A field that errored with `Field Not Applicable for Security` becomes a NaN cell, identical-looking to "no data" or "field returned null".
- A security with `securityError` may either be missing from the result entirely or appear as an all-NaN row, depending on xbbg version.

For exploratory work, NaN-handling is fine. For production / pipeline code, consider:

1. Counting NaN cells per ticker and per field, and logging the rate.
2. Turning xbbg's debug logging on (`from xbbg import blp; blp.debug = True` on some versions) to surface error categories.
3. For critical fields, dropping to raw blpapi where the error structure is explicit.

A NaN cell in xbbg without an explanation is a "go check the Bloomberg response yourself" signal — don't paper over it in downstream calculations.

## Retry / backoff guidance

Most Bloomberg errors are *not* retry-eligible — `INVALID_FIELD`, `BAD_ARGS`, `NOT_ENTITLED`, `INVALID_SECURITY_IDENTIFIER` won't change on retry. Retrying them just wastes the user's daily limit.

Retry-eligible categories:

- `responseError` with `UNCLASSIFIED / UNKNOWN` — internal Bloomberg error, often transient.
- `RequestFailure` (request timeout) — back off and retry, especially during peak hours.
- `NOT_AVAILABLE / NOT_AVAILABLE_API` — data temporarily unavailable.
- Any session-level error after `SessionConnectionUp` — the original request may need re-sending.

Reasonable backoff: exponential with jitter, ceiling at maybe 60s. Cap retries at 3-5; beyond that, log and surface to the user. Bloomberg has request-rate limits that punish aggressive retries.

## Cross-references

- SKILL.md "Element-tree parsing" — the underlying parsing rules.
- `references/reference_data.md` — the canonical request shape.
- `references/historical.md` — `HistoricalDataRequest` specifics, partial-response handling.
- `references/subscriptions.md` — `SUBSCRIPTION_STATUS` and slow-consumer handling.
- `references/overrides.md` — `INVALID_OVERRIDE_FIELD` and `TOO_MANY_OVERRIDES` causes.
- `references/developer_guide.md` §9 — full error code tables.
- `references/developer_guide.md` §11 — worked-example walkthrough of error handling.
- `assets/examples/snippets/requestresponse/ReferenceDataRequests.py` — canonical Python handler.
