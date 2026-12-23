# Usage Telemetry Consent Spec Delta

## Purpose

Defines when Laret may extend local command history and send daily usage
aggregates: explicit application-presented consent, its scope and validity, and
how users withdraw it.

## ADDED Requirements

### Requirement: Explicit application-granted opt-in

Extended history and network transfer MUST be disabled until the application grants consent through the public API, after presenting the current consent notice to the user. Installing the SDK, configuring a receiver, calling an ordinary command, or reusing another application's grant MUST NOT enable either behavior.

#### Scenario: Fresh profile is off

- **WHEN** an application runs for the first time with a receiver configured
- **THEN** its command output and exit status are unchanged, no extended event is stored, and no request is sent

#### Scenario: A grant enables both activities

- **WHEN** the application records an explicit grant for its scope
- **THEN** later completed commands may enter extended local history and closed-day aggregates may be uploaded for that scope

### Requirement: Consent scope

A grant MUST apply to one operating-system user, one `appId`, one canonical receiver URL, and the current policy version. Changing any of those values MUST leave the new scope unconsented until the application obtains an explicit grant for it.

#### Scenario: Another application is independent

- **WHEN** application A has a grant and application B uses the same receiver
- **THEN** application B remains unconsented and its extended events do not enter application A's history

#### Scenario: A new receiver is independent

- **WHEN** the application changes the receiver URL for an existing `appId`
- **THEN** collection and upload for the new URL remain disabled until a new grant is recorded

### Requirement: Versioned consent policy

The notice available before a grant MUST identify the receiver, purpose, fields, local retention, receiver retention, and effect of withdrawal. Adding fields, categories, or purposes, or changing the receiver, MUST change the policy version. A prior grant MUST then authorize no new extended collection or upload until renewed for the new version.

#### Scenario: Added field requires renewal

- **WHEN** an update adds a new collected field and the policy version increases
- **THEN** the stored grant no longer activates collection or upload and the application must obtain a new opt-in

#### Scenario: Unchanged policy keeps consent

- **WHEN** the application updates without changing any collected field, category, purpose, receiver, or policy version
- **THEN** the existing grant remains valid for the same scope

### Requirement: Base statistics stay independent

`StatsCollector` recording, `stats.json`, environment controls, rendering, reset rules, and counters MUST remain governed by `stats-metrics`. Extended telemetry MUST observe completed-command results that `StatsCollector` already records without changing them. Consent actions and telemetry deletion MUST leave base counters intact, and `stats` commands MUST NOT clear extended history or its queue.

#### Scenario: Revocation leaves the counters

- **WHEN** a user withdraws consent after successful and failed commands
- **THEN** `stats show` still reports those base counts and its output format is unchanged

#### Scenario: Resetting base statistics leaves telemetry

- **WHEN** `stats reset` runs while an extended history and unsent queue exist
- **THEN** base counters are cleared as before while the extended history and queue remain

### Requirement: Application owns the consent experience

The SDK MUST NOT display a consent prompt or wait for consent during status, help, first-run, update, or built-in management commands. The embedding application controls when and how the notice is presented and is the only caller that can grant consent. Built-in commands MAY report status, preview data, export, delete, withdraw consent, or open the dashboard.

#### Scenario: The first run asks nothing

- **WHEN** an unconsented application runs an ordinary command or `telemetry status`
- **THEN** the SDK does not prompt, does not read input for consent, and reports that extended telemetry is not granted

#### Scenario: Configuration is not consent

- **WHEN** the application configures `appId` and a receiver but never calls the grant operation
- **THEN** status remains unconsented and neither extended storage nor upload starts

### Requirement: Withdrawal removes extended local data

Withdrawal MUST stop new extended records and new upload attempts, and remove extended history, queued batches, and retry metadata before the call returns. A request already in flight MAY finish, and an aggregate already accepted by a receiver expires only under that receiver's retention. Withdrawal MUST NOT modify base `StatsCollector` data.

#### Scenario: Withdrawal clears the pipeline

- **WHEN** consent is withdrawn after extended events and pending batches exist
- **THEN** extended history and queue are gone, later commands add no extended records, and base counters remain

#### Scenario: In-flight delivery cannot be recalled

- **WHEN** withdrawal happens while a request is already being transmitted
- **THEN** the receiver may finish accepting that batch, but it remains subject to receiver retention and no new request starts for the withdrawn scope

### Requirement: Local deletion revokes access

The built-in delete operation MUST remove extended history, unsent batches, and retry metadata for the current scope, and MUST withdraw its grant so collection does not resume until the application obtains a new opt-in. It MUST leave base `StatsCollector` data untouched and need no receiver request.

#### Scenario: Delete does not immediately restart

- **WHEN** a user runs the local delete operation and later commands run without another application grant
- **THEN** no extended history is recreated and no upload is attempted

### Requirement: CI and non-interactive environments

When `CI` is truthy (`1`, `true`, `yes`, or `on`, after trimming and ignoring case) or no interactive console exists, saved grants MUST be ignored for automatic extended collection and upload. Setting `LARET_TELEMETRY_CI_OPT_IN` to one of those truthy values MUST opt in that run only in such an environment; it MUST NOT change stored consent.

#### Scenario: Saved opt-in does not follow into CI

- **WHEN** a granted scope runs in CI without `LARET_TELEMETRY_CI_OPT_IN`
- **THEN** no extended event is stored and no upload starts

#### Scenario: Explicit CI opt-in lasts one run

- **WHEN** CI runs with a truthy `LARET_TELEMETRY_CI_OPT_IN` for a configured scope
- **THEN** that run may collect and upload without a saved grant, and a later run without the variable is off again

### Requirement: Consent state fails closed

If consent state is unreadable, corrupt, or cannot be written, its scope MUST be treated as unconsented. A failed grant MUST NOT enable collection. The diagnostic MUST be available to the application or status command without changing the executed command's stdout, stderr, exit status, or exception.

#### Scenario: Corrupt state is not permission

- **WHEN** the stored consent file cannot be parsed
- **THEN** extended collection and upload remain disabled and status reports unconsented state with a diagnostic

#### Scenario: Unwritable consent does not break the command

- **WHEN** the application tries to grant consent but its state cannot be persisted
- **THEN** the grant fails, no upload starts, and the command's own result is unaffected
