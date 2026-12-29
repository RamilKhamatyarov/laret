# cli-dsl Spec Delta

## ADDED Requirements

### Requirement: Application environment prefix

An application builder MUST provide `envPrefix(prefix)`, declaring the prefix for all user-facing environment reads at application scope. Omitting the call MUST use `LARET`; a later call replaces an earlier one. Groups and commands MUST NOT override the prefix. `envPrefix("")`, or a value that normalizes to empty, MUST disable all user environment reads for the application while leaving framework-owned `LARET_*` controls active.

#### Scenario: Default prefix applies when none is declared

- **WHEN** an application does not call `envPrefix` and `LARET_FORMAT=json` is set
- **THEN** an option `--format` that takes a value reads `json`

#### Scenario: Declared prefix replaces the default

- **WHEN** an application calls `envPrefix("MYAPP")`, `MYAPP_FORMAT=json` is set, and only `LARET_FORMAT=yaml` otherwise exists
- **THEN** `--format` reads `json`

#### Scenario: A later call replaces an earlier one

- **WHEN** an application calls `envPrefix("FIRST")` and then `envPrefix("SECOND")`
- **THEN** `SECOND_FORMAT=json` supplies `--format` and `FIRST_FORMAT` is ignored

#### Scenario: Blank prefix disables user environment binding

- **WHEN** an application calls `envPrefix("")`, `LARET_FORMAT=json` is set, and no file supplies `--format`
- **THEN** `--format` uses its declared default

### Requirement: Environment prefix normalization

`envPrefix` MUST normalize its value before use: convert ASCII letters to upper case, replace each run of characters outside ASCII letters and digits with `_`, trim leading and trailing `_`, and append one trailing `_` for names. A non-empty normalized prefix MUST start with an ASCII letter; otherwise building the application MUST fail with an error naming the invalid prefix. A prefix normalizing to empty MUST disable user environment binding.

#### Scenario: Mixed separators are normalized

- **WHEN** an application calls `envPrefix("my-app_")`
- **THEN** the effective prefix is `MY_APP_` and `MY_APP_FORMAT=json` supplies `--format`

#### Scenario: Punctuation normalizes to an empty prefix

- **WHEN** an application calls `envPrefix("!!!")`
- **THEN** user environment binding is disabled

#### Scenario: A prefix starting with a digit is rejected

- **WHEN** an application calls `envPrefix("123")`
- **THEN** building the application fails with an error naming `123`

#### Scenario: Internal runs collapse to one underscore

- **WHEN** an application calls `envPrefix("my  app")`
- **THEN** the effective prefix is `MY_APP_`

### Requirement: Option environment declarations

An option declaration MUST support `env = false` to disable only its flag-name environment binding and `envName = "NAME"` to replace that binding with an exact unprefixed variable. By default `env` is `true` and `envName` is absent. `envName` MUST be non-blank when declared; `env = false` wins when both are supplied. Neither setting affects the configuration-key environment variable.

#### Scenario: Explicit name is used verbatim

- **WHEN** an option `--format` declares `envName = "LEGACY_FORMAT"` and `LEGACY_FORMAT=json` is set
- **THEN** `--format` reads `json` from the unprefixed name without adding any application prefix

#### Scenario: Blank explicit name is rejected

- **WHEN** an option declares `envName = ""`
- **THEN** building the command fails with an error naming the option and the blank environment name

#### Scenario: Opt-out wins over an explicit name

- **WHEN** an option declares both `env = false` and `envName = "LEGACY_FORMAT"`, and `LEGACY_FORMAT=json` is set
- **THEN** the option does not read the explicit variable

#### Scenario: Configuration-key variables are unaffected

- **WHEN** the application declares `envPrefix("MYAPP")`, an option declares `env = false`, its configuration key is `dir.format`, and `MYAPP_DIR_FORMAT=json` is set
- **THEN** the option still reads `json`

### Requirement: Flag-binding environment name collisions

Building an application MUST fail when two options visible to the same command claim the same flag-binding environment name, whether from the automatic flag-name rule or an explicit `envName`. Names MUST be compared without regard to case. The error MUST name both options. Identical names on options in different commands MUST be allowed. Configuration-key variables are outside this collision check.

#### Scenario: Automatic names collide on one command

- **WHEN** one command declares both `--foo-bar` and `--foo_bar`
- **THEN** building the application fails with an error naming both options

#### Scenario: Explicit names collide on one command

- **WHEN** one command declares `envName = "LEGACY_FORMAT"` on two options
- **THEN** building the application fails with an error naming both options

#### Scenario: Names differing only by case collide

- **WHEN** one command declares `envName = "LEGACY_FORMAT"` on one option and `envName = "legacy_format"` on another
- **THEN** building the application fails with an error naming both options

#### Scenario: Explicit and automatic names collide on one command

- **WHEN** the default prefix is used, `--output` uses its automatic flag name, and another option declares `envName = "LARET_OUTPUT"`
- **THEN** building the application fails with an error naming both options

#### Scenario: Different commands may share a flag name

- **WHEN** `dir list` and `file show` each declare `--format` and `LARET_FORMAT=json` is set
- **THEN** building the application succeeds and both commands read the same flag-name variable
