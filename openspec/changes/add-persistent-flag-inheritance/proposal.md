# Persistent Flags Across Commands

## Why

A flag that belongs to a whole command family — output format, verbosity, target
environment — has to be declared again on every command and repeated on every
invocation. Laret accepts an option only for the command that declares it, so
`laret --format json file read` fails as an unknown group and
`laret file --format json read` fails as an unknown command. Copies of the same
declaration drift as well: a default diverges, a short name diverges, and one
command rejects a flag its sibling accepts.

## What Changes

- Let an option be declared once on a group or on the application root and be
  accepted by every command beneath that declaration, wherever the flag appears
  in the invocation: before the group, between the group and its command, or
  after the command.
- Resolve an inherited option with the same precedence as a command-declared
  one, and let a command's own declaration override the inherited one.
- Show inherited options in help, shell completion, man pages, generated
  documentation, schema export and MCP tool descriptions, marked as inherited.
- Treat two visible declarations of one option name with incompatible type or
  arity as a startup error instead of resolving the conflict silently.
- Keep the inheritance contract and the existing configuration-fallback option
  contract under distinct names; the DSL already spells the second one
  `persistent`, so the user-facing term "persistent flag" must not be reused for
  a different behavior.

## Capabilities

### New Capabilities

None. Both behaviors extend existing capabilities.

### Modified Capabilities

- `cli-dsl`: options may be declared at group scope and inherited by descendant
  commands.
- `command-dispatch`: the invocation grammar accepts inherited options in any
  position.

## Impact

Result: one declaration covers a command family, flag position stops deciding
whether an invocation works, and help stops presenting an application-wide flag
as if it were local. The public DSL grows additively; applications that declare
nothing behave exactly as before; configuration fallback, exit codes, validation
ordering and middleware stay untouched. Help, man pages, generated docs, schema
export, MCP tools and completion scripts are part of the result, not follow-up
work — a flag that only parses but is invisible in help is an incomplete change.

Invocations that fail today start to succeed; nothing that works today may
change. No runtime dependency is added.

Out of scope: positional argument inheritance, making a group invocable without
a command, inheritance between unrelated branches, environment-variable naming
changes, and inheritance of middleware or lifecycle hooks.
