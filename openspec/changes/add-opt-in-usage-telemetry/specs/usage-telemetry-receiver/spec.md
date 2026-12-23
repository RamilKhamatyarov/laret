# Usage Telemetry Receiver Spec Delta

## Purpose

Defines the production ingestion service for anonymous closed-day aggregates:
its wire contract, validation, durable idempotency, retention, privacy limits,
and operational boundaries.

## ADDED Requirements

### Requirement: Versioned ingestion exchange

The receiver MUST accept a JSON `POST` of an aggregate batch using schema version 1 and MUST require the JSON content type. It MUST require no user account, cookie, or user credential. A valid new batch receives 202 only after durable acceptance; malformed, unsupported, or semantically invalid input receives a 4xx response without changing counts.

#### Scenario: A valid batch is accepted

- **WHEN** a client posts a complete version 1 batch with the correct content type
- **THEN** the receiver stores its counts once and answers 202

#### Scenario: An unknown schema is refused

- **WHEN** a batch declares a schema version the receiver does not support
- **THEN** the receiver answers with a 4xx response and stores nothing

### Requirement: Strict schema and size limits

The receiver MUST reject unknown fields, invalid types, negative or fractional counts, histogram counts that do not sum to the entry total, impossible UTC days, unknown runtimes, and app identifiers outside the documented format. Defaults MUST be at most 1 MiB per request and 2048 entries per batch; a request over either bound receives 413 before any count is written.

#### Scenario: An unexpected field is refused

- **WHEN** a batch includes an extra field such as `email` or `installId`
- **THEN** validation rejects the whole batch with a 4xx response and stores no part of it

#### Scenario: A histogram must add up

- **WHEN** an entry reports total count 10 but its duration buckets sum to 9
- **THEN** the batch is rejected without a partial write

### Requirement: Idempotent batch acceptance

For one `(appId, batchId)` pair the receiver MUST treat the first accepted body as canonical. A retry with identical content MUST return success without changing aggregate counts. Reusing that key with different content MUST return 409 without changing stored counts. Batch receipts MUST survive for at least 30 days so retry windows cannot double count.

#### Scenario: A lost acknowledgement does not double count

- **WHEN** the receiver commits a batch, its response is lost, and the client retries the identical body
- **THEN** the second request succeeds and every count remains as after the first request

#### Scenario: Conflicting reuse is rejected

- **WHEN** an accepted `(appId, batchId)` arrives with changed count values
- **THEN** the receiver answers 409 and leaves the accepted counts unchanged

### Requirement: Durable atomic acceptance

Aggregate increments and the batch receipt MUST commit atomically before a 2xx response. A failure before commit MUST leave neither aggregate changes nor a receipt, and a retry after such a failure MUST still be able to succeed. A storage failure MUST return 503 and MUST NOT leave a partial batch visible.

#### Scenario: A crash before commit loses no partial data

- **WHEN** the receiver stops before completing a batch transaction
- **THEN** no counts or receipt from that batch are visible after restart

#### Scenario: A retry can finish an interrupted batch

- **WHEN** the first request fails before commit and the identical retry reaches a healthy store
- **THEN** that retry is accepted once with all counts intact

### Requirement: Bounded retention

The receiver MUST keep normalized aggregates for UTC days within the configured retention and MUST remove data older than 90 days by default. Batch receipts MUST survive for at least 30 days, with a 35-day default. Expired aggregates and receipts MUST be removed automatically at least daily; retention expiry MUST NOT remove newer days.

#### Scenario: Old aggregates expire

- **WHEN** a stored UTC day is older than the configured aggregate retention
- **THEN** a scheduled cleanup removes that day's aggregates while newer days remain

#### Scenario: Deduplication state expires

- **WHEN** a batch receipt is older than its retention window
- **THEN** cleanup removes the receipt as well as any remaining link from the batch to stored aggregate rows

### Requirement: No request metadata at rest

The receiver MUST NOT persist or log source IP addresses, remote ports, forwarded-for headers, cookies, `User-Agent`, or request bodies. It MUST NOT assign an identifier beyond the supplied random `batchId`, and operation logs MUST omit the body and all request metadata. In-memory abuse counters MAY use the transient source for no longer than 10 minutes and MUST NOT be written to disk.

#### Scenario: Request bodies do not survive processing

- **WHEN** a batch has been accepted and its temporary request buffer is released
- **THEN** no request body exists in storage or logs, only validated aggregate rows and a receipt

#### Scenario: A proxy header cannot create stored metadata

- **WHEN** a client sends `X-Forwarded-For` or `User-Agent`
- **THEN** neither value appears in persistent storage, response bodies, or telemetry receiver logs

### Requirement: Abuse limits and bounded work

The receiver MUST enforce configurable limits on request rate, per-app request rate, batch size, entry count, concurrent validation work, and storage growth. Exhausting a rate or work limit MUST return 408, 429, or 503 with `Retry-After` where applicable and MUST NOT partially store a batch. Rate counters MUST be bounded and MAY reset on restart; configuration and defaults MUST prevent unbounded queues.

#### Scenario: A burst is throttled without partial writes

- **WHEN** one source exceeds its configured request rate
- **THEN** excess requests receive 429 with `Retry-After` and none of them changes aggregate counts

#### Scenario: A slow or huge request cannot occupy the service indefinitely

- **WHEN** a request exceeds the configured body cap or validation deadline
- **THEN** the receiver aborts it with 413 or 408 and releases its work slot without storing anything

### Requirement: Operational supervision without usage exposure

The receiver MUST provide a liveness endpoint and a readiness endpoint that expose no usage data. Readiness MUST fail while the storage cannot accept transactions. Operational logs MUST be bounded JSON records with outcome, status, entry count, and latency, excluding app identifiers, command names, batch identifiers, addresses, and payload text.

#### Scenario: Unready storage is visible

- **WHEN** the receiver cannot open or write its store
- **THEN** the readiness endpoint reports not ready while liveness still reports the process is running

#### Scenario: Logs do not become a second telemetry store

- **WHEN** a valid batch is processed
- **THEN** its operational log contains outcome, status, entry count, and duration, with no command name, app ID, batch ID, IP, or request body

### Requirement: TLS deployment boundary

A production deployment MUST expose client ingestion only through TLS with a trusted certificate. The receiver's plaintext listener MUST bind only to a loopback or private interface behind the TLS terminator, and forwarded headers MUST be honored only when the immediate peer is configured as a trusted proxy. Deployment instructions MUST cover certificate ownership, the no-access-log setting, backup and restore, and non-root execution.

#### Scenario: Direct cleartext reachability is refused

- **WHEN** a deployment exposes the receiver's plaintext listener to an untrusted network
- **THEN** its startup validation refuses that configuration before accepting batches

#### Scenario: A restored receiver stays idempotent

- **WHEN** aggregates and batch receipts are restored from the same backup
- **THEN** retries for already accepted batches still produce no additional counts
