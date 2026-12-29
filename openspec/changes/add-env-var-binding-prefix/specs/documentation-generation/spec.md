# documentation-generation Spec Delta

## ADDED Requirements

### Requirement: Environment names in generated documentation

Generated Markdown command pages and man pages MUST list the effective environment variable names for each option that reads them, using the same names and order as command help. The output MUST reflect `envName`, `env = false`, an empty prefix, and reserved-name skips. Names MUST derive from declarations rather than current environment values, and adding them MUST NOT otherwise change page structure.

#### Scenario: Markdown lists both effective names

- **WHEN** the application declares `envPrefix("MYAPP")` and `--format` is bound to `dir.format`
- **THEN** the command's Markdown Options section lists `MYAPP_DIR_FORMAT` and `MYAPP_FORMAT` in that order

#### Scenario: Man output lists the effective names

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format`, and a man page is generated
- **THEN** its OPTIONS entry for `--format` lists `MYAPP_DIR_FORMAT` and `MYAPP_FORMAT` in that order

#### Scenario: Explicit name is documented

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format` and declares `envName = "LEGACY_FORMAT"`
- **THEN** the generated documentation lists `MYAPP_DIR_FORMAT` and `LEGACY_FORMAT`, and omits `MYAPP_FORMAT`

#### Scenario: Opt-out omits the flag name

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format` and declares `env = false`
- **THEN** the generated documentation lists only `MYAPP_DIR_FORMAT`

#### Scenario: Empty prefix removes environment names

- **WHEN** the application declares `envPrefix("")`
- **THEN** generated Markdown and man pages list no environment names for its options

#### Scenario: Names do not depend on environment values

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format`, and documentation is generated while none of the effective environment variables is set
- **THEN** the same names are listed
