# Laret

** A Cobra-like CLI framework for Kotlin** - Build beautiful, feature-rich command-line applications with a clean DSL.

[![Kotlin](https://img.shields.io/badge/Kotlin-2.4+-7F52FF.svg?logo=kotlin)](https://kotlinlang.org)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

![Laret CLI overview](https://ramilkhamatyarov.github.io/laret/assets/overview.gif)

## Features

- **Intuitive DSL** - declarative `cli { group { command { } } }` builder
- **Command Groups & Aliases** - two-level `group command [args]` grammar
- **Arguments & Options** - typed, with defaults and persistent flags
- **Validation DSL** - declarative regex, range, length, oneOf, file/dir-exists, custom and mutually-exclusive rules with localized errors
- **Middleware Pipeline** - priority-ordered, `GLOBAL`/`GROUP`/`COMMAND` scoping, and a built-in `middleware list` to inspect the resolved chain
- **Graceful Shutdown** - `ctx.onShutdown { }` cleanups delivered on `SIGINT`/`SIGTERM` via a `CancellationScope`
- **Colored Output** - auto-detected, honoring `NO_COLOR` / `CLICOLOR_FORCE`
- **Multiple Output Formats** - JSON, YAML, TOML, table, and plain
- **Advanced Shell Completion** - bash/zsh/PowerShell, static or dynamic (`--dynamic`) with type-aware completers
- **Typos & Smart Suggestions** - Damerau-Levenshtein "did you mean?" for mistyped commands/flags, with opt-in `--fix` correction
- **Command Piping** - chain a command's output into the next with `---`
- **Parallel Execution** - run commands concurrently with a bounded job pool
- **Directory Watch** - emit filesystem CREATE/MODIFY/DELETE events
- **Live Watch Mode** - `watch live` re-runs any command on glob-matched changes, with debounce and failure caps
- **File Diff** - LCS engine with unified/plain/JSON output
- **Stats & Metrics** - persisted command metrics (Prometheus/JSON/plain)
- **Undo / Redo & History** - record, replay, and reverse commands
- **Interactive Prompts** - spinners, progress bars, confirmations
- **Config (12Factor)** - YAML/TOML/JSON with env and flag precedence
- **Man Pages & MCP Server** - Groff man-page and LLM schema/MCP export
- **Sidecar Plugins** - verified, checksummed external subcommands
- **Self-Update & Dry Run** - in-place binary updates and side-effect-free previews
- **GraalVM Native Image** - reflection-free, fast-startup single binary
- **Type-Safe**

## Quick Start

```kt

fun main(args: Array<String>) {
    val app = cli(
        name = "laret",
        version = "0.2.1",
        description = "Laret - A Cobra-like CLI framework for Kotlin"
    ) {
        group(
            name = "file",
            description = "File operations"
        ) {
            command(
                name = "create",
                description = "Create a new file"
            ) {
                argument("path", "File path", required = true)
                option("c", "content", "File content", "", true)
                option("f", "force", "Overwrite if exists", "", false)

                action { ctx ->
                    val path = ctx.argument("path")
                    val content = ctx.option("content")
                    val force = ctx.optionBool("force")
                    val file = File(path)

                    if (file.exists() && !force) {
                        println(yellowItalic("File already exists: $path (use --force to overwrite)"))
                        return@action
                    }

                    file.writeText(content)
                    println(greenBold("File created: $path"))
                }
            }

            command(
                name = "read",
                description = "Read file contents"
            ) {
                argument("path", "File path", required = true)

                action { ctx ->
                    val path = ctx.argument("path")
                    val file = File(path)

                    if (!file.exists()) {
                        println(redBold("File not found: $path"))
                        return@action
                    }

                    println(cyanBold("Reading: $path"))
                    println(file.readText())
                }
            }
        }

        group(
            name = "dir",
            description = "Directory operations"
        ) {
            command(
                name = "list",
                description = "List directory contents"
            ) {
                argument("path", "Directory path", required = false, optional = true, default = ".")
                option("l", "long", "Long format", "", false)
                option("a", "all", "Show hidden files", "", false)

                action { ctx ->
                    val path = ctx.argument("path").ifEmpty { "." }
                    val long = ctx.optionBool("long")
                    val all = ctx.optionBool("all")
                    val dir = File(path)

                    if (!dir.isDirectory) {
                        println(redBold("Not a directory: $path"))
                        return@action
                    }

                    println(cyanBold("Listing: $path"))
                    val files = dir.listFiles() ?: emptyArray()

                    files.filter { all || !it.isHidden }
                        .sortedBy { it.name }
                        .forEach { file ->
                            if (long) {
                                val size = if (file.isDirectory) "" else "${file.length()} B"
                                val type = if (file.isDirectory) blueBold("d") else "-"
                                println("$type $size ${file.name}")
                            } else {
                                if (file.isDirectory) {
                                    println(blueBold("${file.name}/"))
                                } else {
                                    println(file.name)
                                }
                            }
                        }
                }
            }
        }
    }

    app.run(args)
}

```

**Usage:**

```bash
$ laret file create hello.txt --content "Hello, World!"
File created: hello.txt
```

## Documentation

### Creating a CLI Application

The `cli` function is the entry point for creating your application:

```kt
val app = cli(
    name = "laret",           // App name (used in help text and completions)
    version = "0.2.1",        // Version string
    description = "App description"
) {
    // Define groups and commands here
}
```

### Command Groups

Organize related commands into groups:

```kt
group(
    name = "file",
    description = "File operations"
) {
    // Define commands here
}
```

### Commands

Define executable commands within groups:

```kt
command(
    name = "create",
    description = "Create a new file"
) {
    // Define arguments, options, and actions
}
```

### Arguments

Positional arguments (required by default):

```kt
argument("path", "File path", required = true)
argument("name", "Optional name", required = false, optional = true, default = "default")
```

**Access in action:**

```kt

action { ctx ->
    val path = ctx.argument("path")
}

```

### Options

Named flags with short and long forms:

```kt

option("c", "content", "File content", "", takesValue = true)
option("f", "force", "Force operation", "", takesValue = false)

```

**Access in action:**

```kt

action { ctx ->
    val content = ctx.option("content")
    val force = ctx.optionBool("force")
    val count = ctx.optionInt("count")
}

```

### Actions

Define command behavior:

```kt

action { ctx ->
    // ctx.argument("name") - Get argument
    // ctx.option("flag") - Get option value
    // ctx.app - Access parent application

    println(greenBold("Success!"))
}

```

### Colored Output

Built-in color helpers with automatic terminal detection:

```kt

println(redBold("Error"))
println(greenBold("Success"))
println(yellowBold("Warning"))
println(blueBold("Info"))
println(cyanBold("Data"))
println(yellowItalic("Note: Something"))
println(redItalic("Deprecated"))

```

Colors automatically disable on unsupported terminals.

### Output Formats (JSON/YAML)

Laret supports multiple output formats for structured data. Use the pluggable output strategy system:

```kt

command(
    name = "list",
    description = "List items"
) {
    option("f", "format", "Output format (json, toml, yaml, plain)", "plain", true)

    action { ctx ->
        val format = ctx.option("format")
        val items = listOf(
            mapOf("name" to "file1.txt", "size" to 1024),
            mapOf("name" to "file2.txt", "size" to 2048)
        )

        val formatter: OutputStrategy = when (format) {
            "json" -> JsonOutput
            "toml" -> TomlOutput
            "yaml" -> YamlOutput
            else -> PlainOutput
        }

        println(formatter.render(items))
    }
}

```

**CLI Usage:**

```bash

$ laret list
file1.txt: 1024 B
file2.txt: 2048 B

$ laret list --format json
[
  {"name": "file1.txt", "size": 1024},
  {"name": "file2.txt", "size": 2048}
]

$ laret list --format yaml
- name: file1.txt
  size: 1024
- name: file2.txt
  size: 2048

```

#### Creating Custom Output Formats

Implement the `OutputStrategy` interface:

```kt

object CsvOutput : OutputStrategy {
    override val name = "csv"

    override fun <T> render(data: T): String = when (data) {
        is List<*> -> data.joinToString(System.lineSeparator()) { renderRow(it) }
        else -> renderRow(data)
    }

    private fun renderRow(row: Any?): String = when (row) {
        is Map<*, *> -> row.values.joinToString(",")
        else -> row.toString()
    }
}

```

Then use it in your command:

```kt

val entries: List<Map<String, Any>> = listOf(
    mapOf("name" to "a.txt", "size" to 12L),
)

val formatter: OutputStrategy = when (format) {
    "csv" -> CsvOutput
    "json" -> JsonOutput
    else -> PlainOutput
}
println(formatter.render(entries))

```

###  Interactive Mode

```bash

$ laret interactive
Laret Interactive Shell. Type 'exit' to quit.
laret> file create test.txt --content "Hello World"
File created: test.txt
laret> file read test.txt
Hello World
laret> dir list --long --format json
[
  {
    "name": ".",
    "size": 4096,
    "isDirectory": true
  },
  {
    "name": "test.txt",
    "size": 12,
    "isDirectory": false
  }
]
laret> exit

```

Keyboard Shortcuts

| Key      | Action                    |
| -------- | ------------------------- |
| ↑/↓      | Previous/next command     |
| Ctrl+R   | Reverse search history    |
| Ctrl+A/E | Start/end of line         |
| Ctrl+U/K | Clear line/backward       |
| Ctrl+W   | Delete word               |
| Tab      | Command/option completion |
| Ctrl+C   | Interrupt current command |
| Ctrl+D   | Exit shell                |

```text

# .laret.yml
output:
  colorized: true
logging:
  level: INFO

```

## Complete Example

```kt

fun main(args: Array<String>) {
    val app = cli(
        name = "laret",
        version = "0.2.1",
        description = "Laret - A Cobra-like CLI framework for Kotlin"
    ) {
        group(
            name = "file",
            description = "File operations"
        ) {
            command(
                name = "create",
                description = "Create a new file"
            ) {
                argument("path", "File path", required = true)
                option("c", "content", "File content", "", true)
                option("f", "force", "Overwrite if exists", "", false)

                action { ctx ->
                    val path = ctx.argument("path")
                    val content = ctx.option("content")
                    val force = ctx.optionBool("force")
                    val file = File(path)

                    if (file.exists() && !force) {
                        println(yellowItalic("File already exists: $path (use --force to overwrite)"))
                        return@action
                    }

                    file.writeText(content)
                    println(greenBold("File created: $path"))
                }
            }

            command(
                name = "read",
                description = "Read file contents"
            ) {
                argument("path", "File path", required = true)

                action { ctx ->
                    val path = ctx.argument("path")
                    val file = File(path)

                    if (!file.exists()) {
                        println(redBold("File not found: $path"))
                        return@action
                    }

                    println(cyanBold("Reading: $path"))
                    println(file.readText())
                }
            }
        }

        group(
            name = "dir",
            description = "Directory operations"
        ) {
            command(
                name = "list",
                description = "List directory contents"
            ) {
                argument("path", "Directory path", required = false, optional = true, default = ".")
                option("l", "long", "Long format", "", false)
                option("a", "all", "Show hidden files", "", false)

                action { ctx ->
                    val path = ctx.argument("path").ifEmpty { "." }
                    val long = ctx.optionBool("long")
                    val all = ctx.optionBool("all")
                    val dir = File(path)

                    if (!dir.isDirectory) {
                        println(redBold("Not a directory: $path"))
                        return@action
                    }

                    println(cyanBold("Listing: $path"))
                    val files = dir.listFiles() ?: emptyArray()

                    files.filter { all || !it.isHidden }
                        .sortedBy { it.name }
                        .forEach { file ->
                            if (long) {
                                val size = if (file.isDirectory) "" else "${file.length()} B"
                                val type = if (file.isDirectory) blueBold("d") else "-"
                                println("$type $size ${file.name}")
                            } else {
                                if (file.isDirectory) {
                                    println(blueBold("${file.name}/"))
                                } else {
                                    println(file.name)
                                }
                            }
                        }
                }
            }
        }
    }

    app.run(args)
}

```

## Shell Completion

Laret can generate completion scripts

### Generate Completion Script

```bash

# Bash
$ laret completion bash > /etc/bash_completion.d/laret

# Zsh
$ laret completion zsh > ~/.zsh_completions/_laret

# PowerShell
$ laret completion powershell > laret_completion.ps1

```

### Auto-Install Completion

```bash

# Install for bash
$ laret completion install bash

# Install for zsh
$ laret completion install zsh

# Install for PowerShell
$ laret completion install powershell

```

### Adding Completion to Your App

```kt

group(
    name = "completion",
    description = "Shell completion"
) {
    command(
        name = "bash",
        description = "Generate bash completion script"
    ) {
        action { ctx ->
            if (ctx.app != null) {
                println(ctx.app.generateCompletion("bash"))
            }
        }
    }

    command(
        name = "install",
        description = "Install completion script"
    ) {
        argument("shell", "Shell type (bash, zsh, or powershell)", required = true)
        action { ctx ->
            val shell = ctx.argument("shell")
            if (ctx.app != null) {
                ctx.app.installCompletion(shell)
            }
        }
    }
}

```

## MCP Server

Laret can expose its command tree as Model Context Protocol tools.
Any MCP-compatible local client can list commands and call them with structured arguments over stdio.

```bash
laret mcp:serve --transport stdio
```

When the server starts, it waits for JSON-RPC messages on stdin. It does not print an interactive prompt.

Generic MCP client configuration:

```json
{
  "mcpServers": {
    "laret": {
      "command": "laret",
      "args": ["mcp:serve", "--transport", "stdio"],
      "env": {
        "LARET_PROFILE": "prod"
      }
    }
  }
}
```

Jar-based configuration:

```json
{
  "mcpServers": {
    "laret": {
      "command": "java",
      "args": [
        "--enable-native-access=ALL-UNNAMED",
        "-jar",
        "<path-to-laret-fat.jar>",
        "mcp:serve"
      ]
    }
  }
}
```

Tools are named with the app, group, and command path, for example `laret.file.create`.

Each tool includes an `impactProfile` with a broad category:
`no_effect`, `read_only`, `local_mutation`, `external_interaction`, or
`undeclared` when the command author has not classified it.
This is descriptive metadata, not an execution policy.
The reserved `capabilityNeeds` list is empty in v1 and has no runtime effect.

Export the provider-neutral command contract as JSON with
`laret schema export --format laret`.
It includes declared input types and impact profiles.
The existing `openai` and `anthropic` formats retain their provider-specific shapes.

Manual protocol check:

```bash
echo '{"jsonrpc":"2.0","method":"initialize","id":1}' | laret mcp:serve
echo '{"jsonrpc":"2.0","method":"tools/list","id":2}' | laret mcp:serve
echo '{"jsonrpc":"2.0","method":"tools/call","id":3,"params":{"name":"laret.file.create","arguments":{"path":"sample.txt","content":"hello"}}}' | laret mcp:serve
```

This implementation is stdio-only, so `curl` is not used until an HTTP/SSE transport is added.

Security note: the MCP server runs with your user permissions; do not expose it to untrusted networks. Stdio is local by default, but any command available in the CLI can be invoked by a connected agent.

Troubleshooting:

| Issue | Check |
|-------|-------|
| Client does not see tools | Run `laret mcp:serve 2>mcp.log` and check stderr for adapter startup or command errors. |
| Tool call returns `-32602` | Required arguments are missing or `arguments` is not a JSON object. |
| Tool call returns `-32000` | The underlying Laret command failed; inspect the returned error text. |

## Command Piping

Laret lets you chain multiple commands together so the output of one becomes the input of the next - similar to Unix pipes.

![Laret Piping Demo](https://ramilkhamatyarov.github.io/laret/assets/piping.gif)

### Basic usage

Use `pipe run` with the `---` separator:

```bash
# Two stages: list a directory, then write the output to a file
$ laret pipe run dir list /tmp --- file create /tmp/listing.txt
```

### Pipe `|` separator

The `|` token is also recognised as a stage separator. In a shell you must quote it so the shell does not interpret it as a native pipe:

```bash
$ laret pipe run echo print hello '|' upper convert
HELLO
```

Chain four commands in a row:

```bash
$ laret pipe run cmd1 group '|' cmd2 group '|' cmd3 group '|' cmd4 group
```

Mixed separators work in a single call:

```bash
$ laret pipe run echo print abc '|' upper convert --- upper convert
ABC
```

### Explicit stdin substitution with `-`

Place `-` as an argument token to inject the previous stage's output at a specific position:

```bash
$ laret pipe run echo print "hello world" '|' upper convert -
HELLO WORLD
```

Without `-`, the carry is fed into the next stage via `System.in` and your command can read it with `CommandPipeline.captureStdin()`.

### Writing a pipeable command

```kt
command(name = "convert", description = "Uppercase input") {
    argument("text", required = false, optional = true, default = "")
    action { ctx ->
        val input = if (ctx.argument("text").isNotEmpty()) {
            ctx.argument("text")
        } else {
            CommandPipeline.captureStdin()   // reads from the pipe
        }
        print(input.uppercase())
    }
}
```

## Live Watch Mode

`watch live` re-runs any Laret command whenever files matching your glob
patterns change - the nodemon / cargo-watch loop. The target command follows a
`--` separator:

```bash
laret watch live ./src \
  --pattern '**/*.kt' \
  --pattern '!**/generated/**' \
  --debounce 200 \
  -- build compile
```

- **Glob patterns** (`--pattern`, repeatable) use NIO glob syntax (`*`, `**`,
  `?`, `{a,b}`, `[a-z]`), matched relative to the watched directory. A `!`
  prefix **excludes**; a file triggers a re-run when it matches at least one
  include and no exclude. With no include patterns, everything is watched.
- **Runs once on start**, then again on each qualifying change.
- **Debounce** (`--debounce <ms>`, default 150) coalesces bursts - a save-all or
  a branch switch - into a single re-run.
- **Supersede in-flight runs**: a new change cancels the previous run before
  starting the next, so runs never overlap.
- **Resilient**: a failing run is reported and watching continues.
  `--max-restarts N` caps total runs (0 = unlimited); `--max-consecutive-failures N`
  stops the session after N back-to-back failures (0 = off).
- **Ctrl-C** stops the session cleanly through the `CancellationScope`, closing
  the watcher and running registered cleanups.
- Under `--dry-run`, the session starts and narrates each would-be run without
  executing it.

Defaults can also live in a `watch` section of the config file; CLI flags take
precedence:

```yaml
# .laret.yml
watch:
  debounce-ms: 200
  patterns:
    - "**/*.kt"
    - "!**/build/**"
  max-restarts: 0
  max-consecutive-failures: 5
```

## Dry Run

Pass the global `--dry-run` flag to preview any command without touching the disk. Side-effecting
operations (`file create`, `file delete`, `dir create`, `completion man --output`) route through a
`LaretFileSystem` abstraction: in a dry run the real filesystem is swapped for one that **narrates**
what *would* happen to stderr and performs no writes. Reads still work normally. Dry runs are never
recorded in command history and never push an undo entry, so framework state stays untouched.

![Laret Dry Run Demo](https://ramilkhamatyarov.github.io/laret/assets/dry-run.gif)

```bash
$ laret file create notes.txt --content "hello" --dry-run
[DRY-RUN] Would write 5 bytes to notes.txt

$ laret file delete notes.txt --dry-run
[DRY-RUN] Would delete notes.txt
```

Because the interception lives in `ctx.fs`, command actions never branch on a dry-run flag - accidental
side-effects are structurally impossible rather than something a reviewer must catch:

```kt
action { ctx ->
    // Swapped for DryRunFileSystem automatically when --dry-run is present.
    ctx.fs.writeText(ctx.argument("path"), content)
}
```

> There is no `-n` shorthand - `--dry-run` is spelled out so it never collides with command-specific
> short flags (e.g. `events --max-events`). Piped stages still execute for real, so `pipe run … --dry-run`
> prints a warning that stdout interception makes dry-run piping unreliable.

## Did You Mean? (Typo Suggestions)

Mistyped a group, command, or flag? Laret suggests the closest match using a
Damerau-Levenshtein edit distance (which counts an adjacent swap like
`craete` → `create` as a single typo), ranked and capped so short inputs only
match near-exact names.

```bash
$ laret fil create notes.txt
Group not found: fil
Did you mean 'file'?

$ laret file creat notes.txt
Error: Command not found: creat
Did you mean one of: create, read?

$ laret file create notes.txt --focre
Unknown flag '--focre'. Did you mean '--force'?   # warning only - the command still runs
```

Unknown flags are **warnings**, not errors: the command still executes and the
exit code is unchanged, so existing scripts keep working.

### Interactive correction

Pass the global `--fix` flag to opt into interactive correction. When the input
is a single edit away from exactly one name and you're on a terminal, Laret
asks before running the corrected command:

```bash
$ laret file creat notes.txt --fix
Did you mean 'create'? [Y/n] y
# runs: laret file create notes.txt
```

Without `--fix`, or in a non-interactive shell (scripts, CI), Laret never
prompts and never auto-runs - corrections always require explicit consent.

### Disabling suggestions

Set `LARET_NO_SUGGEST` (to any non-empty value) to suppress suggestions and keep
a stable, minimal error string:

```bash
$ LARET_NO_SUGGEST=1 laret fil create notes.txt
Group not found: fil
```

## Argument & Option Validation

Attach declarative validators to arguments and options with a trailing
`validate` block, so rules live next to the declaration they constrain.
Cross-field rules are declared at command level:

```kotlin
command(name = "run") {
    argument("port", "Port number") { range(1, 65535) }
    option("e", "email", "Contact email", "", true) { regex("^[^@]+@[^@]+\\.[^@]+$") }
    option("f", "format", "Output format", "", true) { oneOf("json", "yaml", "text") }
    option("i", "input", "Input file", "", true) { fileExists() }
    option("j", "json", "JSON output", "", false)
    option("y", "yaml", "YAML output", "", false)

    mutuallyExclusive("json", "yaml")

    action { ctx -> println("port=" + ctx.argument("port")) }
}
```

### Built-in validators

| Validator | Rule |
|---|---|
| `regex(pattern)` | value matches the pattern |
| `min(n)` / `max(n)` | numeric lower / upper bound |
| `range(min, max)` | numeric range, inclusive |
| `minLength(n)` / `maxLength(n)` | string length bound |
| `oneOf("a", "b")` | value is one of the listed choices |
| `notBlank()` | value is not empty or whitespace |
| `fileExists()` | value names an existing file |
| `dirExists()` | value names an existing directory |
| `custom(message) { predicate }` | any rule you like |
| `mutuallyExclusive("a", "b")` | at most one of these options (command level) |

Every built-in takes an optional `message` that overrides the default text:

```kotlin
option("v", "version", "Version tag") { regex("^v\\d+$", message = "use vN form") }
```

### Behavior

All validators run and **every** failure is reported in one pass, followed by
the command help, with exit code 1:

```bash
$ laret check run abc --email bad --format xml
Invalid value for argument 'port': must be a number
Invalid value for option '--email': must match ^[^@]+@[^@]+\.[^@]+$
Invalid value for option '--format': must be one of: json, yaml, text
```

Validation runs after parsing and before `preExecute`, so an invalid invocation
never reaches middleware or your action.

Validators skip blank values, so a rule on an optional flag does not fire when
that flag is unset. `notBlank()` opts in and still fires on blanks, and a
missing required argument is already caught by the required-argument check.

`mutuallyExclusive` fires only when two or more of its options are explicitly
supplied on the command line, not when their defaults happen to coincide.

Built-in messages are localized through the `validation.*` keys in
`messages.properties` and `messages_es.properties`. A message you pass yourself
is used literally.

```bash
$ LARET_LOCALE=es laret check run 99999
Valor invalido para el argumento 'port': debe ser un numero entre 1 y 65535
```

## 12Factor Configuration

Laret resolves command configuration with predictable Cobra/Viper-style precedence:
defaults < config files < environment variables < CLI flags. Profile-specific files such as
`.laret.dev.yml` or `.laret.prod.toml` are selected with `--profile`, falling back to base
`.laret.yml`, `.laret.toml`, or `.laret.json` files when a profile file is missing.

```bash
LARET_DIR_FORMAT=json laret --profile dev dir list /tmp --format plain
```

Command actions can read resolved values from `ctx.config`, for example
`ctx.config.getString("dir.format")`.

Library consumers can inspect value provenance with `app.explainConfig("dir.format")`.
The result includes the normalized key, winning value, and candidates ordered from
CLI flags through environment and file values to defaults. Sources identify the
selected file, exact environment variable, flag, or default. Explanations are explicit
and can include sensitive configuration values; avoid logging or sharing them.

File discovery is consistent for application and command configuration: an explicit
path is considered first, then profile files, then base files. Within each group the
working directory precedes the home directory, and extensions are checked in the order
`.yml`, `.yaml`, `.toml`, `.json`. A profile file replaces the base file; values are
not merged.

Use `config explain --key watch.debounce-ms` to see the winning value and every
available source, or add `--format json` for structured output. Use `config check
--profile dev` to validate a profile without starting with invalid settings.
Unlike other commands, which fall back to the next candidate file, `config check`
fails when the `--config` file or the `--profile` it was asked for does not exist.
Committed development and production profiles are checked by `gradle check`.
Configuration reports can contain sensitive values and should not be shared publicly.

#### Programmatic API

```kt
val pipeline = CommandPipeline(app)

// Split a token array into stages
val stages = pipeline.splitStages(
    arrayOf("echo", "print", "hello", "|", "upper", "convert")
)

// Execute and get the final output
val result = pipeline.execute(stages)  // returns "HELLO"
```

## Sidecar Plugins

Laret can install verified external executables as top-level commands. Plugins are stored in `~/.laret/plugins` by default; use `--plugin-dir` or `LARET_PLUGIN_DIR` to select additional directories.

```bash
laret plugin install formatter \
  --url https://example.org/formatter \
  --sha256 <64-hex-character-sha256>
laret plugin list
laret formatter input.txt
laret plugin remove formatter --force
```

Installation accepts HTTPS URLs only, follows HTTPS redirects, verifies the required SHA-256 digest, and writes executable and TOML metadata files transactionally. Existing names require `--force` for replacement. Built-in commands always take precedence over plugins.

Each installed plugin has a `<name>.toml` metadata file containing its name, source URL, digest, and installation timestamp. Laret verifies the executable digest before every run. Invalid and shadowed entries are shown by `laret plugin list` and are not executed.

Sidecars inherit the parent environment. Laret overrides `LARET_PLUGIN_NAME`, `LARET_DRY_RUN`, and `LARET_PROFILE`. The sidecar receives standard input, output, and error streams directly and its exit code is returned by Laret.

The [managed sidecar manifest](docs/managed-sidecar-manifest.md) documents a
format under development. It is not an alternative CLI installation method yet.

## Benchmarks

Laret is measured against Cobra (Go), clap (Rust) and picocli (Java) on the work
a CLI framework does after start-up: fanning out thousands of concurrent tasks,
coalescing an event storm into one run, streaming 100,000 lines through a
three-stage pipeline, and shutting 500 busy workers down cleanly on a signal.
Every target implements the same four commands with the same flags, and the
harness pins each process to the same cores and reads exact wall clock and peak
memory from the kernel.

In the November 22 run, Laret native was ahead of picocli on nine of ten
reported metrics and level on one. Its peak memory usage was 5.2 to 7.5 times
Cobra's across the four scenarios. These measurements do not isolate cold startup.

The full tables, the targets Laret native is held to, and how to reproduce every
number are in [docs/benchmarks.md](docs/benchmarks.md).

## Project Structure

```

src/main/kotlin/io/github/laretframework/
├── core/                          # Framework engine
│   ├── CliApp.kt                  # Application entry point and dispatch
│   ├── CommandContext.kt          # Execution context (args, options, fs, scope)
│   ├── CommandRunner.kt           # Resolution, validation, middleware chain
│   ├── CommandValidator.kt        # Runs declared argument/option validators
│   ├── CommandPipeline.kt         # Stage-based command piping (--- and |)
│   ├── CancellationScope.kt       # SIGINT/SIGTERM cleanup registry
│   ├── Middleware.kt              # Middleware interface + chain
│   ├── MiddlewareRegistry.kt      # Priority and scope resolution
│   ├── MiddlewareListCommand.kt   # Renders `middleware list`
│   ├── Suggester.kt               # "Did you mean?" ranking
│   ├── EditDistance.kt            # Damerau-Levenshtein distance
│   ├── Localization.kt            # i18n facade (ResourceBundle)
│   ├── FlagPersistence.kt         # Persistent flag resolution
│   ├── ParallelDispatcher.kt      # Concurrent command execution
│   ├── CommandHistory.kt          # History and replay
│   ├── UndoManager.kt             # Undo/redo stack
│   └── HelpFormatter.kt           # Help and error rendering
├── dsl/                           # Builder DSL
│   ├── LaretDsl.kt                # cli {} entry point
│   ├── CliBuilder.kt              # App builder
│   ├── GroupBuilder.kt            # Group builder
│   └── CommandBuilder.kt          # Command builder
├── model/                         # Data classes
│   ├── Command.kt
│   ├── CommandGroup.kt
│   ├── Argument.kt
│   ├── Option.kt
│   ├── Validation.kt              # Validator DSL (regex, range, oneOf, ...)
│   └── fs/                        # FileSystem abstraction (powers --dry-run)
│       ├── LaretFileSystem.kt     # Side-effect interface
│       ├── RealFileSystem.kt      # Performs real disk I/O
│       └── DryRunFileSystem.kt    # Narrates writes, never mutates
├── output/                        # Output strategies
│   ├── OutputStrategy.kt          # Strategy interface + registry
│   ├── OutputFormat.kt            # Jackson-backed serializers
│   ├── JsonOutput.kt
│   ├── YamlOutput.kt
│   ├── TomlOutput.kt
│   ├── PlainOutput.kt
│   └── TableOutput.kt
├── completion/                    # Shell completion and man pages
│   ├── generators/                # Bash, Zsh, PowerShell generators
│   ├── completers/                # Static, enum, file completers
│   └── template/                  # Template engine and contexts
├── config/                        # Configuration loading
│   ├── model/                     # AppConfig, WatchConfig, ...
│   ├── registry/                  # 12-factor precedence resolution
│   └── validator/                 # Config validation
├── doc/                           # Documentation generation
│   ├── generators/                # Markdown and man output
│   ├── prose/                     # Prose providers
│   └── validation/                # Link and content validation
├── plugin/                        # Sidecar plugins
│   ├── model/                     # Plugin metadata and config
│   ├── install/                   # Verified HTTPS install
│   └── runtime/                   # Discovery and execution
├── scaffold/                      # Project scaffolding (`new project`)
│   ├── generator/
│   ├── model/
│   ├── template/
│   └── wizard/
├── watch/                         # Filesystem watching
│   ├── DirectoryWatcher.kt        # NIO WatchService event loop
│   ├── GlobMatcher.kt             # Include/exclude glob filtering
│   └── LiveWatchSession.kt        # Debounced re-run orchestration
├── stats/                         # Command metrics
├── diff/                          # LCS diff engine and formatters
├── update/                        # Self-update
├── ui/                            # Colors, prompts, progress bars
└── example/                       # Demo application
    ├── Main.kt                    # Wires every command group
    ├── LoggingMiddleware.kt
    └── AuditMiddleware.kt
```

## Design Philosophy

Laret is inspired by [Cobra](https://github.com/spf13/cobra) (Go) and aims to bring similar simplicity and power to Kotlin CLI applications:

1. **Declarative DSL** - Express CLI structure naturally
2. **Type Safety** - Leverage Kotlin's type system
3. **Minimal Dependency Surface** - JLine for readline, Jackson for JSON/YAML/TOML, Mordant for terminal rendering; no runtime reflection under GraalVM Native Image
4. **Beautiful Output** - Colors and formatting out of the box
5. **Flexible Output** - Multiple formats for different use cases
6. **Developer Experience** - Make CLI building enjoyable

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## Installation

Laret publishes under the `io.github.laretframework` namespace. Until the first
release lands on Maven Central, resolve it from JitPack using the fallback
coordinates shown after each snippet.

### Gradle (Kotlin DSL)

```kts

dependencies {
    implementation("io.github.laretframework:laret:0.2.1")
}

```

JitPack fallback (add `maven("https://jitpack.io")` to `repositories`):

```kts

dependencies {
    implementation("com.github.RamilKhamatyarov:laret:0.2.1")
}

```

### Gradle (Groovy)

```gradle

dependencies {
    implementation 'io.github.laretframework:laret:0.2.1'
}

```

### Maven

```xml

<dependency>
    <groupId>io.github.laretframework</groupId>
    <artifactId>laret</artifactId>
    <version>0.2.1</version>
</dependency>

```

## Building Native Image

Laret supports **GraalVM Native Image** compilation for ultra-fast startup times and minimal memory footprint.

### Setup Gradle Native Image Plugin

Add the GraalVM Native Image plugin to your `build.gradle.kts`:

```kts

plugins {
    kotlin("jvm") version "2.4.10"
    id("org.graalvm.buildtools.native") version "1.1.12"
}

graalvmNative {
    binaries {
        create("windows") {
            imageName.set("laret")
            mainClass.set("io.github.laretframework.example.MainKt")
            buildArgs.add("--no-fallback")
            buildArgs.add("-Ob")
        }

        create("linux") {
            imageName.set("laret")
            mainClass.set("io.github.laretframework.example.MainKt")
            buildArgs.add("--no-fallback")
            buildArgs.add("-Ob")
        }
    }
}

```

### Build Native Executable

```bash

# Build native image
./gradlew nativeCompile

# The executable will be in build/native/nativeCompile/
./build/native/nativeCompile/laret --help

```

### Example Build Configuration

Complete `build.gradle.kts` for native image:

```kts

plugins {
    kotlin("jvm") version "2.4.10"
    application
    id("org.graalvm.buildtools.native") version "1.1.12"
}

kotlin {
    jvmToolchain(25)
}

application {
    mainClass.set("io.github.laretframework.examples.MainKt")
}

graalvmNative {
    binaries {
        create("windows") {
            imageName.set("laret")
            mainClass.set("io.github.laretframework.example.MainKt")
            buildArgs.add("--no-fallback")
            buildArgs.add("-Ob")
        }

        create("linux") {
            imageName.set("laret")
            mainClass.set("io.github.laretframework.example.MainKt")
            buildArgs.add("--no-fallback")
            buildArgs.add("-Ob")
        }
    }
}

```

### Distribution

```bash

# Build optimized native binary
./gradlew nativeCompile

# Distribute single executable
cp build/native/nativeCompile/laret /usr/local/bin/

# Or create installation package
tar -czf laret-linux-x64.tar.gz -C build/native/nativeCompile laret

```

## Self-Update

The native binary can update itself from [GitHub Releases](https://github.com/RamilKhamatyarov/laret/releases) - no package manager needed.

### Check for Updates

```bash

laret update check

# Current version: 0.2.1
# Latest release : 0.3.0
# Update available. Run: laret update run

```

### Install the Latest Release

```bash

# Download, verify, and install the newest version
laret update run

# Reinstall even when already up to date
laret update run --force

```

### How It Works

1. Queries the GitHub Releases API for the latest tag and picks the binary matching your OS and architecture (`linux-x86_64`, `macos-x86_64`, `macos-aarch64`, `windows-x86_64`).
2. Downloads the binary next to the current executable and verifies its **SHA-256 checksum** against the release's `SHA256SUMS.txt` - a corrupted download never replaces a working binary.
3. Renames the running executable to `laret.old` (allowed even on Windows, where a running `.exe` cannot be deleted) and atomically moves the new binary into place. If anything fails mid-swap, the previous binary is restored.
4. The leftover `laret.old` is cleaned up automatically on the next launch.

The new version takes effect on the next run.

### Notes

- Self-update only works for the **native binary**. Running via `gradle run` or a JAR fails with a clear message instead of touching the JVM.
- An update is only offered when the release is strictly newer (`0.2.0-SNAPSHOT < 0.2.0 < 0.2.1`); use `--force` to override.
- Set the `GITHUB_TOKEN` environment variable to avoid GitHub API rate limits in CI or behind shared IPs.

## Docker

```bash

# compile native laret binary file
docker build -f Dockerfile.builder -t laret-builder .

# copy the laret binary file to current directory
docker create --name temp-builder laret-builder
docker cp temp-builder:/build/build/native/nativeCompile/laret ./build/native/nativeCompile/
docker rm temp-builder

```

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

- Inspired by [Cobra](https://github.com/spf13/cobra) (Go)
