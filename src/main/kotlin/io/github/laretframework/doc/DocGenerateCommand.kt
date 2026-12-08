package io.github.laretframework.doc

import io.github.laretframework.core.CliApp
import io.github.laretframework.doc.generators.GroffDocGenerator
import io.github.laretframework.doc.generators.MarkdownDocGenerator
import io.github.laretframework.doc.generators.SiteConfigTemplate
import io.github.laretframework.doc.prose.ProseProvider
import io.github.laretframework.doc.prose.ResourceProseProvider
import io.github.laretframework.doc.validation.DocValidator
import io.github.laretframework.doc.validation.ValidationReport
import io.github.laretframework.model.visible
import io.github.laretframework.ui.yellowBold
import java.nio.file.Files
import java.nio.file.Path

/**
 * Raised by [DocGenerateCommand] in `--strict` mode when documentation fails
 * validation.  Carries every problem so CI logs show all of them at once.
 */
class DocValidationException(val problems: List<String>) :
    RuntimeException("Documentation validation failed:\n" + problems.joinToString("\n") { "  - $it" })

/**
 * Orchestrates documentation generation for `laret doc generate`.
 *
 * This is the **only** layer that performs file I/O: it selects a pure
 * [DocGenerator] for the requested [DocFormat], fans out over the requested
 * language(s), then writes the resulting [DocFile]s under the output directory.
 *
 * Usage: `laret doc generate --format <md|man> --lang <en|es|all> --output-dir <path> [--strict] [--include-hidden]`.
 */
class DocGenerateCommand(private val app: CliApp) {

    /**
     * Generate and write documentation.
     *
     * @param format        Output format (Markdown or man pages).
     * @param lang          Language tag, or [ALL] to emit every supported language.
     * @param outputDir     Directory under which [DocFile.relativePath]s are written.
     * @param provider      Prose source (overridable for tests).
     * @param strict        Fail-fast on missing prose files, broken `see_also`
     *                      links, or orphaned `.md` files (for CI/CD).
     * @param includeHidden Document hidden commands too (marked INTERNAL in the output).
     * @return The list of files actually written, in generation order.
     * @throws DocValidationException in [strict] mode when validation fails.
     */
    fun run(
        format: DocFormat,
        lang: String,
        outputDir: Path,
        provider: ProseProvider = ResourceProseProvider(),
        strict: Boolean = false,
        includeHidden: Boolean = false,
    ): List<Path> = generate(format, lang, outputDir, provider, strict, includeHidden, null)

    fun runForSite(
        template: Path,
        outputDir: Path,
        strict: Boolean = false,
        includeHidden: Boolean = false,
    ): List<Path> =
        generate(DocFormat.MARKDOWN, ALL, outputDir, ResourceProseProvider(), strict, includeHidden, template)

    fun check(sourceDir: Path, lang: String = ALL): ValidationReport {
        require(lang == ALL || lang in SUPPORTED_LANGUAGES) { "Unsupported documentation language: $lang" }
        require(Files.isDirectory(sourceDir)) { "Missing documentation source directory: $sourceDir" }
        val provider = ResourceProseProvider(sourceDir)
        val languages = resolveLanguages(DocFormat.MARKDOWN, lang)
        val generator = MarkdownDocGenerator(provider)
        val guides = provider.guideFiles(languages)
        val files = languages.flatMap { generator.generate(app, it) } + guides
        val missingGuides = languages.flatMap { locale ->
            provider.guides.map { "$locale/$it" }.filter { path -> guides.none { it.relativePath == path } }
        }
        return DocValidator.validate(files, crossPageAnchors = true) +
            ValidationReport(errors = collectProblems(languages, provider, false, exact = true)) +
            ValidationReport(errors = missingGuides.map { "missing guide: docs/$it" })
    }

    private fun generate(
        format: DocFormat,
        lang: String,
        outputDir: Path,
        provider: ProseProvider,
        strict: Boolean,
        includeHidden: Boolean,
        template: Path?,
    ): List<Path> {
        val languages = resolveLanguages(format, lang)

        val generator: DocGenerator = when (format) {
            DocFormat.MARKDOWN -> MarkdownDocGenerator(provider)
            DocFormat.MAN -> GroffDocGenerator(provider)
        }

        val files = languages
            .flatMap { generator.generate(app, it, includeHidden) }
            .distinctBy { it.relativePath }
            .toMutableList()

        if (generator is MarkdownDocGenerator) {
            val guides = (provider as? ResourceProseProvider)?.guideFiles(languages).orEmpty()
            files += guides
            files += if (template == null) {
                generator.mkdocsYaml(app, languages)
            } else {
                DocFile("mkdocs.yml", SiteConfigTemplate.render(app, template, outputDir, guides))
            }
        }

        var report = DocValidator.validate(files)
        if (strict) {
            report += ValidationReport(errors = collectProblems(languages, provider, includeHidden))
        }

        report.warnings.forEach { System.err.println(yellowBold("[doc] warning: $it")) }
        if (strict && report.hasErrors) throw DocValidationException(report.errors)

        report.errors.forEach { System.err.println(yellowBold("[doc] warning: $it")) }

        return files.map {
            val dir = if (template != null && it.relativePath != "mkdocs.yml") outputDir.resolve("docs") else outputDir
            write(dir, it)
        }
    }

    /**
     * Man pages are language-neutral (flat `man1/`), so they are emitted once.
     * Markdown fans out: [ALL] expands to every supported language.
     */
    private fun resolveLanguages(format: DocFormat, lang: String): List<String> = when {
        format == DocFormat.MAN -> listOf(
            if (lang == ALL || lang.isBlank()) ResourceProseProvider.FALLBACK_LANG else lang,
        )

        lang == ALL -> SUPPORTED_LANGUAGES

        else -> listOf(lang)
    }

    /** Collects every strict-mode problem so they can be reported together. */
    private fun collectProblems(
        languages: List<String>,
        provider: ProseProvider,
        includeHidden: Boolean,
        exact: Boolean = false,
    ): List<String> {
        val problems = mutableListOf<String>()
        val references = CommandReferences(app, includeHidden)

        languages.forEach { lang ->
            app.groups.visible(includeHidden).forEach { group ->
                group.commands.filter { includeHidden || !it.hidden }.forEach { command ->
                    if (!provider.exists(group.name, command.name, lang)) {
                        problems += "missing prose: docs/$lang/${group.name}/${command.name}.md"
                    } else if (exact && provider is ResourceProseProvider &&
                        !provider.hasExactProse(lang, group.name, command)
                    ) {
                        problems += "invalid prose: docs/$lang/${group.name}/${command.name}.md"
                    }
                    provider.resolve(group.name, command, lang).seeAlso
                        .filter { it.isNotBlank() && references.link(group.name, it) == null }
                        .forEach { problems += "broken see_also '$it' in docs/$lang/${group.name}/${command.name}.md" }
                }
            }
        }

        if (provider is ResourceProseProvider) {
            provider.findOrphans(app, languages).forEach { problems += "orphaned doc: $it" }
        }
        return problems
    }

    private fun write(outputDir: Path, docFile: DocFile): Path {
        val target = outputDir.resolve(docFile.relativePath)
        target.parent?.let { Files.createDirectories(it) }
        Files.writeString(target, docFile.content, Charsets.UTF_8)
        return target
    }

    companion object {
        const val ALL = "all"

        /** Languages emitted by `--lang all`, aligned with the repo's i18n bundles. */
        val SUPPORTED_LANGUAGES = listOf("en", "es")
    }
}
