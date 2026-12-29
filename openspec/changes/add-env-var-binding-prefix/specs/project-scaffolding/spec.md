# project-scaffolding Spec Delta

## ADDED Requirements

### Requirement: Generated application environment prefix

`laret new project` MUST declare `envPrefix` in the generated application using its normalized upper-case name and MUST configure the greeting option so Laret resolves the greeting through its bound configuration key `greeting.name`. The generated application MUST therefore honor the derived prefix without manual environment handling.

#### Scenario: Derived prefix for a generated project

- **WHEN** a user generates a project for `my-cli`
- **THEN** the generated application declares `envPrefix("MY_CLI")`

#### Scenario: Generated greeting reads environment through Laret

- **WHEN** the generated project has `greeting.name: from-file`, `MY_CLI_GREETING_NAME=from-env` is set, and `hello run` is invoked without `--name`
- **THEN** the generated application prints `Hello, from-env!`

#### Scenario: Generated greeting reads the file value

- **WHEN** the generated project has `greeting.name: from-file`, no greeting environment variable is set, and `hello run` is invoked without `--name`
- **THEN** the generated application prints `Hello, from-file!`

### Requirement: Generated shell precedence tests

Generated shell precedence tests MUST use the derived environment prefix and verify the full precedence chain: an explicit flag over the environment, the environment over the configuration file, and the configuration file over the default. They MUST fail when any relationship is broken and pass on a clean non-interactive run.

#### Scenario: Bash test verifies the chain

- **WHEN** a generated bash precedence test runs with a clean environment
- **THEN** it checks the flag, environment, and file outcomes for the `MY_CLI` prefix and exits 0

#### Scenario: Zsh and PowerShell tests verify the chain

- **WHEN** zsh or PowerShell precedence tests are generated for the same project
- **THEN** they use the same prefix and precedence expectations as the bash test

#### Scenario: Broken precedence fails a generated test

- **WHEN** the generated application ignores the environment value or lets the environment override an explicit flag
- **THEN** the generated precedence test exits nonzero
