# Environment Variable Binding Prefix

## Why

Laret already lets an option read environment variables, but only as an incidental
part of configuration-key lookup: the `LARET_` prefix is hard-coded, the two names a
flag can read are not documented, and a user cannot move an application into its own
environment namespace or turn the binding off. Making this an explicit contract lets
applications name and discover the variables that drive their flags.

## What Changes

- Add an application-level `envPrefix("MYAPP")` declaration. Without it the prefix
  stays `LARET`; a custom prefix replaces the user-facing `LARET_*` namespace instead
  of adding a second one. An empty prefix disables all user environment reads for the
  application. Framework-owned `LARET_*` controls keep their names and meanings.
- Bind every visible long option automatically: `--format` reads
  `<PREFIX>_FORMAT` in addition to the existing configuration-key variable
  `<PREFIX>_DIR_FORMAT`. The configuration-key variable keeps priority over the
  flag-name variable; explicit CLI input still wins by presence.
- Let one option opt out with `env = false` or replace its flag-name variable with
  `envName = "LEGACY_FORMAT"`. Both settings affect only the flag-name binding; the
  environment variable for the option's configuration key remains a configuration
  source.
- Define value handling for bound flags: booleans accept `true/false`, `1/0`,
  `yes/no`, and `on/off`; an empty environment value is a supplied value; invalid
  boolean text fails validation; validators, constraints, explicit-CLI precedence,
  persistent configuration fallback, and inherited options behave as they do for
  command-line values.
- Reserve framework-owned `LARET_*` variables from automatic binding, allow an
  explicit `envName` to opt in, and reject two visible options that claim the same
  flag-binding environment name.
- Show the effective environment names in command help and in generated Markdown
  and man documentation. Prefix-aware provenance in `config explain` names the exact
  variable that supplied a value; no new discovery command is added.
- Generate `envPrefix` from the application name in `laret new project` and update
  generated shell precedence tests to exercise it.
- Document the naming rules, precedence, booleans, reserved variables, and migration
  from hard-coded `LARET_*` names.
- **BREAKING** (narrow compatibility corrections): automatic flag binding skips
  reserved framework variables, and boolean environment text must use the listed
  literals. An option that must read a reserved variable can opt in with `envName`;
  non-literal boolean text now fails instead of silently reading as false.

## Capabilities

### New Capabilities

None. Environment resolution and option declaration already belong to existing
capabilities; this change extends them instead of creating a second configuration
model.

### Modified Capabilities

- `configuration`: application-prefixed environment reads for configuration keys and
  typed output/logging overrides, automatic option binding, value parsing, precedence,
  and reserved framework variables.
- `cli-dsl`: application prefix declaration, per-option `env`/`envName` declarations,
  prefix normalization, and build-time collision validation.
- `config-as-code`: provenance and `config explain --command` reflect the effective
  prefix, option-specific name, opt-out, and reserved-variable rules.
- `command-dispatch`: command help lists the effective environment names for each
  option.
- `documentation-generation`: Markdown and man option sections include the same
  environment names as help.
- `project-scaffolding`: generated projects declare a prefix derived from the
  application name, and generated shell tests verify environment precedence.

## Impact

The change affects the application builder and option model, environment resolution
in the configuration registry, typed configuration loading, provenance and help,
documentation generators, scaffold templates and tests, and README guidance. The
default prefix and existing names keep working; custom prefixing and disabling are
opt-in. Intentional corrections are that reserved framework variables no longer leak
into automatic bindings and that boolean environment text uses explicit literals
instead of string truthiness. No runtime dependency is added and native-image use is
unaffected. Implementation, commits, and releases are outside this planning change;
per-group/command prefixes, prefix selection from configuration, environment names in
schema/MCP/completion output, and list or structured env values are excluded.
