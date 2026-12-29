# Design

## Context

See `proposal.md` for motivation and the delta specs for the required behavior.

Today command option resolution goes through `Command.finishParsing`, which asks
`CliApp.createConfigRegistry` for a registry. That registry adds an environment layer
whose prefix (`LARET`) and bindings (option long name to configuration key) are
hard-coded. The same hard-coded prefix appears in `CliApp.applicationConfigRegistry`
and in the typed overrides applied by `ConfigLoader`. Help formatting has only a
`Command`, while documentation generators and provenance have the application and
group context. There is no option metadata for opting out or naming a variable, no
build-time check for duplicate names, and no single place that answers "which
environment variables does this option read?".

`Option` is an immutable data class at the end of the declaration path;
`CommandBuilder.option` exposes two overloads with a trailing validation lambda.
`ConfigRegistry` layers keep priorities `defaults=0`, `file=10`, `env=20`,
`flags=30`. `FlagPersistence` is consulted only after the registry yields no value,
and `CommandContext.providedOptions` records CLI occurrences only. Boolean option
text currently reaches `CommandContext.optionBool()` unchanged, so `1`, `yes`, and
similar literals are not recognized there. Environment reads also exist in
framework controls such as locale, suggestions, plugins, statistics, and UI mode;
those are not user configuration.

The proposed inheritance change is not implemented yet. The binding resolver must
therefore work from the effective option set of a command, not assume that
`command.options` is permanently the complete set.

## Goals / Non-Goals

**Goals:**

- One internal source of truth for effective environment names, used by resolution,
  help, generated documentation, provenance, and declaration validation.
- Keep the current defaults and names working while making custom prefixing and
  complete opt-out explicit.
- Make environment-backed choices testable without mutating process environment.
- Surface the contract in every place a user discovers an option.

**Non-Goals:**

- Per-group, per-command, or per-option prefixes; prefix selection from a file or
  environment variable; changing `.laret.*` file discovery.
- Environment names in JSON Schema, MCP descriptions, or completion scripts.
- Lists, maps, JSON values, or other structured environment syntax.
- Reimplementing configuration precedence or moving flag values out of the existing
  registry layers.
- Changing framework-owned environment controls when an application chooses another
  prefix.

## Decisions

### Normalize once and keep the prefix on the application

`CliBuilder` will hold the last raw `envPrefix(...)` value, defaulting to `LARET`.
At `build()` it will normalize the final value and pass the result to `CliApp`.
Because `ConfigRegistry` already joins a prefix and a key with `_`, the stored
prefix can be the normalized stem without the separator: `MY_APP` for `envPrefix("my-app_")`.
All name helpers append exactly one `_`, and the displayed effective prefix is
`MY_APP_`. A `null` effective prefix represents an explicitly disabled namespace, so
it can be distinguished from "not declared".

Normalization uses ASCII letters and digits only: upper-case letters, collapse each
run outside that set to `_`, trim edge underscores, and reject a non-empty result
that does not begin with an ASCII letter. A result that becomes empty, including
`envPrefix("")` and `envPrefix("!!!")`, disables user environment binding. A later
call replaces the earlier value; validation happens for the final declaration at
build time. Prefix metadata lives on the application object, not in configuration
files or environment variables, to avoid a bootstrap dependency. The same helper
derives the prefix for flag names and direct configuration-key names so the two
cannot normalize differently.

A custom prefix replaces user-facing `LARET_*` reads rather than layering on top of
them. Framework-owned variables are a separate, fixed namespace; they are not
rewritten by the prefix. `ConfigLoader` will accept the effective prefix so its
typed output/logging overrides use the same namespace, including the existing
`LOG_`/`LOGGING_` aliases. With a disabled prefix, `ConfigLoader` applies no typed
environment overrides.

### Derive all names in one resolver

Add an internal `EnvironmentBindingResolver` (naming is illustrative; the important
part is the boundary) that takes the effective prefix, a group name, and a
command's effective options and returns, per option:

- the direct configuration-key variable, which always derives from
  `option.configKey` or the existing default `<group>.<normalized long>` key;
- the optional flag-binding variable: absent when the prefix is disabled or
  `env = false`; otherwise the verbatim `envName`, or `<PREFIX>_<NORMALIZED_LONG>`
  unless that automatic name is in the reserved set;
- the ordered, deduplicated display list for help/docs: configuration-key variable
  first, then flag-binding variable.

`env = false` and `envName` only affect the flag-binding entry. The direct
configuration-key name remains, which is why an opted-out option can still receive
`MYAPP_DIR_FORMAT`. An explicit `envName` is not prefixed, not normalized, and is
checked for non-blankness when the command is built. Explicit names are also the
only way to claim a reserved framework variable.

The resolver also supplies collision validation: among options visible to one
command, two flag-binding names may not be equal (compare case-insensitively so
Windows and POSIX agree). Different commands may reuse a name, and direct
configuration-key names are not part of this check. Build time is the right point:
the declaration is static, and failing before dispatch avoids choosing a winner by
declaration order. The error names the command, both options, and the variable.

Everything that presents or consumes a name calls this resolver instead of
recomputing a string: command-scoped registry construction, help, the man generator,
Markdown generation, provenance, and the scaffold test expectations. Passing a
precomputed map around is an alternative, but inherited options and direct
construction of `CliApp` make a resolver over the effective options less brittle.
`HelpFormatter` and `ManPageGenerator` will accept the application/group context
they need; existing defaults keep their current call sites working.

### Keep the existing layer model; add exact flag bindings

`ConfigRegistry` layers and their priorities stay unchanged. The public
`ConfigRegistry.env(prefix, bindings, envProvider)` contract remains available for
external callers and tests. Internally `EnvLayer` will gain a mode that takes the
exact flag-binding names produced by the resolver, instead of deriving a name from
the option's long name. Direct configuration-key lookup stays first within the
environment layer, so `MYAPP_DIR_FORMAT` beats `MYAPP_FORMAT` and an explicit
`envName` without changing layer priorities. A disabled prefix simply does not
contribute a user environment layer.

`ConfigLoader` will receive the effective prefix and the same environment provider
so typed overrides and provenance agree with option resolution. `CliApp` will keep
an injectable environment provider used by registry construction and configuration
loading; production defaults to `System.getenv`, while tests can inject a map. The
existing `ConfigLoader` environment injection remains useful for its own tests.
Framework-controlled reads are left on their current fixed names.

Explicit CLI precedence needs no new layer: the flag layer already has a higher
priority and supplies a non-null value even for an empty string, and
`providedOptions` continues to record only CLI occurrences. The persistent `flags`
fallback remains below the registry, so an environment value returned by the
registry wins without changing `FlagPersistence`.

### Treat environment values explicitly where option types matter

Value-taking options keep the raw environment text, including an empty string;
their validators already define blank handling. Presence must be checked as
"variable exists", not "non-blank". The environment layers currently return empty
strings as non-null values, which supports the required behavior.

For an option with `takesValue = false`, only environment-sourced text is parsed as
a boolean. A small parser accepts case-insensitive `true`/`false`, `1`/`0`,
`yes`/`no`, and `on`/`off` after trimming surrounding whitespace; it does not use
`String.toBoolean()` or the broader typed-reader set. Options that take a value,
and values coming from a file or CLI, keep their existing raw-string behavior.
The winning registry candidate's source identifies an environment value; a lookup
that returns the winning layer/value avoids guessing from the string. Accepted
literals become `"true"` or `"false"` so existing readers work. Invalid text,
including empty text, is recorded as a validation error naming the option and the
rejected value; it is reported with the other validation errors before hooks,
middleware, or the action and exits 1. New diagnostics use the existing English
and Spanish bundles.

Environment values continue through the existing option validators and
`ConstraintChecker`: value-based constraints already see the resolved value, while
`mutuallyExclusive` keeps consulting `providedOptions`. Do not add environment names
to `providedOptions`; that would silently change the documented meaning of the
exclusive rule.

### Make help, docs, and provenance share the resolved names

Command help appends `[env: NAME1, NAME2]` to the option entry using the resolver's
ordered, deduplicated list, whether or not a variable is currently set. Options
with no effective names omit the annotation. Help is declaration-driven, so it does
not need to load values. The command help call sites already have application and
group context available through `CommandRunner`.

The man page generator and the Markdown generator add the same list to an option's
OPTIONS text. The `completion man` path and generated `doc generate` output use the
same resolver; schema, MCP, and completion surfaces are intentionally untouched.
`ConfigRegistry` already records the concrete winning variable for an environment
candidate; the new exact bindings must preserve that source. Command-scoped
`explainConfig` uses the same registry wiring as execution, so `envName`, opt-out,
reserved-name skips, and custom prefixes appear correctly in `config explain`.
Application-level explanation uses the configured prefix for its existing
environment layer. No new inspection command is introduced.

### Scaffold the namespace, then exercise it

The generated `Main.kt` will declare `envPrefix("<normalized app name>")`, reusing the
existing upper-case template variable. The generated greeting option will bind
`greeting.name`, and its action will read the resolved option rather than reading
`System.getenv` and merging values by hand. That makes the generated application a
real consumer of the feature and removes a second precedence implementation from
the template.

The generated shell tests will set the derived prefix and exercise three cases:
explicit flag over env, env over file, and file over default. Bash, zsh, and
PowerShell templates stay aligned. The default "World" greeting can remain the
action fallback when neither file nor environment nor flag supplies a value.

## Risks / Trade-offs

- **Six surfaces can drift** → the binding resolver is the only name computation;
  tests assert help, Markdown, man, provenance, and runtime resolution against the
  same option in one fixture.
- **Two names per option confuse users** → both are shown in priority order; tests
  cover direct-over-flag precedence and `envName`/`env = false` leaving the
  configuration-key variable active.
- **Reserved variables silently skip a flag name** → help omits them, docs state the
  reserved set, and an explicit `envName` remains available. A skipped variable is
  never silently promoted to a different flag.
- **Empty variables and bad boolean text are easy to mishandle** → presence checks
  are distinct from blank checks; boolean parsing is explicit and fails closed with a
  testable diagnostic rather than `toBoolean()` returning false.
- **Collision checks could break an existing application** → the error is limited to
  visible options in one command, names both sides, and is checked before dispatch;
  shared configuration keys remain allowed and are documented as a separate channel.
- **A blank or punctuation-only prefix disables more than expected** → this is the
  explicit kill switch, visible through missing help annotations and documented for
  scripts; a non-empty prefix starting with a digit fails instead of producing an
  unusable variable.
- **Inherited and persistent options can be missed** → resolve over effective visible
  options, test a group-scoped option and a persistent option, and coordinate with
  the in-flight inheritance change. Do not make the resolver depend on declaration
  location.
- **Tests can inherit host `LARET_*` values** → inject environment maps at the
  `CliApp`/registry boundaries, remove ambient `LARET_*` in subprocess tests, and
  never assert against the developer machine's environment.
- **New user-facing errors need localization and native compatibility** → add keys
  to both message bundles, keep the logic string-only, and add no runtime
  dependency or reflection registration.

## Migration Plan

1. Add prefix normalization, the resolver, exact environment bindings, and the
   injectable environment boundary; verify default `LARET_*` resolution and precedence
   are unchanged.
2. Add `envPrefix`, option `env`/`envName` declarations, collision validation, boolean
   and empty-value handling, validation integration, and command-level tests.
3. Wire help, generated documentation, and provenance to the resolver; then update
   scaffold templates/tests and README guidance.

Applications that declare no prefix keep the default names. Applications adopting a
custom prefix rename their user-facing environment variables; framework variables
(`LOCALE`, `NO_SUGGEST`, `PROFILE`, plugin, stats, UI mode) do not move. An
application that needs the old namespace can omit `envPrefix` or declare `LARET`;
one that needs no user environment input can declare an empty prefix. No
configuration file or data migration is needed. Rollback removes the new declarations
and restores the previous hard-coded prefix; no persisted format changes.
