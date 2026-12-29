# command-dispatch Spec Delta

## ADDED Requirements

### Requirement: Environment names in command help

Command help MUST annotate each option that reads environment variables with `[env: ...]` after its description. The list MUST contain the effective variable names, deduplicated, with the configuration-key variable first and the flag-name variable second. It MUST reflect `envName`, `env = false`, an empty prefix, and reserved-name skips; options with no effective variable MUST omit the annotation. Annotations MUST derive from declarations, not environment values.

#### Scenario: Help lists both effective names

- **WHEN** the application declares `envPrefix("MYAPP")` and `--format` is bound to `dir.format`
- **THEN** the command help shows `[env: MYAPP_DIR_FORMAT, MYAPP_FORMAT]` for `--format`

#### Scenario: Explicit name replaces the flag-name variable

- **WHEN** the application declares `envPrefix("MYAPP")` and `--format` declares `envName = "LEGACY_FORMAT"`
- **THEN** its help annotation lists `MYAPP_DIR_FORMAT` and `LEGACY_FORMAT` in that order

#### Scenario: Opt-out leaves only the configuration-key variable

- **WHEN** the application declares `envPrefix("MYAPP")` and `--format` declares `env = false`
- **THEN** its help annotation lists only `MYAPP_DIR_FORMAT`

#### Scenario: Empty prefix removes annotations

- **WHEN** the application declares `envPrefix("")`
- **THEN** option help contains no `[env: ...]` annotation

#### Scenario: Reserved automatic name is omitted

- **WHEN** the default prefix is used and `--locale` would automatically bind to `LARET_LOCALE`
- **THEN** its help annotation omits `LARET_LOCALE`

#### Scenario: Names are shown before values exist

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format`, and command help is requested while none of the effective environment variables is set
- **THEN** the annotation still lists `MYAPP_DIR_FORMAT` and `MYAPP_FORMAT`
