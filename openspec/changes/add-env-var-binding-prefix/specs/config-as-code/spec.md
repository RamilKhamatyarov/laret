# config-as-code Spec Delta

## ADDED Requirements

### Requirement: Prefix-aware option provenance

Provenance and `config explain --command` MUST resolve environment candidates with the application's effective prefix and the command's option declarations. A value supplied by a configuration-key variable, an automatic flag-name variable, an explicit `envName`, or a reserved variable bound by `envName` MUST name that exact variable as its source. Sources removed by `env = false`, an empty prefix, or a reserved-name skip MUST NOT appear as winners.

#### Scenario: Custom prefix reports the winning variable

- **WHEN** the application declares `envPrefix("MYAPP")`, `MYAPP_DIR_FORMAT=yaml` and `MYAPP_FORMAT=json` are set, and `dir.format` is explained for `dir list`
- **THEN** the winner is `yaml` and its source is `MYAPP_DIR_FORMAT`

#### Scenario: Explicit option name is reported

- **WHEN** `--format` declares `envName = "LEGACY_FORMAT"`, only `LEGACY_FORMAT=json` supplies it, and `dir.format` is explained for `dir list`
- **THEN** the winner is `json` and its source is `LEGACY_FORMAT`

#### Scenario: Opted-out flag name is not a winner

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `env = false`, `MYAPP_FORMAT=json` is set, and a file supplies `dir.format: yaml`
- **THEN** the file value wins and no automatic flag-name environment source wins

#### Scenario: Disabled prefix ignores old user variables

- **WHEN** the application declares `envPrefix("")`, `LARET_FORMAT=json` is set, and a file supplies `dir.format: yaml`
- **THEN** the file value wins and the old environment variable is not the source

#### Scenario: Reserved automatic name is not a source

- **WHEN** the default prefix is used, `--locale` would automatically bind to reserved `LARET_LOCALE`, and `LARET_LOCALE=es` is set without a configuration-key variable
- **THEN** the environment candidate is not a winner and the automatic flag name is not reported as a source

#### Scenario: Explicit reserved name is reported

- **WHEN** `--locale` declares `envName = "LARET_LOCALE"` and `LARET_LOCALE=es` is set
- **THEN** the winner's source is `LARET_LOCALE`

#### Scenario: Application-level explanation uses the custom prefix

- **WHEN** the application declares `envPrefix("MYAPP")`, `MYAPP_LOG_LEVEL=debug` is set, and `logging.level` is explained without a command
- **THEN** the winner's source is `MYAPP_LOG_LEVEL`
