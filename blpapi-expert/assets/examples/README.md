# BLPAPI Examples

> **Scope note (added by skill author, not Bloomberg):** this skill
> targets the Desktop API only. Bloomberg's full SDK distribution
> includes additional examples for Server API / B-PIPE patterns
> (publishers, contributions, entitlement verification, custom
> services, user-mode pass-through). Those have been removed from
> this folder and from the index below since they are out of scope.
> The remaining examples are unmodified Bloomberg-authored Python.
> Look in `snippets/` for shared code factored out of the top-level
> examples.

| Example | Keywords |
|---------|----------|
| [ApiFieldsExample](#apifieldsexample) | `apiflds`, `fields`, `request` |
| [MultipleRequestsOverrideExample](#multiplerequestsoverrideexample) | `request`, `overrides` |
| [RefDataTableOverrideExample](#refdatatableoverrideexample) | `request`, `table-overrides`, `refdata` |
| [RequestResponseExample](#requestresponseexample) | `request`, `refdata`, `overrides`, `historical`, `intraday` |
| [SecurityLookupExample](#securitylookupexample) | `request`, `instruments` |
| [SnapshotRequestTemplateExample](#snapshotrequesttemplateexample) | `snapshot`, `subscription` |
| [SubscriptionExample](#subscriptionexample) | `asynchronous`, `subscription` |
| [SubscriptionWithEventPollingExample](#subscriptionwitheventpollingexample) | `synchronous`, `subscription` |

---

## ApiFieldsExample

Sends a request for the fields available for accessing market data and reference data.

#### Useful for

- Discovering available fields when subscribing to market data or making requests for reference data.

#### Sample Arguments

`-H  <host>:<ip> --auth <auth> --request <requestType>`

There are 4 types of requests: CategorizedFieldSearchRequest, FieldInfoRequest, FieldListRequest, and FieldSearchRequest.

## MultipleRequestsOverrideExample

Demonstrates how to send requests with different overrides and correlate them to responses using `CorrelationId`.

#### Useful for

- Keeping track of multiple requests sent at the same time.

#### Sample Arguments

Note: Can be run with no arguments

`-H <host:port> --auth <auth>`

## RefDataTableOverrideExample

Demonstrates how to send a `ReferenceDataRequest` that uses table-style
overrides — required for some bulk fields whose override values are
themselves multi-column rows (e.g. portfolio analytics).

#### Sample Arguments

`-H <host:port> --auth <auth>`

## RequestResponseExample

Demonstrates how to make a request and process a response. By default, the service used is `//blp/refdata`, but can be set to any variation of `//blp/refdata`, such as `//blp/staticmktdata`.

#### Sample Arguments

Note: Can be run without arguments

`-r <requestType>`

There are 4 request types: `ReferenceDataRequest`, `ReferenceDataRequestOverride`, `ReferenceDataRequestTableOverride`, and `HistoricalDataRequest`.

## SecurityLookupExample

Demonstrates how to use the Bloomberg Instruments service to look up details about securities.

#### Sample Arguments

There are 3 request types: `instrumentListRequest`, `curveListRequest`, `govtListRequest`. For each request type, the user can specify filters i.e., search conditions.

Instrument List (Default):

`-S AAPL -F yellowKeyFilter=YK_FILTER_EQTY`

Curve List:

`-r curveListRequest -S GOOG -F countryCode=US`

Govt List:

`-r govtListRequest -S GOOG -F countryCode=US`

## SnapshotRequestTemplateExample

Demonstrates how to make snapshot requests. Snapshots are made by first creating a snapshot template, then sending requests using the template.
This example also batch processes the snapshot templates (batch size is set to 50) because requests are throttled in the infrastructure.

#### Useful for

- Getting a "snapshot" of subscription data without having to process real-time ticks

#### Sample Arguments

`-H <host:port> -s //blp/mktdata --auth <auth> -t "/ticker/SPY US Equity" -f ASK -f BID -f LAST_PRICE -t "/ticker/MSFT US Equity`

## SubscriptionExample

Demonstrates how to make subscriptions. Handles data asynchronously, using a session with an event handler. Also demonstrates various subscription-related messages, e.g., `SlowConsumerWarning`, `SlowConsumerWarningCleared`, and `DataLoss`.

#### Useful for

- Using BLPAPI asynchronously, processing events with an event handler (see `SubscriptionWithEventPollingExample` for synchronous usage)

#### Sample Arguments

Note: Can be run without arguments

`-H <host:port> -a <auth> -t "/ticker/IBM US Equity`

## SubscriptionWithEventPollingExample

Demonstrates how to make subscriptions. Handles data synchronously.

#### Useful for

- Using the BLPAPI synchronously, processing events with `session.nextEvent()` (see `SubscriptionExample` for the recommended asynchronous usage)

#### Sample Arguments

Note: Can be run without arguments

`-H <host:port> -s //blp/mktdata -f LAST_PRICE -f BID -t "/ticker/SPY US Equity" -t "/ticker/IBM US Equity" --auth <auth> --max-events 2`

---

## snippets/

Shared code factored out of the top-level examples. Useful as
standalone references for individual request shapes.

- `snippets/apiflds/` — field discovery requests against `//blp/apiflds`:
  `ApiFieldsRequestUtils`, `CategorizedFieldSearchRequests`,
  `FieldInfoRequests`, `FieldListRequests`, `FieldSearchRequests`.
- `snippets/instruments/` — security/curve/govt lookup against
  `//blp/instruments`: `CurveListRequests`, `GovtListRequests`,
  `InstrumentListRequests`.
- `snippets/requestresponse/` — the four core request types against
  `//blp/refdata`: `HistoricalDataRequest`, `IntradayBarRequests`,
  `IntradayTickRequests`, `ReferenceDataRequests`.

The `snippets/requestresponse/` files are the most directly reusable —
each is a self-contained request build + response parse pattern for
its request type.
