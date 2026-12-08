# Built-in Logging Integration

## Why

Laret has a logging configuration block, an empty `LogManager`, and a dormant
`logback.xml`, but no logging. Applications cannot write a diagnostic message
that the framework can level, format, route, or correlate; each one re-invents
`println` and cannot be turned off. The configuration keys `logging.*` are
parsed and validated, then ignored. Structured output does not exist, so a
pipeline cannot tell which process and which invocation produced a line, and an
MCP server has nowhere to write diagnostics without corrupting its protocol on
stdout.

## What Changes

- Add a logging channel: named, versioned framework events plus application
  events, written to stderr or a file, never to stdout, with six severities.
- Add verbosity controls: repeatable `--verbose`, `-q`/`--quiet`,
  `--log-level`, `--log-format`, `--log-target`, `--log-file`, accepted anywhere
  in the invocation and resolved against environment, configuration, defaults.
- Emit structured JSON Lines records whose field set and severity numbering
  follow the OpenTelemetry logs data model, so existing collectors and analyzers
  read them without a laret-specific adapter.
- Read and propagate W3C Trace Context: accept `TRACEPARENT`/`TRACESTATE` from
  the environment, generate identifiers when absent, pass the trace to child
  processes, and stamp every record with `trace_id`/`span_id`.
- Add file retention: size-based rotation with a bounded history, plus fallback
  to stderr when the path is unwritable.
- Keep option and argument values out of records unless an event carries them
  explicitly; redact values declared sensitive.

## Capabilities

### New Capabilities

- `logging`: one channel per invocation, framework event vocabulary, severity
  levels, structured record schema, verbosity and routing controls, trace
  context, retention, redaction, and behavior neutrality.

### Modified Capabilities

- `configuration`: the `logging` block gains target and format semantics, and
  `output.verbose` is deprecated in favor of the verbosity controls. No other
  configuration behavior changes.

## Impact

Applications gain a diagnostic channel they do not have to build, and CLI
output becomes joinable with the services it is invoked from: the same
`trace_id` links a terminal run, a CI job, and downstream requests. Standard
output remains byte-identical, so structured command output and MCP stdio keep
working. No network client, no aggregation backend, and no new runtime
dependency are added; the JSON writer is hand-rolled to keep the native image
lean.

This change defines behavior only. `LogManager`, `logback.xml`, the demo
logging plugin and middleware, and the existing `logging.*` handling are
replaced or removed during implementation, with `output.verbose` kept as a
deprecated alias for one release.

Out of scope: remote log shipping, an OpenTelemetry SDK dependency, metrics and
spans export, log sampling policy, aggregation servers, and any change to
command behavior, exit codes, or output formats.
