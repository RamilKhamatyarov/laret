## ADDED Requirements

### Requirement: Inherited option positions

An inherited option MUST be accepted in the same positions as a command-declared
option, including before the group name and between the group name and the
command name, in both `--name value` and `--name=value` form. Removing an
inherited option from the token stream MUST NOT change which group or command is
selected, and MUST NOT change positional argument assignment.

#### Scenario: Option before the group

- **WHEN** the user runs `laret --format json file read`
- **THEN** the group `file` and the command `read` are selected and the command
  reads `json` for the inherited option

#### Scenario: Option between group and command

- **WHEN** the user runs `laret file --format json read`
- **THEN** the same group, command and value are selected as in the previous
  scenario

#### Scenario: Option after the command

- **WHEN** the user runs `laret file read --format json`
- **THEN** the same group, command and value are selected

#### Scenario: Value resembles a group or command name

- **WHEN** an inherited option takes a value that equals a group name or a
  command name
- **THEN** the value is consumed as the option's value and the following token
  selects the command

#### Scenario: Separator ends option parsing

- **WHEN** `--` appears before an inherited option
- **THEN** the token after `--` is treated as a positional argument, as today

### Requirement: Duplicates and out-of-scope use

Duplicate inherited options MUST follow the existing duplicate-option rule. An
option that the selected command does not inherit MUST keep the current
warning-without-failure behavior.

#### Scenario: Repeated inherited option

- **WHEN** the user supplies the same inherited option twice
- **THEN** the effective value follows the existing duplicate-option rule,
  consistent with a command-declared option

#### Scenario: Inherited option on a command that does not inherit it

- **WHEN** a group-scoped option is passed to a command outside its scope
- **THEN** the existing did-you-mean warning is emitted and the command still
  runs with its own exit code
