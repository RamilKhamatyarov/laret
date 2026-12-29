# Tasks

All tasks are open. The delta specs fix externally visible behavior; ordering
below is the suggested implementation sequence.

## 1. Prefix namespace and configuration plumbing

- [ ] 1.1 Add a prefix normalization helper and `envPrefix(...)` on the application
  builder, store the normalized stem on `CliApp` with `LARET` as the default, and
  validate the final declaration at build time. Verify default, last-call-wins,
  `my-app_` → `MY_APP_`, `!!!`/blank → disabled, and `123` → build error with focused
  unit tests.
- [ ] 1.2 Route `ConfigLoader` typed overrides through the effective prefix, including
  the existing `LOG_`/`LOGGING_` aliases, and apply no typed overrides when the prefix
  is disabled; keep framework `LARET_*` controls on fixed names. Verify custom-prefix,
  disabled-prefix, alias, and ignored-old-`LARET_*` cases with configuration tests.
- [ ] 1.3 Add an injectable environment provider for `CliApp` and pass the effective
  prefix/provider into application and command registries, including
  `applicationConfigRegistry` and `explainConfig`. Verify default `LARET_*`,
  custom-prefix configuration keys, and app-level logging provenance in deterministic
  tests without relying on the host environment.
- [ ] 1.4 Document the prefix rules, scope, fixed framework namespace, and migration
  from `LARET_*` in README; verify every example uses the normalized name and no
  section still claims the prefix is always `LARET`.

## 2. Option declarations and build-time validation

- [ ] 2.1 Add `env` and `envName` to `Option` and both `CommandBuilder.option`
  overloads, keeping the trailing validation lambda and existing positional calls
  through `configKey` source-compatible. Verify default true/absent values, verbatim
  explicit names, rejection of blank `envName`, and `env = false` winning when both
  are declared, with command/DSL tests.
- [ ] 2.2 Implement the single binding resolver over effective command options:
  direct configuration-key variable first, then the flag-binding variable from
  `envName` or normalized long name, with reserved-name and disabled-prefix rules.
  Verify ordering, deduplication, short-name exclusion, explicit-name handling, and
  the effective-option input with unit tests.
- [ ] 2.3 Validate flag-binding name collisions while building the application:
  automatic and explicit names, case-insensitive comparison inside one command only,
  error naming both options and the variable, configuration-key names excluded.
  Verify auto-auto, explicit-explicit, explicit-auto, and cross-command cases with
  build tests.
- [ ] 2.4 Update option KDoc and README for `env`, `envName`, precedence between the
  two names, and collision errors; verify the documented snippets match the actual
  overloads and the build error text.

## 3. Environment-backed resolution semantics

- [ ] 3.1 Wire exact flag bindings into the environment layer without changing the
  public `ConfigRegistry.env(...)` contract or layer priorities. Verify automatic and
  configuration-key names, direct-over-flag precedence, `envName` losing to the
  configuration-key variable, `env = false` leaving that variable active, old-prefix
  rejection, and explicit CLI winning even when it equals the default or is empty.
- [ ] 3.2 Parse environment text for no-value options with the agreed literals
  (`true/false`, `1/0`, `yes/no`, `on/off`; trimmed, case-insensitive), keep value-taking
  text raw, make a present empty environment value count as supplied, and report
  invalid or empty boolean text through localized validation before hooks or the
  action. Verify each literal, invalid/empty failures with status 1, empty string
  values, and unchanged file/CLI behavior in resolution tests.
- [ ] 3.3 Verify environment values pass existing option validators and value-based
  constraints, that blank-skipping remains intact, and that `providedOptions` and
  `mutuallyExclusive` still react only to explicit CLI input. Add tests for a failing
  validator, `oneOf` from environment, environment-only exclusive values, and a
  CLI-plus-environment combination.
- [ ] 3.4 Apply binding to persistent and inherited options: environment must outrank
  the `flags` fallback and configuration files; use the effective visible option set
  so group/root inheritance composes with the in-flight inheritance change. Verify a
  persistent option and a group-scoped inherited option with tests.
- [ ] 3.5 Make reserved framework variables skip only automatic flag bindings, keep
  them working for their framework behavior, allow an explicit `envName` to bind one,
  and keep custom prefixes independent. Verify locale as the representative case:
  skipped automatic binding, explicit binding still feeding both flag and framework,
  and `MYAPP_LOCALE` working under a custom prefix.
- [ ] 3.6 Document resolution precedence, boolean and empty-value rules, validators,
  persistent/inherited behavior, reserved variables, and migration in README; verify
  the examples against the new tests and include the deliberate empty-value and
  reserved-name consequences.

## 4. Help, generated documentation, and provenance

- [ ] 4.1 Annotate command help with the resolver's `[env: ...]` list, preserving
  description/default wording and producing no annotation when no name is effective.
  Verify both names, order, deduplication, `envName`, `env = false`, disabled prefix,
  reserved skip, and declaration-driven output even when variables are unset.
- [ ] 4.2 Add the same annotations to Markdown and man output, including the
  `completion man` and `doc generate` paths, while leaving JSON Schema, MCP, and
  completion output unchanged. Verify generated snippets list the same names and
  order as help and cover explicit/disabled/opt-out forms.
- [ ] 4.3 Make provenance prefix- and option-aware: app-level and command-level
  `config explain` must report the exact winning variable for custom prefixes,
  automatic names, `envName`, explicit reserved names, and must not name removed
  bindings as winners; keep the diagnostic check source consistent. Verify with
  custom prefix, `envName`, `env = false`, disabled prefix, reserved skip, explicit
  reserved name, and app-level logging tests; confirm no new command is added.
- [ ] 4.4 Update README help and `config explain` examples for environment names and
  check that the help/`completion man`/`doc generate` sections do not contradict each
  other.

## 5. Generated projects

- [ ] 5.1 Update the generated `Main.kt` to declare `envPrefix` with the derived
  upper-case application name and update `HelloCommand.kt` so the greeting option is
  bound to `greeting.name` and reads resolved input instead of `System.getenv` or
  manual precedence. Verify generated content and that env, file, and CLI inputs
  produce the expected greeting without the template's own precedence logic.
- [ ] 5.2 Update bash, zsh, and PowerShell precedence tests to use the derived prefix
  and check flag over env, env over file, and file over default; fail when a
  relationship is broken. Verify generated scripts on the generated fixture and keep
  all three templates aligned.
- [ ] 5.3 Update README and scaffold documentation for generated prefixes and shell
  test coverage; verify the documented generated project matches the text emitted by
  the templates.

## 6. Integration verification

- [ ] 6.1 Add one cross-surface fixture where an option has both automatic names, an
  explicit alternate name, and an opt-out, then assert runtime resolution, help,
  Markdown, man, provenance, and generated docs agree with the resolver and specs.
- [ ] 6.2 Run the full project verification (`./gradlew test`, `./gradlew checkAll`)
  and the available native smoke path; investigate and fix regressions, including
  defaults for apps that declare no prefix and existing `LARET_*` behavior.
- [ ] 6.3 Review the final diff against the scope exclusions: no per-group/command
  prefixes, no prefix from configuration, no schema/MCP/completion environment names,
  no new discovery command or runtime dependency, and no change to framework-owned
  variable names.
