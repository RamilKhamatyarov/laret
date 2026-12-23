# Usage Telemetry Dashboard Spec Delta

## Purpose

Defines the read-only terminal dashboard that turns the current scope's local
extended events into usage, reliability, and latency reports without a browser,
server, or network connection.

## ADDED Requirements

### Requirement: Local-only terminal dashboard

`telemetry dashboard` MUST open a read-only interactive terminal view backed only by the current OS user's extended events for the current application scope. It MUST NOT make network requests, modify consent, enqueue uploads, or include data from another application, OS user, receiver, or an imported file. A non-interactive invocation MUST print a diagnostic and MUST NOT enter a UI loop.

#### Scenario: Dashboard runs offline

- **WHEN** the receiver is unreachable and the user opens `telemetry dashboard` in an interactive terminal
- **THEN** the dashboard opens, reads local history, and performs no request

#### Scenario: Another application's history is outside the view

- **WHEN** two consented applications on the same OS account have events
- **THEN** the dashboard for one application shows only that application scope's events

### Requirement: Disabled and empty states

Before consent, the dashboard MUST state that extended telemetry is off and MUST show no metrics. With consent but no retained events, it MUST state that no extended events have been recorded. In either state it MUST NOT prompt for consent, invent zero-valued reports, or present base `StatsCollector` counters as extended events.

#### Scenario: Unconsented scope has no report

- **WHEN** `StatsCollector` has recorded commands but extended consent is absent
- **THEN** `telemetry dashboard` reports that extended telemetry is off and displays no command table or chart

#### Scenario: Consented scope has no events yet

- **WHEN** consent exists and the local event store is empty
- **THEN** the dashboard shows an explicit empty state without dividing by zero or showing placeholder percentages

### Requirement: Overview and per-command metrics

For the selected filters, the overview MUST show total events, successful events (exit code 0), failed events, and success rate. The per-command table MUST show each command's event count, error count, p50 duration, p95 duration, and maximum duration in milliseconds. Success rate MUST be successful events divided by total events, rounded for display without changing stored counts.

#### Scenario: Mixed outcomes are summarized correctly

- **WHEN** a filtered scope contains nine exit-code-0 events and one exit-code-7 event
- **THEN** it reports 10 events, 9 successful, 1 failed, and 90 percent success

#### Scenario: Every table row comes from retained events

- **WHEN** a command has three retained events in the selected period
- **THEN** its row reports a count of three and the error count matches its non-zero exit codes

### Requirement: Exact local percentiles

The p50 and p95 displayed for a command MUST be computed from its raw local event durations using the nearest-rank method: sort the retained values, take the one-based rank ceiling(percentile times count), and report that value in milliseconds. Maximum MUST be the largest retained value. Permanently rejected or queued aggregates MUST NOT substitute for the local events.

#### Scenario: Median of three values

- **WHEN** a command's filtered durations are 10, 20, and 30 milliseconds
- **THEN** its displayed p50 is 20 and its p95 is 30

#### Scenario: Percentile uses retained runs

- **WHEN** a command has 20 filtered events and their sorted durations end at 80 and 100 milliseconds
- **THEN** p95 is the nineteenth value, 80, and maximum is 100

### Requirement: Daily trend

The dashboard MUST show an event-count trend grouped by UTC date for the selected period and filters. Days with no events inside the selected range MUST appear as zero so gaps do not look like missing data. The trend MUST count all outcomes and MUST NOT present upload success as command success.

#### Scenario: An idle day remains visible

- **WHEN** the selected period includes a UTC day with no events between two active days
- **THEN** the trend includes that day with count zero

### Requirement: Period, version, and OS filters

The dashboard MUST let the user choose a period, one or more application versions, and one or more operating-system families from the locally retained values. Changing a filter MUST update the overview, per-command table, and daily trend together. Period boundaries MUST use UTC, and the available range MUST NOT include data older than the local retention window.

#### Scenario: Filtering by version excludes other versions

- **WHEN** the user selects application version 2.0.0 and events exist for 1.9.0 and 2.0.0
- **THEN** all three panels include only 2.0.0 events and the choices still come from local history

#### Scenario: Filtering by OS narrows every panel

- **WHEN** the user selects one OS family
- **THEN** totals, command rows, percentiles, and daily counts are recomputed from that family's events only
