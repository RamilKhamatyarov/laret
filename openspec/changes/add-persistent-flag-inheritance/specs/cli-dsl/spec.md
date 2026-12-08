## ADDED Requirements

### Requirement: Group-scoped option declarations

An option MAY be declared at group scope or at application root scope instead of
on a single command. A group-scoped option MUST be accepted by every command
beneath that declaration and MUST be readable by the executing command through
the same readers that serve command-declared options. A command-level declaration
of the same long or short name MUST take precedence over the inherited one.

#### Scenario: One declaration serves siblings

- **WHEN** a group declares an option once and two different commands of that
  group are invoked with it
- **THEN** both invocations parse the value and each command reads it without
  declaring the option itself

#### Scenario: Command declaration overrides inherited one

- **WHEN** a descendant command declares an option with the same name as an
  inherited option
- **THEN** the descendant's type, default, validation rules and value resolution
  govern that invocation

#### Scenario: Missing value on an inherited option

- **WHEN** an inherited option that requires a value is supplied without one
- **THEN** the invocation fails with the existing missing-value diagnostic and
  exit code, and the action does not run

#### Scenario: Contradictory declarations

- **WHEN** two visible declarations of one option name that reach the same
  command disagree in whether they take a value or in value type
- **THEN** the application fails to start with a declaration error naming both
  scopes, instead of choosing one at parse time

### Requirement: Opt-in inheritance

Inheritance MUST be opt-in per declaration. Opting into inheritance MUST NOT
enable or change the configuration-fallback behavior of the same option, and
enabling the configuration fallback MUST NOT make an option inherited.

#### Scenario: Configuration fallback stays local

- **WHEN** an option is declared on one command with the configuration fallback
  enabled
- **THEN** no other command gains that option and no other command reads its
  configured value

#### Scenario: Inherited option reads configuration only when it declares a key

- **WHEN** an inherited option declares no configuration key
- **THEN** its value comes from the command line or its declared default, and no
  configuration entry applies to it
