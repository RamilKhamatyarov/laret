# Configuration Spec Delta

## MODIFIED Requirements

### Requirement: Environment variables

When user environment binding is enabled, configuration keys MUST be readable from environment variables named with the application's effective prefix plus the key in upper case with dots replaced by underscores. Key matching MUST ignore case, hyphens, and underscores, so `LARET_DIR_FORMAT` supplies `dir.format`. The default prefix is `LARET`; a declared prefix replaces it for user configuration reads, and an empty effective prefix disables those reads. Environment values MUST override configuration-file values. Typed output and logging overrides MUST use the same prefix: `<PREFIX>_OUTPUT_FORMAT`, `<PREFIX>_COLORIZED`, `<PREFIX>_VERBOSE`, `<PREFIX>_LOG_LEVEL` or `<PREFIX>_LOGGING_LEVEL`, and `<PREFIX>_LOG_FILE` or `<PREFIX>_LOGGING_FILE`. Framework-owned `LARET_*` controls keep their fixed names.

#### Scenario: Nested key from the environment

- **WHEN** `LARET_DIR_FORMAT=json` is set
- **THEN** reading the key `dir.format` returns `json`

#### Scenario: Hyphens and case are normalized

- **WHEN** an environment variable `LARET_WATCH_DEBOUNCE_MS` is set
- **THEN** it supplies the key `watch.debounce-ms`

#### Scenario: Output format override

- **WHEN** the file sets `output.format: yaml` and `LARET_OUTPUT_FORMAT=json`
- **THEN** the loaded configuration reports output format `json`

#### Scenario: Log level override

- **WHEN** the file sets `logging.level: INFO` and `LARET_LOG_LEVEL=debug`
- **THEN** the loaded configuration reports logging level `debug`

#### Scenario: Custom prefix supplies a configuration key

- **WHEN** the application declares `envPrefix("MYAPP")`, a file sets `dir.format` to `plain`, and `MYAPP_DIR_FORMAT=json` is set
- **THEN** reading `dir.format` returns `json`

#### Scenario: Custom prefix replaces user-facing LARET names

- **WHEN** the application declares `envPrefix("MYAPP")`, only `LARET_DIR_FORMAT=json` is set, and no file defines `dir.format`
- **THEN** `dir.format` is absent rather than supplied by the old prefix

#### Scenario: Typed overrides follow the custom prefix

- **WHEN** the application declares `envPrefix("MYAPP")`, a file sets `output.format: yaml`, and both `MYAPP_OUTPUT_FORMAT=json` and `LARET_OUTPUT_FORMAT=plain` are set
- **THEN** the loaded configuration reports output format `json`

#### Scenario: Logging aliases follow the custom prefix

- **WHEN** the application declares `envPrefix("MYAPP")` and `MYAPP_LOGGING_LEVEL=debug` is set
- **THEN** the loaded configuration reports logging level `debug`

#### Scenario: Colorized override follows the custom prefix

- **WHEN** the application declares `envPrefix("MYAPP")`, `LARET_COLORIZED=true` is set, and `MYAPP_COLORIZED=false` is set
- **THEN** the loaded configuration reports colorized `false`

#### Scenario: Empty prefix disables user environment reads

- **WHEN** the application declares `envPrefix("")`, a file sets `output.format: yaml`, and `LARET_DIR_FORMAT=json` and `LARET_OUTPUT_FORMAT=json` are set
- **THEN** the environment values are ignored and the file value remains effective

### Requirement: Persistent flag resolution

For an option declared persistent that was not supplied on the command line and has no higher-priority environment or configuration-key value, a configured flag value MUST be looked up in the order `<group>.<command>.<flag>`, `<command>.<flag>`, then `global.<flag>`, following nested mappings. The first key with a value MUST win, and that value MUST override the option's declared default. An environment-supplied value MUST take precedence over these fallback keys.

#### Scenario: Group-specific value wins

- **WHEN** `flags` configures `file.create.force: true` and `global.force: false` and `file create` omits `--force`
- **THEN** the command reads `force` as enabled

#### Scenario: Global fallback

- **WHEN** no command-specific value exists but `global.format: json` is configured
- **THEN** every command declaring a persistent `format` option that omits it reads `json`

#### Scenario: Explicit flag wins

- **WHEN** the user passes the option explicitly on the command line
- **THEN** the supplied value is used and configured flag values are not consulted

#### Scenario: Environment wins over the `flags` fallback

- **WHEN** the file sets `flags.global.format: table`, `LARET_FORMAT=json` is set, and `file read` omits `--format`
- **THEN** the persistent `format` option reads `json`

## ADDED Requirements

### Requirement: Automatic option environment names

Every long option visible to the invoked command MUST read a flag-name environment variable formed from the effective prefix and the option's upper-case long name joined with `_`, unless an option-level override removes or renames it. The configuration-key variable `<PREFIX>_<CONFIG_KEY>` MUST remain readable and MUST outrank the flag-name variable. An empty effective prefix disables both names for that option.

#### Scenario: Automatic flag name supplies an option

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format`, and `MYAPP_FORMAT=json` is set
- **THEN** the command reads `json` for `--format`

#### Scenario: Configuration-key name supplies an option

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` is bound to `dir.format`, and `MYAPP_DIR_FORMAT=json` is set
- **THEN** the command reads `json` for `--format`

#### Scenario: Configuration-key variable outranks the flag name

- **WHEN** the application declares `envPrefix("MYAPP")`, `MYAPP_DIR_FORMAT=yaml` and `MYAPP_FORMAT=json` are both set
- **THEN** `--format` reads `yaml`

#### Scenario: Hyphenated long names become underscores

- **WHEN** the application declares `envPrefix("MYAPP")`, `--log-level` is declared, and `MYAPP_LOG_LEVEL=debug` is set
- **THEN** the option reads `debug`

#### Scenario: Short names do not create environment names

- **WHEN** the application declares `envPrefix("MYAPP")`, `-f` is the short form of `--format`, only `MYAPP_F=json` is set, and no other source supplies `--format`
- **THEN** `--format` uses its declared default

#### Scenario: Old prefix is ignored under a custom prefix

- **WHEN** the application declares `envPrefix("MYAPP")`, only `LARET_FORMAT=json` is set, and no other source supplies `--format`
- **THEN** `--format` uses its declared default

#### Scenario: Empty prefix disables automatic names

- **WHEN** the application declares `envPrefix("")`, `MYAPP_FORMAT=json` is set, and no file supplies `--format`
- **THEN** `--format` uses its declared default

### Requirement: Per-option environment overrides

An option MUST support `env = false` to disable only its flag-name environment variable and `envName = "NAME"` to replace that variable with the exact unprefixed name. Neither form removes the variable derived from the option's configuration key, and that variable MUST outrank `envName`. When the effective prefix is empty, neither setting produces an environment binding because all user environment reads are disabled.

#### Scenario: Opting out keeps the configuration-key variable

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `env = false`, `MYAPP_FORMAT=json`, and `MYAPP_DIR_FORMAT=yaml`
- **THEN** `--format` reads `yaml`

#### Scenario: Opting out ignores the automatic flag name

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `env = false`, only `MYAPP_FORMAT=json` is set, and no other source supplies it
- **THEN** `--format` uses its declared default

#### Scenario: Explicit name replaces the automatic flag name

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `envName = "LEGACY_FORMAT"`, `LEGACY_FORMAT=json`, and `MYAPP_FORMAT=yaml`
- **THEN** `--format` reads `json`

#### Scenario: Configuration-key variable outranks the explicit name

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `envName = "LEGACY_FORMAT"`, `LEGACY_FORMAT=json`, and `MYAPP_DIR_FORMAT=yaml`
- **THEN** `--format` reads `yaml`

#### Scenario: Disabled prefix suppresses explicit names

- **WHEN** the application declares `envPrefix("")`, `--format` declares `envName = "LEGACY_FORMAT"`, and `LEGACY_FORMAT=json` is set
- **THEN** `--format` uses its declared default

### Requirement: Explicit option precedence

An option explicitly supplied on the command line MUST win over every environment variable, even when the supplied value equals the declared default or is empty. Without an explicit CLI value, the configuration-key variable MUST outrank `envName` and the automatic flag-name variable; those MUST outrank configuration files, the persistent `flags` fallback, and the declared default.

#### Scenario: Explicit CLI equal to the default wins

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` has default `plain`, `MYAPP_FORMAT=json` is set, and the invocation passes `--format plain`
- **THEN** the option reads `plain`

#### Scenario: Explicit empty CLI value wins

- **WHEN** the application declares `envPrefix("MYAPP")`, `MYAPP_FORMAT=json` is set, and the invocation passes `--format ""`
- **THEN** the option resolves to an empty string rather than `json`

#### Scenario: Environment outranks a configuration file

- **WHEN** the application declares `envPrefix("MYAPP")`, a file sets `dir.format: yaml`, `MYAPP_FORMAT=json` is set, and `--format` is omitted
- **THEN** the option reads `json`

### Requirement: Boolean environment values

An option that takes no value MUST interpret environment text as a boolean from `true`/`false`, `1`/`0`, `yes`/`no`, or `on`/`off`, matched case-insensitively after trimming surrounding whitespace. Any other text, including an empty value, MUST fail validation before hooks, middleware, or the action, naming the option and rejected value and exiting with status 1.

#### Scenario: Truthy literal enables the option

- **WHEN** the application declares `envPrefix("MYAPP")`, `--force` takes no value, and `MYAPP_FORCE=YeS` is set
- **THEN** the option reads `true`

#### Scenario: Falsy literal disables the option

- **WHEN** the application declares `envPrefix("MYAPP")`, `--force` takes no value, its default is `false`, and `MYAPP_FORCE=off` is set
- **THEN** the option reads `false`

#### Scenario: Invalid boolean fails validation

- **WHEN** the application declares `envPrefix("MYAPP")`, `--force` takes no value, and `MYAPP_FORCE=sometimes` is set
- **THEN** the invocation fails with a diagnostic naming `--force` and `sometimes`, exits with status 1, and the action does not run

#### Scenario: Empty boolean value fails validation

- **WHEN** the application declares `envPrefix("MYAPP")`, `--force` takes no value, and `MYAPP_FORCE=` is set
- **THEN** the invocation fails validation with status 1 and the action does not run

### Requirement: Empty environment values

A present environment variable with an empty value MUST count as supplied for a value-taking option or configuration key. It MUST override configuration files and declared defaults, and an option action MUST observe an empty string. Existing blank-value validation rules continue to apply: blank-skipping validators do not run, while validators that opt into blanks do.

#### Scenario: Empty value overrides the file and default

- **WHEN** the application declares `envPrefix("MYAPP")`, a file sets `dir.format: yaml`, `--format` defaults to `plain`, and `MYAPP_FORMAT=` is set
- **THEN** the action observes an empty string for `--format`

#### Scenario: Blank-skipping validators do not run on an empty value

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `oneOf("json", "yaml")`, and `MYAPP_FORMAT=` is set
- **THEN** validation does not report the option and the action observes an empty string

#### Scenario: Blank-accepting validators still run

- **WHEN** the application declares `envPrefix("MYAPP")`, `--format` declares `notBlank()`, and `MYAPP_FORMAT=` is set
- **THEN** validation fails and reports `--format`

### Requirement: Validation and constraints for environment values

Values obtained from environment variables MUST pass the same option validators and cross-field constraints as command-line values; failures MUST be reported before hooks, middleware, or the action, with exit status 1. Environment values count as set for value-based constraints when non-blank and different from the declared default. `mutuallyExclusive` MUST continue to fire only for options explicitly supplied on the command line.

#### Scenario: Environment value fails an option validator

- **WHEN** the application declares `envPrefix("MYAPP")`, `--port` declares `range(1, 65535)`, and `MYAPP_PORT=abc` is set
- **THEN** validation fails, exits with status 1, and the action does not run

#### Scenario: Value-based constraints include environment values

- **WHEN** the application declares `envPrefix("MYAPP")`, a command declares `oneOf("format", "template")`, and both `MYAPP_FORMAT=json` and `MYAPP_TEMPLATE=x` are set
- **THEN** the constraint fails and the action does not run

#### Scenario: Mutually exclusive options supplied only by environment do not fail

- **WHEN** the application declares `envPrefix("MYAPP")`, a command declares `mutuallyExclusive("json", "yaml")`, and `MYAPP_JSON=true` and `MYAPP_YAML=true` are supplied only by environment variables
- **THEN** the command runs without a mutual-exclusion error

#### Scenario: Environment value is not explicit for mutual exclusion

- **WHEN** the application declares `envPrefix("MYAPP")`, `MYAPP_JSON=true` supplies one of two mutually exclusive options, and the other is passed on the command line
- **THEN** no mutual-exclusion error is reported because only one option was explicitly supplied

### Requirement: Persistent and inherited options

Environment binding MUST apply to every option visible to the invoked command, including an option declared `persistent` for configuration fallback and an option inherited from a group or the application root. An environment-supplied value MUST outrank the persistent `flags` fallback, a configuration-file value, and the declared default; explicit CLI input still wins.

#### Scenario: Persistent option reads the environment

- **WHEN** a persistent option omits CLI input, `flags.global.format: table` is configured, and `LARET_FORMAT=json` is set
- **THEN** the option reads `json`

#### Scenario: Inherited option reads the environment

- **WHEN** a group declares `--format` once, a descendant command omits it, and `LARET_FORMAT=json` is set
- **THEN** the descendant command reads `json`

### Requirement: Reserved framework environment variables

Framework-owned variables `LARET_LOCALE`, `LARET_NO_SUGGEST`, `LARET_PROFILE`, `LARET_PLUGIN_DIR`, `LARET_PLUGIN_NAME`, `LARET_DRY_RUN`, `LARET_STATS_FILE`, `LARET_STATS_DISABLED`, and `LARET_UI_ASCII` keep their fixed names and meanings regardless of the application prefix. Automatically derived flag-binding names MUST skip them; only an explicit `envName` MAY bind a flag to one, and the framework behavior MUST remain in effect.

#### Scenario: Automatic binding skips a reserved variable

- **WHEN** the default prefix is used, an option `--locale` is declared, and `LARET_LOCALE=es` is set
- **THEN** `--locale` does not read the value while the framework still resolves the locale from `LARET_LOCALE`

#### Scenario: Explicit name can bind a reserved variable

- **WHEN** `--locale` declares `envName = "LARET_LOCALE"` and `LARET_LOCALE=es` is set
- **THEN** the option reads `es` and the framework still resolves the locale from the same variable

#### Scenario: Custom prefix uses its own names

- **WHEN** the application declares `envPrefix("MYAPP")`, `--locale` is declared, and `MYAPP_LOCALE=es` is set
- **THEN** `--locale` reads `es`; `LARET_LOCALE` remains available only to the framework
