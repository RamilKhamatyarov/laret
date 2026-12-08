# Tasks

All tasks are open. Behavior is fixed by the delta spec; the implementation is
free to choose its internal shapes, but no task is complete on declaration
alone.

## 1. Channel and vocabulary

- [ ] 1.1 Replace the empty `LogManager` with a channel that writes to stderr,
  a file, or nowhere, and make the demo middleware and plugin emit through it;
  verify the demo's `println` diagnostics disappear and stdout is unchanged.
- [ ] 1.2 Implement the framework event vocabulary with fixed names and fixed
  severities, plus the `app.` namespace for application events; verify every
  name is documented, an application cannot collide with a framework name, and
  a default run emits nothing.
- [ ] 1.3 Implement the six severities with the OpenTelemetry numeric ranges and
  threshold filtering; verify a `warn` threshold hides `info`, keeps `warn`, and
  that the recorded `severity_text` and `severity_number` agree.

## 2. Controls and precedence

- [ ] 2.1 Implement `--verbose` (repeatable), `-q`/`--quiet`, and reject the
  combination with a usage error before any hook or action runs; verify one, two
  and three repetitions, one and two quiet occurrences, and exit code 2 for the
  conflict.
- [ ] 2.2 Accept `--log-level`, `--log-format`, `--log-target` and `--log-file`
  anywhere in the invocation and strip them before dispatch; verify selection,
  positional assignment, colon shorthand and `--` handling are unchanged, and
  that `-v` still prints the version.
- [ ] 2.3 Resolve settings across flags, environment, configuration and
  defaults, and reject unknown level, format, or target with a usage error that
  names the value; verify each layer wins over the next and that the error
  message contains the rejected value.
- [ ] 2.4 Keep event severity independent of user controls; verify verbosity
  does not relabel records and `--quiet` suppresses rather than promotes.
- [ ] 2.5 A command that declares its own `--verbose` keeps its local meaning;
  verify the demo `locale --verbose` behavior is unchanged.

## 3. Structured output

- [ ] 3.1 Emit JSON Lines records with the full field set, a JSON body and
  attributes, a resource naming application, version, command path and process
  id, and a scope with the schema version; verify parsing with a line-oriented
  reader and the presence of every required field.
- [ ] 3.2 Escape newlines, quotes and non-UTF-8 input, and strip ANSI escapes
  from records; verify one physical line per record, colorized runs included,
  and that a body containing a newline does not break the stream.
- [ ] 3.3 Implement the `text` format for interactive use without claiming
  machine readability; verify it never appears on stdout and that switching
  formats does not change exit codes.

## 4. Trace context

- [ ] 4.1 Parse and validate `TRACEPARENT`/`TRACESTATE`, adopt a valid
  version-00 value, ignore an invalid one with a warning, and generate
  non-zero identifiers otherwise; verify malformed, all-zero, wrong-version and
  absent values, and that the run never fails on trace input.
- [ ] 4.2 Stamp every record with the trace identifiers and expose them read-only
  to commands; verify records from one invocation share `trace_id` and differ in
  `span_id`.
- [ ] 4.3 Propagate the trace to pipe stages, plugin processes and spawned
  children through the environment with a new parent id; verify a two-stage pipe
  shares one `trace_id` and that a child sees a well-formed `TRACEPARENT`.

## 5. Retention, redaction and load

- [ ] 5.1 Implement file append, size-based rotation, bounded history and
  complete-line writes; verify rotation names, the history cap, no partial lines
  after termination, and that an unwritable path warns once and falls back
  without changing the exit code.
- [ ] 5.2 Keep option and argument values out of records, and redact values
  declared sensitive, including nested ones; verify a command that emits no
  attributes leaks nothing and that a nested sensitive value is replaced by the
  marker.
- [ ] 5.3 Write records atomically, identify the task in records from parallel
  dispatch, drop records instead of blocking under backpressure, and report the
  drop count once at exit; verify concurrent runs produce complete lines and
  that a slow target does not change exit codes.

## 6. Compatibility and removal of the old surface

- [ ] 6.1 Map the existing `logging.level` and `logging.file` keys, add
  `logging.format` and `logging.target`, keep `output.verbose` working as a
  deprecated alias for one release, and delete `logback.xml`; verify existing
  configuration files keep loading and validating.
- [ ] 6.2 Document the vocabulary, field mapping, flag precedence, precedence
  order, rotation and redaction in the specification set and README; verify no
  stale claim that logging is absent or that `logback` is used.
- [ ] 6.3 Show the controls in help and complete their values in shell
  completion; verify a flag listed in help is also completed and that an unknown
  value fails the same way from the flag and from configuration.

## 7. Verification

- [ ] 7.1 Add deterministic tests over an in-memory target with fixed
  identifiers and timestamps, covering every delta scenario, and verify the same
  invocation yields the same record sequence twice.
- [ ] 7.2 Run the full test suite, ktlint, PMD and the native smoke path; verify
  no new runtime dependency, no reflection metadata requirement for the JSON
  writer, and unchanged native startup within the existing floor.
- [ ] 7.3 Record the native image size and startup before and after the change
  and reject any regression that the lean-core decision would forbid; verify the
  numbers come from a measured run, not an estimate.
