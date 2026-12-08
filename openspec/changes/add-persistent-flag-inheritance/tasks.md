# Tasks

All tasks are open. Behavior is fixed by the delta specs; internal design and
sequencing remain open during implementation.

## 1. Declaration and inheritance

- [ ] 1.1 Make a group-scoped or root-scoped option declaration reach every
  descendant command and be readable by its action; verify two sibling commands,
  a declaration inherited two levels deep, and unchanged behavior for commands
  that declare nothing.
- [ ] 1.2 Make a command-level declaration override the inherited one; verify
  type, default, validation rules and value resolution for the overriding
  command.
- [ ] 1.3 Reject contradictory visible declarations of one option name at
  startup with an error naming both scopes; verify the conflict never resolves
  silently at parse time.
- [ ] 1.4 Keep inheritance and configuration fallback as separate opt-ins with
  separate names; verify neither enables the other in the DSL, in help text or
  in error messages.

## 2. Invocation grammar

- [ ] 2.1 Accept inherited options before the group, between the group and the
  command, and after the command, in both `--name value` and `--name=value`
  form; verify positional arguments, duplicate options, the `--` separator and
  values that equal a group or command name.
- [ ] 2.2 Keep unknown-flag warnings, typo suggestions and exit codes unchanged;
  verify an inherited option used outside its scope still warns and lets the
  command run.

## 3. Visible surfaces

- [ ] 3.1 Mark inherited options as inherited in help, man pages, generated
  documentation, schema export, MCP tool descriptions and shell completion;
  verify a command that declares nothing itself still lists them.
- [ ] 3.2 Update specification text and README statements that describe the
  grammar and option declaration; verify no stale claim remains that a flag is
  command-local.

## 4. Verification

- [ ] 4.1 Run the full test suite, ktlint, PMD and the native smoke path; verify
  an application that declares no inherited option behaves exactly as before.
- [ ] 4.2 Check every delta scenario against a test or recorded run; verify
  acceptance does not rest on parsing alone while help or completion still hide
  the option.
