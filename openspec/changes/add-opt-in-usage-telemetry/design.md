# Design

## Context

`StatsCollector` is a process-wide object whose global middleware records each
completed command as cumulative counts, durations, exit codes, and a last
timestamp in one JSON file. It has no observer interface, no time series, and
no cross-process lock. `StatsMiddleware` owns the outer timing boundary, so it
already sees the result the new pipeline needs. Its existing outputs are used
by `stats show`, Prometheus scrapers, and tests and must remain stable.

Applications are built through `CliBuilder`. Internal feature installers can
add command groups and lifecycle hooks. The client is distributed as a JVM
library and a GraalVM native image, so a new client-side database or a service
framework would affect packaging. Commands are short-lived processes; there is
no background daemon.

The consenting person is the end user of an application, while the owner of
that application chooses the receiver and presents the consent notice. A
single binary on a developer machine is the normal runtime. The receiver is a
separate deployment with a different lifecycle, trust boundary, and storage
needs. The capability specs define the observable contract; this document
settles the internal structure.

## Goals / Non-Goals

**Goals:**

- Keep base statistics untouched and use their recording point for extended
  events.
- Keep consent, raw history, aggregates, and retry state local until the
  application has a valid grant.
- Use storage primitives that survive concurrent CLI processes and work in a
  native image without a new client dependency.
- Make outbound data independent of installations and individual runs while
  keeping retries idempotent.
- Deliver one deployable receiver that proves the wire contract, including its
  retention and privacy behavior.

**Non-Goals:**

- A hosted Laret endpoint, a default URL, or a shared application identifier.
- Server-side identity, user accounts, cross-device profiles, funnels, or
  attribution.
- Remote dashboards, alerts, a general query API, or data export from the
  receiver.
- Crash reporting, stack traces, text logs, arguments, or plugin telemetry.
- Multi-region or active-active receiver operation. The first receiver is one
  writer with backups.

## Decisions

### Application-owned feature and consent API

Telemetry is installed explicitly through a builder block:

```kotlin
CliBuilder("files", "1.4.0", "File utilities").telemetry {
    appId = "com.example.files"
    endpoint = URI("https://metrics.example.com/v1/aggregates")
    purpose = "Learn which commands fail after upgrades"
    receiverRetentionDays = 90
    excludeGroup("tenant")
    excludeCommand("file", "delete")
}
```

The builder installs the built-in `telemetry status`, `telemetry preview`,
`telemetry export`, `telemetry delete`, and `telemetry dashboard` commands.
It also exposes the application-facing consent object on `CliApp`; the
application reads a notice descriptor from it and calls `grant(policyId)` or
`withdraw()` only after drawing its own consent flow. There is no built-in
`enable` command. `delete` is the one built-in destructive control available
without the application, and it also withdraws the grant.
The top-level `telemetry` name is reserved when the feature is configured. An
application that already declares that group gets a builder error instead of
silently losing either command group.

`appId` is a stable, lower-case, reverse-DNS-style ASCII identifier. The
application version comes from the `CliBuilder` version. The SDK version comes
from the existing generated `BuildInfo`. The receiver retention shown in the
notice is supplied by the application because a third-party receiver owns
that policy. The bundled receiver uses 90 days by default.

The policy identifier is a digest over a canonical descriptor: the collected
field manifest and wire schema, purpose, receiver URL, local retention, and
declared receiver retention. Application and SDK version values are not
descriptor inputs. Changing a descriptor input makes the stored grant stale.
That is stricter than checking only individual fields and prevents a silent
expansion through a new purpose or a changed endpoint. The notice is a
structured value, not fixed consent copy, so each application can localize
and present it as it does other UI.

### One recording point, two stores

`StatsCollector.record` emits an internal immutable completion record after
its existing state update. The record contains the group, command, clamped
duration, exit code, and the same completion time used for the base update.
Listeners run after the base update and must not hold the collector lock.
Each listener is isolated: any telemetry exception is caught and reported as
a quota-free local diagnostic, so `StatsCollector` still returns normally.
No timer is installed a second time, which removes a source of disagreement
between the two reports.

The collector already checks its enable switch before recording. Help,
validation failures, and commands skipped while `LARET_STATS_DISABLED` is
active therefore produce no extended event without a second definition of
"recorded". Base persistence, snapshot shapes, and reset operations do not
learn about telemetry.

Telemetry registration is a process-level observer with active application
scopes. Tests configure a fresh observer registry, clock, home directory, and
environment. Applications normally create one scope per process. The active
scope is consulted after base recording; inactive scopes do no local writes.

### Consent state and revocation

The client uses `~/.laret/telemetry/scopes/<scope-key>/` as its local root. The
key is a local SHA-256 of `appId` and the canonical receiver URL. It is never
sent. Canonicalization lower-cases the scheme and host, removes default port
and fragment, and preserves path and query. Credentials in the URL are
rejected.

A `consent.json` record stores the scope, opaque policy identifier, grant
state, and grant time. It contains no user name. The consent store is replaced
atomically. Missing, corrupt, or unwritable state means "not granted"; a
grant is acknowledged only after the new record is durable. Before collection
or delivery, the process checks both the platform environment and the record.

All consent changes and delivery starts take the same per-scope file lock.
A worker rechecks the grant under that lock immediately before sending.
Withdrawal removes the grant first and then deletes pending batches and raw
history. A worker that already passed the check may finish its current
request; its completion path checks the grant again and never recreates
deleted queue files. This gives withdrawal a defined boundary without trying
to cancel bytes already sent to the network.

A stale policy leaves retained history readable and pauses new capture and
delivery. A new grant for the current policy resumes delivery of still-valid
schema-version-1 batches. Incompatible queued data is discarded. The same
lock serializes purges, retention, and aggregation.

`CI` truthiness uses the existing configuration boolean vocabulary. The CI
override is read for each run and never written to consent state. No
environment variable enables telemetry in an interactive session except the
ordinary application call to `grant`.

### Files instead of a client database

Each scope keeps append-only daily JSON Lines event files and immutable JSON
documents for closed days. Atomic temporary-file moves create consent,
aggregate, and pending-batch files. A per-JVM mutex plus an OS file lock
protects mutations; holding the OS lock across writes prevents another
process from reading a half-appended line. Append records end with a newline
and are length-checked while reading. Readers can skip a damaged tail or
isolated invalid line without discarding valid neighbors.

An aggregate manifest is written once per closed UTC day, after the day is
over. It stores the aggregate entries, the random identifiers assigned to
its upload chunks, and whether each chunk is pending or delivered. Pending
chunk bodies are sealed from that manifest. If a process stops between
sealing files, recovery regenerates an unfinished chunk using the identifier
already in the manifest. A chunk marked delivered is never regenerated even
after its body has been removed. Retention treats a manifest and its
undelivered chunks as one unit, so an eviction cannot trigger regeneration.
The manifest makes retry identity survive crashes without deriving
identifiers from the machine.

A 2xx response marks the chunk delivered before its body file is removed.
The reverse ordering would leave a crash window in which a missing body looks
like unfinished sealing and gets generated again. Cleanup removes any body
whose manifest already says delivered.

The default root lives below the existing per-user `.laret` directory, next
to but separate from `stats.json`. It is accessible only to that OS user
where the filesystem supports permissions. The base statistics file is never
part of telemetry quota or cleanup. Cleanup runs during eligible invocations
under the scope lock, removes records older than 30 days, and then removes
oldest records until total telemetry bytes fit 50 MiB. It is bounded and
idempotent so a crash can run it again. A failed cleanup or append is ignored
by the command and leaves valid records intact.

Files were chosen over SQLite in the client because the native image already
depends on Jackson and filesystem access. SQLite would add a native library
and reflection/resource configuration to every image. The trade-off is more
explicit locking and compaction code, covered by concurrent-process tests.

### Wire schema

Schema version 1 is one JSON object per HTTP request:

```json
{
  "schemaVersion": 1,
  "batchId": "7cc14a91-04fd-4c72-8b84-3eb1dd6de249",
  "appId": "com.example.files",
  "utcDay": "2026-12-21",
  "entries": [
    {
      "appVersion": "1.4.0",
      "sdkVersion": "0.2.1",
      "group": "file",
      "command": "create",
      "osFamily": "windows",
      "osVersion": "11",
      "architecture": "x86_64",
      "runtime": "jvm",
      "exitCode": 0,
      "count": 42,
      "durationBuckets": [0, 0, 1, 2, 4, 10, 15, 8, 2, 0, 0, 0, 0, 0, 0, 0]
    }
  ]
}
```

The 16 duration slots correspond to the upper bounds in the
`Fixed duration buckets` requirement, followed by overflow. `count` is the
sum of all 16 slots; it is repeated as a validation aid. An entry is unique
by every field before `count`, including `sdkVersion` and raw exit code.
`batchId` is a version-4 UUID generated from a cryptographic random source
when a chunk is sealed. Entries are sorted by their full key so retries and
previews have stable bytes. Days cannot mix because `utcDay` is top-level.
Version values live on entries because an upgrade can happen during a day.

The local event uses `completedAtUtc` at full timestamp precision plus exact
`durationMs`. Its fields map to the wire fields without arguments, message
text, or a free-form metadata map. The event JSON is versioned by its storage
directory; the export wrapper carries a schema version.

The wire serializer is an explicit data class mapping, not Jackson's default
object dump of a general map. The receiver rejects unknown properties.
Adding a property therefore requires a schema version and a policy-version
change rather than silently crossing the boundary.

### Delivery lifecycle

The main invocation path records the base and extended completion first.
Maintenance inside the per-scope lock seals closed days, applies retention,
and produces the pending list. A single daemon worker then attempts due
batches while the process continues. It does not join at shutdown. The
worker uses one reusable JDK `HttpClient` with daemon threads, system proxy
selection, the default trust context, explicit connect/request timeouts, and
manual redirect handling. Version 1 follows no redirects; the configured
endpoint must be the final URL. That is stricter than the permitted
same-origin behavior and avoids replaying a body to a new resource.

The synchronized prefix can read and seal files, but only the worker performs
network I/O. Any unfinished request or unacknowledged batch remains on disk,
so process exit is an ordinary interruption rather than a lost queue update.
Each invocation makes at most one attempt for a batch. Exponential
per-batch backoff and a valid `Retry-After` delay the next attempt; both are
metadata beside the immutable payload, and both disappear with the batch on
2xx or permanent rejection. 408, 425, 429, and 5xx are retryable; other
non-2xx statuses are permanent. Permanent failures are retained only as a
short diagnostic and never block a command.

Pending body files contain the canonical bytes. `telemetry preview` prints
those bytes and the destination. Upload reads the same file, so whitespace
and property order cannot differ between preview and retry. A newly sealed
day is generated before preview renders, without contacting the receiver.

### Dashboard calculation

The dashboard reads the same event files through a snapshot reader and maps
them into filterable report rows. No network service or browser is involved.
The default period is seven days, with choices over the retained window, and
all periods use UTC boundaries. The overview, table, and daily series are
derived from the same filtered list so they cannot disagree.

Percentiles use nearest-rank directly on sorted exact durations. The
histogram is only for outbound aggregates and never feeds the local
p50/p95 values. The screen is split into a report model and terminal
rendering so calculations can be tested without a terminal. The existing
JLine and Mordant dependencies provide input, color capability detection,
and layout. Refresh rechecks consent; revocation closes the report view and
shows the disabled state.

### Receiver as a separate module

A sibling Gradle module, `telemetry-receiver`, is a JVM 25 application and is
not part of the client artifact or native image. It uses the JDK HTTP server
behind a TLS-terminating reverse proxy and SQLite through `sqlite-jdbc` in WAL
mode. The HTTP server is sufficient for a bounded single-node ingest API and
avoids adding a server framework to the project; the proxy owns public TLS,
slow-client handling, and access-log configuration. SQLite gives one
transaction that joins a receipt with its aggregate increments, without
operating a second database. This is a single-writer design; horizontal
scale-out is outside this change.

Routes are `POST /v1/aggregates`, `GET /healthz`, and `GET /readyz`.
The aggregate table is keyed by day, app, versions, command, platform,
runtime, exit code, and bucket index, with counts as values. A `batches` table
holds `(appId, batchId)`, a digest of the canonical accepted body, and receipt
time. A new batch inserts aggregate rows and its receipt in one immediate
transaction. A receipt with the same digest returns success without another
insert; a different digest returns 409. The digest is used only for conflict
detection, never for accounting.

Validation occurs before the transaction: enforce the body cap while reading,
reject compressed bodies, parse strictly with unknown fields forbidden, check
entry and count bounds, verify histogram sums, validate the UTC day and
enumerations, and reject unsupported schema versions. Invalid input gets a
specific 4xx code but never echoes values from the request. Readiness opens
the store and runs a write probe. A startup/shutdown scheduler runs retention
cleanup daily and once at startup.

The plaintext listener defaults to loopback and accepts another interface
only when the configuration names it as behind a trusted TLS proxy. A
configuration that binds a public interface without that explicit trust
setting fails before listening. The proxy must use a trusted certificate,
disable access logs that contain source addresses, and forward a canonical
client address only from a trusted immediate peer. In-memory token buckets
use that address and the app ID for at most ten minutes; neither is logged or
persisted. Operational logs are emitted as JSON to stderr with outcome,
status, entry count, and duration only. Metrics and dashboards for the
receiver are not part of this change.

The module ships with an executable distribution, Dockerfile, example reverse
proxy configuration, settings for database path, retention, request and rate
limits, trusted proxy addresses, and a runbook for backup, restore, graceful
stop, and schema upgrade. A backup includes both aggregate and receipt
tables so a restore preserves idempotency. The implementation uses one schema
version and refuses to start with a newer unknown database migration.
Receipt retention cannot be configured below the 30-day minimum.

### Compatibility and evolution

Client data is new, so no `stats.json` migration exists. Removing telemetry
configuration leaves old files under their retention policy; deleting them
requires a build that still knows the scope or manual removal by the user.
An older SDK ignores the new directory tree.

The receiver exposes only schema version 1. Deploying a future schema needs
a new route or a negotiated version before clients emit it. Policy changes
are independent of wire compatibility and always invalidate consent for new
collection in the client that detects them. Database migrations preserve
accepted counts and receipts before serving readiness again.

## Risks / Trade-offs

- **Raw names and exit codes can reveal application internals.** Exclusion is
  explicit, names remain readable, and no input or free text is captured.
  Application owners must exclude commands or groups whose names encode
  customers or secrets; the docs and consent notice need examples.
- **Removing installation identifiers limits analysis.** There are no unique
  installations, cohorts, or multi-batch linkable funnels. Batch-level
  idempotency remains, and only daily totals and histograms are available for
  aggregate analysis.
- **A short-lived CLI may exit before upload.** Zero wait and best effort can
  delay or lose a sample when the queue expires. This is preferable to adding
  latency; subsequent launches retry with the same batch identifier.
- **Filesystem storage needs careful recovery.** Multi-file sealing and
  concurrent processes create more failure windows than one database. Locks,
  immutable chunks, atomic replacement, isolation of damaged records, and
  crash/concurrency tests contain the risk.
- **Single-node SQLite is not highly available.** One receiver is a single
  writer with backups. Operators needing horizontal scale need a different
  store and a later design.
- **Public ingestion is untrusted.** A client-embedded application key is not
  a secret and is not used here. Bounded requests and in-memory rate limits
  reduce accidental floods and simple abuse, while dedicated networks or a
  gateway are deployment controls. Aggregates are usage estimates, not an
  integrity-protected billing source.
- **No stored IP does not erase the network path.** A TLS terminator, proxy,
  or operating system may log addresses independently. The deployment guide
  configures known logs and names the remaining boundary; the application
  cannot promise what infrastructure outside its control retains.
- **The SDK cannot prove a user saw the notice.** It enforces that only an
  explicit application grant enables collection and that scope changes
  invalidate it. Application code remains responsible for presenting the
  required notice truthfully.
- **Background work is not observability-grade telemetry.** Delivery may lag
  a day or more, and one batch can arrive after many invocations. The local
  dashboard reads exact local events and does not depend on upload success.

## Migration Plan

1. Ship the client package and its opt-in builder API with no configured
   default endpoint. Existing applications do not link a receiver and behave
   as before.
2. Deploy one receiver instance with its database on durable storage, TLS
   terminator, access logs disabled for ingestion, and backups configured.
3. Configure an application's endpoint and let its own UI collect consent.
   Sending starts only after a grant and the first closed UTC day.
4. To roll back the client, stop using the telemetry block or ship an SDK that
   ignores the new files. Base statistics need no conversion. Revoke or delete
   local data before rollback when local retention must not run out on its
   own. Receiver data has no per-install deletion operation; retention removes
   it.
5. Back up the receiver database and receipts before replacing the module.
   Restore both tables together. Never restore aggregates without receipts
   during a period in which old retries may arrive.

No live hosted endpoint is part of this change. Deployment is owned by the
application publisher or an operator chosen by that publisher.
