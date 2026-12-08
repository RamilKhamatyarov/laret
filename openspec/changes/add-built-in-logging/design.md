# Design

## Context

Three artifacts already exist and none of them work: `LogManager` has two empty
methods, `logback.xml` sits in resources with no Logback on the classpath, and
the `logging` configuration block is parsed, validated, and exposed through
`getLoggingConfig()` without any consumer. The demo application logs through
`System.err.println` in a middleware and a plugin, which cannot be levelled,
formatted, routed, or turned off. `output.verbose` is stored and never read.

The proposal fixes that mismatch between declaration and behavior. The specs
define observable behavior; this document records the decisions behind it and
what was rejected.

## Goals

Make diagnostics addressable by the framework rather than by each application,
make records consumable without a parser, and join a CLI invocation to the trace
it belongs to. Preserve stdout, exit codes, and existing configuration
precedence.

## Non-Goals

Remote shipping, an OpenTelemetry SDK, metrics, span export, sampling policy,
and aggregation. The channel produces a local file or stderr stream; everything
past that belongs to the operator's agent.

## Decisions

### D1: JSON Lines aligned to the OpenTelemetry logs data model

Field names, severity numbering, and the event concept follow the stable
[logs data model](https://opentelemetry.io/docs/specs/otel/logs/data-model/):
`timestamp`, `observed_timestamp`, `severity_text`, `severity_number`,
`event_name`, `body`, `attributes`, `resource`, `scope`, and the trace fields.
A laret-specific JSON shape would force every consumer to write an adapter, and
the parsing literature is unambiguous that reconstruction from text is the
expensive, error-prone step
([Tools and Benchmarks for Automated Log Parsing](https://arxiv.org/abs/1811.03509)).

The model is mapped, not re-exported: `resource` holds application name,
version, command path and process id; `scope` holds the emitting component and
its schema version.

### D2: Standard error by default, stdout never

Standard output is the data channel: JSON payloads, MCP stdio frames, piped
content. Mixing diagnostics into it breaks every downstream consumer, so the
channel cannot write there even when the user asks for JSON records. The default
target is stderr because a developer running a command has no file configured;
the default threshold is `warn` so a successful run stays silent, which is what
command-line users expect.

### D3: Verbosity flags are long-form by necessity

`-v` is the version alias in the dispatch specification, honored only as the
first token today. Reusing it for verbosity would make `laret -v` depend on
position, so `--verbose` is repeatable and `-q`/`--quiet` is the opposite
control. Conflict is a usage error rather than a last-one-wins resolution,
because silently ignoring half of what the user typed is worse than refusing.

A command that declares its own `--verbose` keeps its local declaration; the
demo `locale` command does exactly that today, and the change does not break it.

### D4: Settings are removed before dispatch

`--log-level`, `--log-format`, `--log-target`, and `--log-file` are handled the
way `--config` and `--profile` already are: stripped from anywhere in the
invocation before `group command` selection. This keeps the change independent
of group-scoped option inheritance and, more importantly, guarantees that the
position of a control cannot change which command runs.

### D5: W3C Trace Context instead of a private correlation id

`traceparent` is a fixed-length, fast-to-parse format designed so traces survive
vendor and process boundaries
([W3C Trace Context](https://www.w3.org/TR/trace-context/)). A private `run_id`
would work inside one binary and break the moment a CLI runs in CI next to
instrumented services. The environment is the only propagation channel a CLI
reliably has: no HTTP headers exist between a shell and its children.

`tracestate` is forwarded verbatim and never interpreted. Invalid input is
ignored with a warning rather than failing the run: the trace is observability
metadata, not a precondition.

### D6: Fixed event vocabulary owned by the framework

Research on open-source logging shows density and level choices are
inconsistent even inside a single project
([How Is Logging Practice Implemented in OSS?](https://ieeexplore.ieee.org/document/8587302)).
A framework that lets applications invent messages inherits that inconsistency.
The framework therefore owns a small vocabulary, assigns each event its severity
once, and lets controls move only the threshold. Applications extend the
vocabulary under `app.` and cannot collide with it.

### D7: No logging dependency

Logback plus SLF4J would add roughly a megabyte of classes, reflection metadata,
and configuration surface to a native image, and the lean-core decision in this
project already rejects that trade. A JSON writer over `PrintStream` and a
`Writer` is a few hundred lines and produces the exact field set above. The
`logback.xml` resource is deleted with the dependency question; nothing depends
on it today.

### D8: Rotation is built in

A CLI runs on developer machines and CI runners where `logrotate` does not
exist, and a `jsonl` file that grows without a bound is a defect. Size-based
rotation with a bounded history reuses the existing `max-size` and
`max-history` keys, which are currently inert. Compression and external
rotation stay out of scope.

### D9: Redaction by declaration, not by pattern

Scanning bodies for strings that look like secrets produces false positives and
false negatives, and costs time on every record. The framework never logs
option or argument values on its own, and a value declared sensitive is replaced
wherever an event carries it. This is narrow but predictable; a regular
expression pass can be added later if evidence demands it.

### D10: Backpressure drops, it does not block

A log write must never deadlock a command or change its latency profile when a
slow disk fills. The channel keeps a bounded buffer, drops records when it is
full, counts drops, and reports the count once at exit. Dropping is visible,
so a lost line is not mistaken for an event that never happened.

### D11: Event severity is data, not configuration

Allowing `--log-level error` to rewrite event severities would make the stream
inconsistent across runs and defeat downstream grouping. Severity is a property
of the event definition; the threshold selects which definitions are visible.

## Rejected alternatives

- **Logback/SLF4J facade with an appender.** Adds a dependency, a second
  configuration language, and reflection metadata for a native image, to obtain
  a file-and-stderr channel the framework can own directly.
- **Text-only logging with a `--log-format json` afterthought.** Text must be
  parsed and the parsers disagree; structure belongs at emission.
- **A private `run_id` in place of trace context.** Simpler, and interoperable
  with nothing outside the process tree.
- **Logging to stdout in JSON mode.** Breaks `jq`, pipelines, and MCP.
- **Sampling by default.** Premature: volume is not measured yet, and dropped
  records at the source cannot be recovered by an agent later.
- **`-v` for verbosity.** Collides with the version alias and makes behavior
  position-dependent.

## Risks / Trade-offs

- Native image size grows with the vocabulary and the JSON writer; the lean-core
  gate must be checked after the first implementation, not assumed.
- `output.verbose` and the `logging.*` keys change meaning. Deprecating
  `output.verbose` for one release keeps existing configuration working; the
  `logging.level` validation already accepts the new names.
- Verbose output on a TTY interacts with progress bars and JLine redraws;
  records must go through a writer that does not assume exclusive terminal
  ownership.
- Trace propagation into plugin processes changes their environment. A plugin
  that ignores `TRACEPARENT` is unaffected; a plugin that reads it benefits.
- Rotation renames files while another process may write; concurrent laret
  invocations sharing one file remain an operator problem, documented rather
  than solved by locking.

## Migration Plan

1. Replace the `LogManager` stub with the channel and its targets.
2. Add the records, the vocabulary, and the JSON encoder with deterministic
   tests.
3. Add flags and precedence, extending the existing global-option handling.
4. Add trace ingestion and propagation, including the pipe and plugin paths.
5. Wire file rotation, redaction, and backpressure accounting.
6. Remove the demo `println` middleware and plugin logging, delete
   `logback.xml`, map the legacy configuration keys, and document the channel.

## Open Questions

The exact buffered-writer strategy for a TTY that also draws progress is not
settled; it influences record ordering, not the schema. Whether the threshold
should be per component (for example quieting `watch` internals) is left to
implementation evidence. Both can change without altering the requirements.
