# Rendering fixture

| Argument | Meaning |
| --- | --- |
| path | File path |

!!! note
    An argument belongs to a command.

??? details "Syntax"
    The command follows its group.

=== "Shell"

    ```sh
    laret file create --help
    ```

=== "PowerShell"

    ```powershell
    laret file create --help
    ```

The group selects a command; the command consumes its arguments.

```mermaid
flowchart LR
    group --> command --> arguments
```
