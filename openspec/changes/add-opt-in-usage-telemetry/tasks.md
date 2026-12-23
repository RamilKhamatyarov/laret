# Tasks

## 1. Client foundation and the StatsCollector seam

- [ ] 1.1 Add telemetry configuration types, `appId` validation, receiver URL canonicalization, command exclusions, the collection-policy descriptor, and the structured consent notice; verify tests reject malformed IDs, credentials in URLs, and non-loopback HTTP, and that changing a field, purpose, receiver, or retention changes the policy identifier.
- [ ] 1.2 Add the `CliBuilder.telemetry` block, install the telemetry feature and built-in command group through the existing feature registry, and expose the application-facing facade on `CliApp`; verify an application without the block has unchanged commands and output, configuring a receiver alone enables no collection, and an existing top-level `telemetry` group fails with a clear builder error.
- [ ] 1.3 Add an internal completion observer to `StatsCollector` that publishes only after the existing base update, carries the same clamped duration, exit code, and completion time, and isolates listener failures; verify all existing collector and middleware tests pass unchanged, `LARET_STATS_DISABLED` skips the event, and a throwing listener cannot alter a command's result or exception.

## 2. Consent lifecycle

- [ ] 2.1 Implement atomic per-scope consent storage under the user's telemetry directory, binding a grant to OS user, `appId`, canonical endpoint, and policy identifier; verify fresh and cross-application scopes stay disabled, a valid grant survives a process restart, changed scope or policy is stale, and missing, corrupt, or unwritable state fails closed.
- [ ] 2.2 Implement application `grant`, `withdraw`, and local deletion operations with the per-scope process lock, deleting extended history, pending chunks, and retry metadata on withdrawal and rechecking the grant before delivery; verify revocation survives concurrent processes, an in-flight completion cannot recreate deleted files, and base `StatsCollector` counters remain intact.
- [ ] 2.3 Implement CI and non-interactive gating plus the one-run `LARET_TELEMETRY_CI_OPT_IN` override, including the truthy-value rules; verify a saved grant is ignored in CI without the variable, the override permits one run without creating or changing consent, and the next run without it is off.
- [ ] 2.4 Add the embedding guide and API KDoc for the consent notice, required notice contents, application-owned UI, policy renewal, and withdrawal; verify the documented Kotlin example compiles as a test fixture and names every field required by the consent spec.

## 3. Extended history

- [ ] 3.1 Implement the local event model and capture path from the `StatsCollector` completion record, including completion time, exact duration, exit code and runtime kind, app/SDK versions, and normalized platform values; verify allowlisted JSON fields only, one event per recorded command, no event for help or rejected input, and parity with base counts after a mixed run.
- [ ] 3.2 Implement group and individual command exclusions at the capture boundary and include them in policy-document tests; verify excluded commands still change `StatsCollector`, siblings remain captured, and matching uses the recorded group and command name.
- [ ] 3.3 Implement the append-only daily event store with intra-JVM locking and OS file locks, atomic consent/queue file replacement, schema-versioned reads, and isolation of a damaged line; verify two simultaneous processes produce both events once, readers observe no partial records, and one corrupt entry does not hide valid neighbors or fail a command.
- [ ] 3.4 Implement the 30-day and 50 MiB default cleanup, oldest-first eviction, cleanup idempotence, and exclusion of `stats.json` from quota; verify boundary timestamps, both limits independently, a crash between cleanup steps, and unchanged base counters after cleanup.
- [ ] 3.5 Document the local storage layout, field allowlist, exclusion behavior, retention, and filesystem permissions; verify the document names every stored field and matches the constants and paths used by tests.

## 4. Aggregation, wire format, and delivery

- [ ] 4.1 Implement closed-day aggregation by app version, SDK version, command group and name, OS, architecture, runtime, and exit code using the 15 inclusive duration bounds and overflow slot; verify exact boundary values, bucket-to-count sums, deterministic entry order, and the exclusion of an open UTC day.
- [ ] 4.2 Implement immutable daily manifests with pending and delivered chunk marks and sealed upload bodies with cryptographically random `batchId` values, last-writer-safe sealing and recovery after a partial write; verify concurrent sealing creates one manifest, a recovered pending chunk keeps its original identifier and bytes, a delivered chunk is not regenerated after body removal, and no installation-derived value enters the ID.
- [ ] 4.3 Implement the explicit schema-version-1 JSON mapping and canonical bytes for only the wire fields; verify a golden payload, a new random ID per sealed chunk, stable bytes on retry, no `installId` or event ID, and rejection of local-only values at the boundary.
- [ ] 4.4 Implement the daemon delivery worker, closed-day eligibility, one attempt per batch per invocation, request timeouts, 2xx acceptance, retryable statuses and network failures, permanent-failure removal, exponential backoff, and `Retry-After`; verify a blocked receiver never delays command completion, process exit leaves pending bytes, and 503 retries reuse the same body while 400 is not retried.
- [ ] 4.5 Implement and test the HTTP policy: HTTPS-only remote endpoints, loopback HTTP for development, certificate and hostname validation, default trust store and system proxy, no downgrade, and no redirect-following in version 1; verify a self-signed untrusted receiver fails, a trusted test certificate succeeds, a cross-origin redirect transfers no data, and the threaded client does not keep the process alive.
- [ ] 4.6 Document the version-1 wire schema, anonymous properties, retry and status rules, endpoint requirements, and the limits of anonymity; verify the documented payload matches the golden test and includes every accepted field.

## 5. Built-in telemetry commands

- [ ] 5.1 Implement `telemetry status` and `telemetry preview` with no network path, accurate granted, stale, denied, CI-off, count, and queue states; verify the preview bytes equal the body a subsequent fake-receiver request uses, including its batch identifier, and that both commands work with the receiver unreachable.
- [ ] 5.2 Implement `telemetry export` for JSON and CSV to stdout or a file, preserving UTC timestamps, integers, escaping rules, and stable column names; verify export parity for every local event field, CSV round-trips special characters, an unwritable destination fails without deleting history, and neither format contains queue-only fields.
- [ ] 5.3 Wire `telemetry delete` to the withdrawal-and-purge operation with a clear local completion message and no receiver call; verify it works in a non-interactive shell, removes consent, history, and pending files, is idempotent, and leaves `stats show` data intact.
- [ ] 5.4 Document every telemetry command, its output, the app-only grant flow, and local deletion versus receiver retention; verify the command help snapshots and documentation agree on names, options, and disabled behavior.

## 6. Local dashboard

- [ ] 6.1 Build a report model that filters by UTC period, application version, and OS, and derives overview totals, success rate, per-command counts and errors, maximum, and nearest-rank p50 and p95 from raw local events; verify the spec examples, zero-event and zero-division cases, filtered consistency across all panels, and zero-filled UTC days.
- [ ] 6.2 Implement the read-only terminal dashboard with the existing terminal libraries, including overview, command table, daily trend, filter changes, refresh, disabled and empty states, and non-interactive refusal; verify it reads only the current scope, remains functional with no network, never calls a consent grant or upload operation, and refresh reflects a later revocation.
- [ ] 6.3 Document the dashboard views, percentile definition, UTC boundaries, and why local percentiles can differ from outbound histogram estimates; verify the documented examples match the report-model tests and the help output lists the available filters.

## 7. Receiver storage and protocol

- [ ] 7.1 Add the separate `telemetry-receiver` JVM module with its own application entry point, JDK HTTP server, Jackson, SQLite JDBC, and configuration parsing; verify the root client artifact has no new production dependency, the receiver module builds independently, and configuration rejects missing or non-writable storage at startup.
- [ ] 7.2 Implement the aggregate and batch-receipt schema with transactions, canonical body digests, duplicate success, conflicting 409, and rollback on injected storage failure; verify concurrent retries add each count once, a failed commit leaves no rows, a restored backup with receipts remains idempotent, and a restart finishes interrupted work correctly.
- [ ] 7.3 Implement strict schema-version-1 validation covering unknown fields, types, count limits, UTC day, runtime and OS values, app ID format, total versus histogram sums, and the default 1 MiB and 2048-entry caps; verify each invalid class returns a specific 4xx without partial rows and oversized bodies fail before parsing.
- [ ] 7.4 Implement scheduled and startup retention for 90-day aggregate data and 35-day receipts, with index-backed deletion and no impact on newer days; verify boundary days, idempotent concurrent cleanup, receipt expiry after the client retry window, and no remaining batch link in aggregate rows.

## 8. Receiver HTTP surface and safeguards

- [ ] 8.1 Implement `POST /v1/aggregates`, `GET /healthz`, and `GET /readyz` with status mapping for accepted, malformed, unsupported, duplicate, conflict, throttled, overloaded, and storage-unavailable cases; verify integration tests cover each status, readiness fails without a usable database, and health exposes no usage data.
- [ ] 8.2 Implement bounded worker capacity, read/validation deadlines, request and per-app rate limits, and Retry-After responses; verify a burst receives 429 without partial writes, a slow or oversized body releases its slot, counters stay bounded, and counters reset on restart without changing stored aggregates.
- [ ] 8.3 Implement privacy-safe operational logs and enforce the TLS deployment boundary, trusted-proxy handling, and configuration refusal for unsafe public plaintext binding; verify captured logs contain only outcome, status, entry count, and duration, injected IP or User-Agent never appears in rows, responses, or logs, and untrusted forwarded headers are ignored.

## 9. Receiver packaging and operations

- [ ] 9.1 Add the receiver distribution, non-root container image, example TLS reverse-proxy configuration with access logging disabled, and environment-based configuration reference; verify the image starts as a non-root user, becomes ready, accepts a valid batch through the proxied HTTPS path, and refuses an unsafe direct plaintext configuration.
- [ ] 9.2 Implement graceful shutdown and the documented backup/restore procedure for both database tables, plus schema-migration checks that refuse an unknown newer store; verify a backup taken during idle traffic restores with equal counts and receipts and an unknown migration fails readiness without data loss.
- [ ] 9.3 Write the receiver runbook and API guide covering deployment boundary, limits, retention, read-only SQL reporting examples, no-log guarantees, backup cadence, restore, upgrade, and rollback; verify its example commands run against the packaged receiver and every operational requirement has a documented procedure.

## 10. Cross-component verification

- [ ] 10.1 Add an end-to-end test using the real client pipeline and receiver over loopback: grant consent, record successful and failing commands, close the UTC day with a fake clock, upload through the background worker, lose one acknowledgement and retry, check idempotent receiver counts, open the local report model, export both formats, then revoke; verify no install ID is present and base statistics survive.
- [ ] 10.2 Run the client and receiver unit/integration suites, ktlint and other configured Gradle quality checks; verify all pass and that the existing statistics, configuration, and native-image tests have no regressions.
- [ ] 10.3 Build the client native image and add a smoke test that records telemetry using the native runtime label and writes/reads its local store; verify the captured runtime is `native`, the image starts without new reflection configuration, and a command with consent off makes no network attempt.
- [ ] 10.4 Run the documented quickstarts and review the completed change against all four delta specs; verify every requirement has a passing automated check or a recorded manual verification and that no default endpoint, install identifier, or prohibited field appears in shipped defaults.
