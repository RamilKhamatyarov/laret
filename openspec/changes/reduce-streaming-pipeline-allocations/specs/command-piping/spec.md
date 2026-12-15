# Command piping delta

## ADDED Requirements

### Requirement: Bounded reusable streaming storage

Each streaming connection SHALL queue at most the configured chunk count times the chunk size in bytes. Its transport and encoder SHALL reuse payload buffers so that total buffer allocations are bounded by capacity plus fixed working storage, independent of stream length. This bound excludes caller input and final sink storage.

#### Scenario: A single large write meets a paused reader

- **WHEN** a producer submits one byte array larger than the queue budget while the downstream reader is paused
- **THEN** the queued bytes never exceed the budget, the write cannot finish while the input exceeds the remaining capacity and the reader remains paused, and on resumption the reader receives the complete input in order.

#### Scenario: Long stream reuses capacity

- **WHEN** two equal-capacity pipelines carry the same repeated records, one long enough to fill the pipe many more times than the other
- **THEN** both stay within the same capacity-derived upper bound on the number and size of framework-owned payload buffers, including partially consumed buffers; increasing the record count does not increase that bound.

#### Scenario: Producer reuses its own byte array

- **WHEN** a write returns and the producer overwrites the submitted array before the consumer finishes reading
- **THEN** the consumer receives the bytes submitted at write time, including through short reads that span chunk boundaries.

### Requirement: Streaming byte order and termination under backpressure

Streaming execution SHALL preserve the byte sequence of text, newline and raw byte writes when the transport splits or reuses storage. A flush SHALL forward pending complete text without requiring the producer to exit. Normal completion SHALL deliver the final partial chunk before end-of-stream. Closing the reader early SHALL release a producer waiting for capacity without requiring the consumer to drain abandoned output.

#### Scenario: Mixed writes across encoding boundaries

- **WHEN** a stage splits a supplementary Unicode character across two text calls at an internal batch boundary, writes a raw byte sequence, then emits a final short line
- **THEN** the reader receives the original character encoded once as UTF-8, the exact raw bytes and the line with the platform newline, in that order, with no truncation or duplication.

#### Scenario: Explicit flush and normal completion

- **WHEN** a stage flushes a short message and waits for the downstream reader to acknowledge it before writing a final partial chunk and exiting
- **THEN** the reader can acknowledge the first message before stage exit and reads the final bytes before observing end-of-stream.

#### Scenario: Downstream abandons a full pipe

- **WHEN** a downstream stage consumes a prefix and exits with a nonzero status while a producer is waiting for capacity
- **THEN** the abandoned connection releases the producer, both stages can finish, the pipeline reports the existing failed-stage position and status, and the original process streams are restored.
