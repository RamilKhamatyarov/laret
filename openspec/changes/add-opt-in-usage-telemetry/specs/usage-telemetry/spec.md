# Usage Telemetry Spec Delta

## Purpose

Defines the local extended command history, how it becomes closed-day
aggregates, and how those aggregates reach an application-chosen receiver
without identifiers or command input.

## ADDED Requirements

### Requirement: Extended event capture

For a consented scope where automatic collection is allowed, every non-excluded command execution that `StatsCollector` records MUST produce one local extended event with the same exit code and non-negative duration. Help, rejected invocations, and executions skipped because `StatsCollector` is disabled MUST produce none. Local storage MUST NOT change the command's result.

#### Scenario: One completed command, one event

- **WHEN** a recorded command finishes after consent is active
- **THEN** exactly one extended event has its group, name, exit code, duration, and completion time

#### Scenario: Disabled base statistics also skip extended capture

- **WHEN** `LARET_STATS_DISABLED` disables `StatsCollector` for a command
- **THEN** neither base counters nor an extended event change

#### Scenario: A thrown command is still captured

- **WHEN** a recorded command throws and `StatsCollector` records exit code 1
- **THEN** its extended event carries exit code 1 and the same duration, and the exception propagates unchanged

### Requirement: Local event fields

An extended event MUST contain only the command group and name recorded by `StatsCollector`, the same non-negative duration and exit code, its UTC completion timestamp, `appId`, application version, SDK version, operating-system family and version, architecture, and runtime kind (`jvm` or `native`).

#### Scenario: Platform is recorded from the running process

- **WHEN** a native-image application records a command
- **THEN** its event reports `native`, the running OS family and version, and the process architecture

#### Scenario: Exact local duration remains available

- **WHEN** a command finishes in 37 milliseconds
- **THEN** the local event stores 37 while the outbound aggregate stores only its duration bucket

### Requirement: Prohibited event content

Events, aggregates, previews, and exports MUST NOT contain arguments, option names or values, stdout or stderr, error messages or stack traces, file paths, the working directory, environment values, a hostname, an OS username, or hardware and installation identifiers. Only the fields named in this capability may be serialized from command execution.

#### Scenario: Sensitive argument value stays out

- **WHEN** a command receives an argument or option containing a token or file path
- **THEN** the token, path, argument, option name, and option value occur in no extended event, aggregate, preview, or export

#### Scenario: Output is not telemetry

- **WHEN** a command writes arbitrary text to stdout or stderr or throws an exception with a message
- **THEN** none of that text or the exception class appears in telemetry data

### Requirement: Application command exclusions

The application MUST be able to exclude a command group or an individual recorded command from extended telemetry before an invocation. Excluded commands MUST still update `StatsCollector` and MUST produce no extended event or aggregate entry. Exclusions MUST compare the recorded group and command name and MUST apply while consent and CI opt-in are active.

#### Scenario: Excluded group keeps base counters only

- **WHEN** an application excludes group `tenant` and runs `tenant delete`
- **THEN** the base metrics count that execution while extended history and aggregates contain no such event

#### Scenario: A single command can be excluded

- **WHEN** only `file delete` is excluded
- **THEN** `file create` remains eligible for extended capture and `file delete` does not

### Requirement: Bounded local retention

By default, extended events, queued aggregates, and delivery metadata MUST be removed after 30 days and when their combined storage exceeds 50 MiB. The oldest records MUST be removed first when either bound is exceeded. Retention actions MUST leave `StatsCollector` files and counters untouched.

#### Scenario: A 30-day old event is expired

- **WHEN** local extended data contains an event older than 30 days
- **THEN** cleanup removes it while the corresponding base counters remain

#### Scenario: Storage cap removes the oldest data

- **WHEN** adding an event would exceed the configured 50 MiB default cap
- **THEN** the oldest eligible extended records are removed until the store fits, while the base statistics file is outside the calculation

### Requirement: Safe concurrent local state

Concurrent invocations and background delivery MUST NOT corrupt the extended store, expose a partially written record, or count one completed execution twice. An unreadable entry or a failed extended write MUST leave the command's stdout, stderr, exit status, and exception unchanged and MUST NOT remove unrelated valid records.

#### Scenario: Two processes finish together

- **WHEN** two CLI processes record different completed commands at the same time
- **THEN** both events are present exactly once and neither process reads a partial event from the other

#### Scenario: A damaged local record is isolated

- **WHEN** one stored record is truncated or invalid
- **THEN** the command still succeeds and later valid events remain readable

### Requirement: Closed-day aggregation

Completing a UTC day MUST make its extended events available as immutable daily aggregates. Each entry MUST partition by command group, command name, application version, SDK version, OS family and version, architecture, runtime kind, and exit code. Counts of all duration buckets MUST equal that entry's total event count. Events whose completion time falls on the current UTC day MUST remain unsent.

#### Scenario: Counts survive aggregation

- **WHEN** a closed day contains successful and failed runs of one command
- **THEN** its aggregate has matching counts for every exit code and the bucket counts sum to the day's event count

#### Scenario: The open day stays local

- **WHEN** an aggregate request is considered during the same UTC day as an event
- **THEN** that day's aggregate is not eligible for upload

### Requirement: Fixed duration buckets

Aggregate schema version 1 MUST place every non-negative local duration in exactly one inclusive upper-bound bucket: 1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000, 60000, and 300000 milliseconds, plus a final overflow bucket. Raw local durations MUST NOT leave the client.

#### Scenario: Boundary lands in the named bucket

- **WHEN** a command takes exactly 250 milliseconds
- **THEN** it increments the `<=250` bucket

#### Scenario: A long command overflows

- **WHEN** a command takes 300001 milliseconds
- **THEN** it increments only the overflow bucket

### Requirement: Anonymous outbound batches

An upload MUST contain a schema version, a random `batchId`, `appId`, application version, SDK version, UTC day, and aggregate entries. It MUST contain no installation ID, per-run ID, exact run timestamp, raw duration, network identifier, or prohibited event content. `batchId` MUST be generated for one immutable batch and reused only while retrying that batch.

#### Scenario: Inspecting the wire payload finds no linkage

- **WHEN** a batch containing several commands is ready
- **THEN** its JSON has one random batch identifier, no installation identifier, no event identifiers, and only the UTC day rather than run times

#### Scenario: A new batch gets a new identifier

- **WHEN** the client prepares aggregates for two different closed days
- **THEN** their batches have different random identifiers, and retrying either keeps that batch's identifier

### Requirement: Secure receiver connection

Uploads MUST use HTTPS. Cleartext HTTP MUST be accepted only for loopback hosts during development. TLS certificate and hostname verification MUST remain enabled, system proxies and trusted certificate authorities MUST be honored, and an HTTPS connection MUST NOT downgrade to HTTP. A redirect to another origin MUST NOT be followed; same-origin redirects MAY be followed within a bounded limit.

#### Scenario: Cross-origin redirect is refused

- **WHEN** the receiver answers the upload with a redirect to a different scheme, host, or port
- **THEN** the client sends no request to that destination and classifies the attempt without following it

#### Scenario: Loopback is the only cleartext exception

- **WHEN** the configured receiver is `http://127.0.0.1:8080/ingest` or `http://localhost:8080/ingest`
- **THEN** development upload is allowed; the same scheme on a non-loopback host is rejected before any request

### Requirement: Background closed-day delivery

After the command result has been recorded, an eligible invocation with at least one closed-day batch MUST start background delivery. The command MUST NOT wait for the network and MUST keep its output and exit status. No upload MUST start for the current UTC day. If the process exits before a request finishes, the batch MUST remain queued for a later invocation.

#### Scenario: A slow receiver does not delay the command

- **WHEN** the receiver accepts a connection but does not answer while a command is running
- **THEN** the command returns without waiting for that request

#### Scenario: Exit during delivery loses no queue entry

- **WHEN** the process exits while a queued batch has not received a successful response
- **THEN** the batch remains available for a later eligible invocation

### Requirement: Bounded retry and idempotency

Any 2xx response MUST remove the accepted batch and its delivery metadata. A network error, timeout, 408, 425, 429, or 5xx response MUST leave the same batch and `batchId` queued for a later eligible invocation. Any other non-success response MUST reject the batch permanently and remove it. The client MUST NOT retry a batch more than once per invocation and MUST NOT retry a permanently rejected batch.

#### Scenario: A temporary failure is retried once next run

- **WHEN** an upload receives 503 in one invocation and the same batch is eligible in the next invocation
- **THEN** the next attempt sends the same immutable payload and `batchId`

#### Scenario: Invalid data is not retried forever

- **WHEN** an upload receives 400 for a schema error
- **THEN** the client removes that rejected batch after recording a local diagnostic and sends nothing for it in later invocations

### Requirement: Exact payload preview

The built-in `telemetry preview` command MUST print the exact JSON body of the next eligible queued batch to stdout without contacting the receiver or changing consent. It MUST identify the destination and MUST use a body whose `batchId` is reused by the next real attempt for that batch. If no batch is eligible, it MUST print a short message and exit successfully.

#### Scenario: Preview matches the request

- **WHEN** a closed-day batch is queued and the user runs `telemetry preview`
- **THEN** the displayed JSON equals the request body later attempted for that batch, with the same `batchId`

#### Scenario: Preview is offline

- **WHEN** the receiver is unreachable while preview runs
- **THEN** preview still prints the queued body and the command exits by its own status without a network error

### Requirement: Status, export, and diagnostics

`telemetry status` MUST report consent state, scope, policy version, retained event count, queued batch count, and the latest attempt outcome without network access. `telemetry export` MUST write local extended events as JSON or CSV to stdout or a chosen file without network access. JSON MUST be versioned and use the local field names; CSV MUST preserve those columns and values without reformatting timestamps or durations.

#### Scenario: Status is informative while offline

- **WHEN** the user asks for telemetry status with no network available
- **THEN** it shows the local consent and queue state and performs no request

#### Scenario: JSON and CSV contain the same events

- **WHEN** the same local history is exported to both formats
- **THEN** both contain the same event count, completion timestamps, command names, durations, exit codes, version fields, and platform fields
