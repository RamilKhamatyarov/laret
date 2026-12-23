# Proposal

## Why

`StatsCollector` gives an application local counters, yet it cannot show which commands fail on a particular release or platform, and it has no way to share usage data. Shipping analytics for a CLI framework needs an explicit consent boundary, a payload that contains no user input, and a receiver that gives the same guarantees as the client.

## What Changes

- Add an opt-in consent API that each application presents in its own interface. Consent is stored for one application and one receiver, covers the local extended history and outbound upload together, and must be granted again when the collection policy, fields, purpose, or receiver changes.
- Keep `StatsCollector`, its file format, enable switch, and `stats` commands unchanged. Its completed-command record also feeds the telemetry pipeline while consent is active; removing or resetting telemetry data never touches the base counters.
- Record per-invocation local events with the application and framework versions, command group and name, operating-system family and version, architecture, JVM or native runtime, exit code, duration, and UTC completion time. Applications supply command exclusions. Arguments, option values and names, output, error text, paths, environment values, hostnames, and OS usernames never enter the model.
- Retain local events for 30 days and at most 50 MiB by default, deleting the oldest records first. Closing a UTC day produces immutable daily aggregates with outcome counts, exit-code counts, and fixed duration histogram buckets.
- Upload closed-day aggregates after the next eligible invocation. A batch carries a random `batchId` but no installation or event identifier. Delivery is background work with a zero-millisecond wait budget, bounded retries, HTTPS validation, system proxy and trust-store support, and no cross-origin redirects.
- Add built-in `telemetry` commands for status, exact payload preview, local JSON and CSV export, local deletion, and the dashboard. An application grants or revokes consent through the public API. Revocation removes extended local history and queued data immediately; unsent work stops and the receiver's retention handles delivered aggregates.
- Add a terminal dashboard showing totals, success rate, per-command counts and error counts, p50, p95, maximum duration, a daily trend, and filters for period, application version, and operating system. It reads only local history and works without network access.
- Add a production receiver as a separate JVM module. It accepts only the versioned aggregate format, makes batch handling idempotent, stores only aggregates and short-lived deduplication records, applies bounded request and rate limits, and retains aggregates for 90 days by default. It does not persist source IP addresses, proxy headers, `User-Agent`, or request bodies.
- Disable automatic collection and upload in CI and non-interactive sessions by default. A dedicated environment variable can opt in for that environment without changing the saved user choice.

## Capabilities

### New Capabilities

- `usage-telemetry-consent`: application-scoped opt-in, receiver and policy binding, consent withdrawal, CI behavior, and lifecycle of extended data.
- `usage-telemetry`: extended command events, local retention, daily aggregation, upload delivery, queue behavior, and preview, export, and deletion commands.
- `usage-telemetry-dashboard`: local-only terminal reports, metrics, filters, and empty or disabled states.
- `usage-telemetry-receiver`: ingestion contract, idempotency, storage, retention, privacy, validation, and operational requirements for the receiver.

### Modified Capabilities

None. `StatsCollector` gains an internal observation point, while its recorded metrics, persistence, rendering, reset behavior, and enable rules keep the existing `stats-metrics` contract.

## Impact

Affects a new telemetry package in the client library, the internals of `StatsCollector`, feature registration and built-in command wiring, local storage, and the terminal UI. A new server module has its own storage dependency and deployment artifacts; it is not linked into the CLI or its native image. Existing `stats.json` files remain readable without migration. No endpoint is built in, no request is made before an explicit opt-in or an explicit CI opt-in, and no new runtime dependency is required by the client beyond the existing JDK HTTP client, Jackson, and terminal libraries.
