# Logging Spec Delta

## Purpose

Give every Laret application one diagnostic channel it does not have to build:
named events with fixed severities, structured records that standard log
analyzers can read, verbosity and routing controls, and trace identifiers that
join a terminal run to the systems around it — without ever touching standard
output.

## ADDED Requirements

### Requirement: A separate logging channel

Laret MUST expose one logging channel per invocation. Records MUST be written to
standard error or to a configured file and MUST NOT appear on standard output,
including when a command renders structured data or serves MCP over stdio.
Defaults MUST be target `stderr`, severity threshold `warn`, and format `text`.

#### Scenario: Structured command output stays clean

- **WHEN** a command writes JSON to stdout while logging is enabled
- **THEN** stdout contains only the command payload and every record appears on
  stderr

#### Scenario: MCP stdio is not corrupted

- **WHEN** the MCP server runs with logging enabled at any verbosity
- **THEN** stdout carries protocol messages only and no log record byte is mixed
  into it

#### Scenario: Channel disabled

- **WHEN** the target is `off`
- **THEN** no record is written anywhere and the command's exit code and stdout
  are unchanged

### Requirement: Framework event vocabulary

The framework MUST emit records through a documented, versioned event
vocabulary with stable names and MUST NOT emit free-form messages. The initial
vocabulary MUST include `invocation.start`, `invocation.finish`,
`validation.failed`, `action.error`, `signal.received`, and `shutdown.finish`.
Application events MUST use the `app.` prefix.

#### Scenario: Names are stable across releases

- **WHEN** a framework event is documented and emitted in one release
- **THEN** later releases keep the same name for the same event, and a rename
  requires a new name plus a deprecation note for the old one

#### Scenario: Application events are namespaced

- **WHEN** an application emits its own event
- **THEN** its name starts with `app.` and cannot collide with a framework event

#### Scenario: Default run is quiet

- **WHEN** an ordinary successful invocation runs at the default threshold
- **THEN** `invocation.start` and `invocation.finish` are below the threshold and
  produce no output

### Requirement: Severity levels and numbers

Records MUST use exactly the severities `trace`, `debug`, `info`, `warn`,
`error`, and `fatal`. `severity_text` MUST be the upper-case name, and
`severity_number` MUST fall in the OpenTelemetry range: trace 1–4, debug 5–8,
info 9–12, warn 13–16, error 17–20, fatal 21–24.

#### Scenario: Threshold filters by severity

- **WHEN** the threshold is `warn` and an `info` event occurs
- **THEN** no record is written, while a `warn` event at the same moment is

#### Scenario: Numbers agree with names

- **WHEN** a `warn` record is written
- **THEN** `severity_text` is `WARN` and `severity_number` is between 13 and 16

### Requirement: Structured record fields

Every structured record MUST carry `timestamp`, `severity_text`,
`severity_number`, `event_name`, `body`, `attributes`, `resource`, and `scope`.
`body` MUST be a string or a JSON object, `attributes` MUST be an object, and
`resource` MUST identify the application name, version, command path, and
process id.

#### Scenario: Minimum field set

- **WHEN** any structured record is emitted
- **THEN** every listed field is present, and a parser can read the record
  without consulting the emitting application

#### Scenario: Application context is present

- **WHEN** a record is emitted during a command invocation
- **THEN** `resource` names the application, the version, the full command path,
  and the process id

### Requirement: JSON Lines encoding

With the `json` format, each record MUST be exactly one JSON object on one line,
UTF-8 encoded, with no embedded newline, no ANSI escape sequence, and no
trailing content. A line-oriented reader MUST be able to consume the stream.

#### Scenario: One record, one line

- **WHEN** a record body contains a newline character
- **THEN** it is escaped inside the JSON string and the physical line count of
  the output grows by exactly one per record

#### Scenario: No terminal control bytes

- **WHEN** colorized output is enabled and a structured record is written
- **THEN** the record contains no ANSI escape sequence

### Requirement: Verbosity flags

`--verbose` MUST be repeatable and MUST lower the threshold once to `info`,
twice to `debug`, and three or more times to `trace`. `-q`/`--quiet` MUST raise
it to `error`, and a second occurrence MUST disable the channel. `--verbose`
together with `--quiet` MUST fail as a usage error with exit code 2 before any
command executes.

#### Scenario: Repeated verbosity

- **WHEN** the user passes `--verbose --verbose`
- **THEN** the threshold is `debug` and debug records are written

#### Scenario: Quiet silences warnings

- **WHEN** the user passes `-q` and a warn event occurs
- **THEN** no record is written

#### Scenario: Conflicting controls

- **WHEN** the user passes both `--verbose` and `--quiet`
- **THEN** the invocation fails with a usage error and exit code 2, and no
  command action or lifecycle hook runs

### Requirement: Controls accepted anywhere in the invocation

`--log-level`, `--log-format`, `--log-target`, `--log-file`, `--verbose`, and
`--quiet` MUST be accepted in any position of the invocation, removed before
dispatch, and MUST NOT change the selected group, the selected command, or
positional assignment. `-v` MUST remain the version alias and MUST NOT mean
verbosity.

#### Scenario: Control before the group

- **WHEN** the user runs `laret --log-format json --verbose file read a.txt`
- **THEN** the `file read` command runs with `a.txt` as its first positional
  argument and JSON records are enabled

#### Scenario: Control after the command

- **WHEN** the user runs `laret file read a.txt --log-target file --log-file
  out.jsonl`
- **THEN** the command selection and positional argument are identical to the
  invocation without the controls

#### Scenario: Short version flag is untouched

- **WHEN** the user runs `laret -v`
- **THEN** the version is printed as before and the verbosity threshold does not
  change

### Requirement: Effective setting precedence

Effective logging settings MUST resolve as command-line flags, then environment
(`LARET_LOG_LEVEL`, `LARET_LOG_FORMAT`, `LARET_LOG_TARGET`, `LARET_LOG_FILE`),
then configuration (`logging.level`, `logging.format`, `logging.target`,
`logging.file`), then defaults. An unknown level, format, or target MUST fail as
a usage error that names the rejected value.

#### Scenario: Flag beats environment

- **WHEN** the environment sets `LARET_LOG_LEVEL=debug` and the user passes
  `--log-level error`
- **THEN** the threshold is `error`

#### Scenario: Invalid value is rejected

- **WHEN** the user passes `--log-format xml`
- **THEN** the invocation fails with a usage error naming `xml` and exit code 2

### Requirement: Event severity is not user-assigned

User controls MUST only move the severity threshold. They MUST NOT raise or
lower the severity of an individual event, and MUST NOT relabel a warning as an
error or a debug event as informational.

#### Scenario: Verbosity does not relabel

- **WHEN** the user raises verbosity until `info` records appear
- **THEN** an event declared informational is still `INFO` with its original
  severity number

#### Scenario: Quiet does not promote

- **WHEN** the user passes `-q`
- **THEN** a warn event is suppressed rather than turned into an error record

### Requirement: Trace context ingestion

At startup Laret MUST read `TRACEPARENT` and `TRACESTATE`, accept a valid W3C
version-00 value, and ignore an invalid one with a `warn` record instead of
failing. When no valid value exists it MUST generate a non-zero 16-byte
`trace_id` and a non-zero 8-byte `span_id`.

#### Scenario: Incoming trace is adopted

- **WHEN** the environment carries a valid `traceparent`
- **THEN** every record of the invocation contains that `trace_id` and the
  span id from the incoming value

#### Scenario: Invalid trace is ignored

- **WHEN** `TRACEPARENT` is malformed or contains an all-zero identifier
- **THEN** the invocation continues, a warn record reports the rejection, and a
  freshly generated trace is used

### Requirement: Trace propagation to child processes

Laret MUST propagate its trace to every child process it starts — pipe stages,
plugin execution, and spawned commands — preserving `trace_id`, issuing a new
parent id per child, and setting `TRACEPARENT`/`TRACESTATE` in the child
environment. Commands MUST be able to read the identifiers without writing them.

#### Scenario: Pipe stages share a trace

- **WHEN** a pipeline runs two stages
- **THEN** records from both stages share one `trace_id` and differ in
  `span_id`

#### Scenario: Child environment carries the trace

- **WHEN** a command spawns a child process
- **THEN** the child environment contains a `TRACEPARENT` with the same
  `trace_id` and a different parent id

### Requirement: File target and retention

With target `file` records MUST be appended as complete lines. The file MUST
rotate when it would exceed `max-size` (`10MB` default), keep at most
`max-history` rotations (10 default), and delete the oldest first. An unwritable
path MUST produce one warning on stderr, fall back to stderr, and leave the exit
code unchanged.

#### Scenario: Rotation keeps history bounded

- **WHEN** the file would exceed `max-size`
- **THEN** the current file is rotated to the next suffix and the count of
  retained rotations never exceeds `max-history`

#### Scenario: Unwritable path

- **WHEN** the configured file path is not writable
- **THEN** one warning is written to stderr, records continue on stderr, and the
  command's exit code does not change

#### Scenario: Complete lines only

- **WHEN** the process terminates while writing
- **THEN** the file contains no partially written record line

### Requirement: Sensitive values

The framework MUST NOT log option or argument values unless an event carries
them explicitly as attributes. A value declared sensitive MUST be replaced by a
fixed marker wherever it appears, including inside nested objects. Trace
identifiers MUST NOT be treated as sensitive.

#### Scenario: Undeclared values stay out

- **WHEN** a command receives options and arguments and emits no attributes
- **THEN** no option or argument value appears in any record

#### Scenario: Sensitive value is redacted

- **WHEN** an event carries a value declared sensitive
- **THEN** the record contains the fixed marker instead of the value, including
  when the value sits inside a nested object

### Requirement: Behavior neutrality and backpressure

Logging MUST NOT change exit codes, stdout bytes, command selection, positional
assignment, validation order, or middleware order. Each record MUST be written
atomically, and records from parallel dispatch MUST identify their task. When the
channel cannot keep up, Laret MAY drop records, MUST count them, and MUST NOT
block or fail the command.

#### Scenario: Parallel records do not interleave

- **WHEN** several dispatched tasks log concurrently
- **THEN** each line is a complete JSON object and carries the task identity

#### Scenario: Slow file does not fail the command

- **WHEN** the file target cannot keep up
- **THEN** the command still exits with its normal code and the number of dropped
  records is reported once at exit

### Requirement: Deterministic capture

A test MUST be able to install an in-memory target, supply fixed identifiers and
timestamps, and read the structured records without touching the standard
streams.

#### Scenario: Identical records across runs

- **WHEN** the same invocation runs twice with fixed identifiers and timestamps
- **THEN** both capture the same record sequence

#### Scenario: Capture does not leak

- **WHEN** an in-memory target is installed
- **THEN** nothing is written to stderr or stdout and the target is the only
  consumer
