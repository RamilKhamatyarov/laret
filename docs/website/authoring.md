# Authoring command documentation

Edit `src/main/resources/docs/{en,es}/<group>/<command>.md`, not generated
Markdown. Use `laret doc scaffold --lang en` and repeat for `es` to create
only the missing files. Review both translations before submitting them.

Put related command IDs in the YAML `see_also` list (for example
`laret-file-read`). The generator resolves the whole ID against visible
commands in the current locale. A fragment such as `laret-file-read#options`
must exist on that page.

For a standalone guide, run
`laret doc guide quick-start --lang en --output-dir src/main/resources/docs`
and repeat for Spanish. Register `guides/quick-start.md` once in
`src/main/resources/docs/guides.list`; both localized pages are required.

Run `laret doc check` at the repository root. It checks both source locales,
links and orphaned pages without generating output. Use `--source-dir` to
check a different tree or `--lang es` for one locale. Ordinary library
generation retains its non-strict fallback. CI exercises scaffold and guide
idempotence on a temporary copy; the source coverage check operates on the
unmodified checkout.

The Pages build passes `docs/website/mkdocs.yml.in` to `doc generate` as
`--site-template` and builds the resulting configuration beside the `docs/`
tree. Edit this template to change site settings or reference categories.
