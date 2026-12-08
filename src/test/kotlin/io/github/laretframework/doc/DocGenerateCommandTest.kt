package io.github.laretframework.doc

import com.fasterxml.jackson.databind.ObjectMapper
import com.fasterxml.jackson.dataformat.yaml.YAMLFactory
import io.github.laretframework.core.CliApp
import io.github.laretframework.doc.generators.SiteConfigTemplate
import io.github.laretframework.doc.prose.Prose
import io.github.laretframework.doc.prose.ProseProvider
import io.github.laretframework.model.Command
import io.github.laretframework.model.CommandGroup
import io.mockk.every
import io.mockk.mockk
import org.junit.jupiter.api.DisplayName
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.nio.file.Files
import java.nio.file.Path
import kotlin.test.assertEquals
import kotlin.test.assertTrue

@DisplayName("DocGenerateCommand")
class DocGenerateCommandTest {

    @TempDir
    lateinit var outputDir: Path

    private val app = CliApp(
        name = "laret",
        version = "1.0.0",
        groups = listOf(
            CommandGroup(
                name = "file",
                commands = listOf(Command(name = "create", description = "Create a new file")),
            ),
        ),
    )

    private val provider: ProseProvider = mockk {
        every { resolve(any(), any(), any()) } returns Prose(
            title = "Create",
            summary = "Create a file.",
            synopsis = null,
            examples = emptyList(),
            seeAlso = emptyList(),
            body = "Body.",
        )
    }

    @Test
    fun test_markdown_generation_writes_files_to_disk() {
        val written = DocGenerateCommand(app).run(DocFormat.MARKDOWN, "en", outputDir, provider)

        val commandPage = outputDir.resolve("en/file/create.md")
        assertTrue(written.contains(commandPage))
        assertTrue(Files.exists(commandPage))
        assertTrue(Files.exists(outputDir.resolve("mkdocs.yml")), "mkdocs.yml must be generated for Markdown")
        assertTrue(Files.exists(outputDir.resolve("en/index.md")))
    }

    @Test
    fun test_site_template_quotes_navigation_and_resolves_paths_from_generated_config() {
        val name = "read: 'value'"
        val group = CommandGroup(name = "tools", commands = listOf(Command(name)))
        val app = CliApp(name = "laret", groups = listOf(group))
        val source = Files.createDirectories(outputDir.resolve("template folder"))
        val template = Files.writeString(
            source.resolve("site.in"),
            "asset: @resource(logo.svg)@\nnav:\n  - Reference: @groups(*)@\n",
        )
        val site = outputDir.resolve("built site")
        val config = SiteConfigTemplate.render(app, template, site)
        val parsed = ObjectMapper(YAMLFactory()).readTree(config)

        assertEquals("tools/$name.md", parsed.at("/nav/0/Reference/0/tools/1")[name].asText())
        assertEquals(source.resolve("logo.svg"), site.resolve(parsed["asset"].asText()).normalize())
    }

    @Test
    fun test_site_navigation_lists_each_registered_guide_once_for_both_locales() {
        val template = Files.writeString(
            outputDir.resolve("site.in"),
            "nav:\n  - Guide:\n      @guides@\n  - Reference: @groups(*)@\n",
        )
        val guides = listOf(DocFile("en/guides/start.md", "# Start"), DocFile("es/guides/start.md", "# Inicio"))
        val config = SiteConfigTemplate.render(app, template, outputDir, guides)
        val nav = ObjectMapper(YAMLFactory()).readTree(config)["nav"]
        assertEquals(listOf("guides/start.md"), nav.at("/0/Guide").map { it.asText() })
        assertEquals("file/create.md", nav.at("/1/Reference/0/file/1/create").asText())
    }

    @Test
    fun test_site_generation_writes_one_config_outside_the_localized_content_tree() {
        val written = DocGenerateCommand(app).runForSite(Path.of("docs/website/mkdocs.yml.in"), outputDir)

        assertEquals(listOf(outputDir.resolve("mkdocs.yml")), written.filter { it.fileName.toString() == "mkdocs.yml" })
        assertTrue(outputDir.resolve("docs/en/file/create.md") in written)
        assertTrue(outputDir.resolve("docs/es/file/create.md") in written)
    }

    @Test
    fun test_man_generation_writes_flat_man1_tree() {
        DocGenerateCommand(app).run(DocFormat.MAN, "en", outputDir, provider)

        assertTrue(Files.exists(outputDir.resolve("man1/laret-file-create.1")))
    }

    @Test
    fun test_lang_all_fans_out_markdown_over_supported_languages() {
        DocGenerateCommand(app).run(DocFormat.MARKDOWN, DocGenerateCommand.ALL, outputDir, provider)

        assertTrue(Files.exists(outputDir.resolve("en/file/create.md")))
        assertTrue(Files.exists(outputDir.resolve("es/file/create.md")))
    }

    @Test
    fun test_strict_mode_fails_on_missing_prose_file() {
        every { provider.exists(any(), any(), any()) } returns false

        val error = runCatching {
            DocGenerateCommand(app).run(DocFormat.MARKDOWN, "en", outputDir, provider, strict = true)
        }.exceptionOrNull()

        assertTrue(error is DocValidationException)
        assertTrue(error.problems.any { it.contains("missing prose") })
    }

    @Test
    fun test_strict_mode_fails_on_broken_see_also_link() {
        every { provider.exists(any(), any(), any()) } returns true
        every { provider.resolve(any(), any(), any()) } returns Prose(
            title = "Create",
            summary = "Create a file.",
            synopsis = null,
            examples = emptyList(),
            seeAlso = listOf("laret-file-nonexistent"),
            body = "Body.",
        )

        val error = runCatching {
            DocGenerateCommand(app).run(DocFormat.MARKDOWN, "en", outputDir, provider, strict = true)
        }.exceptionOrNull()

        assertTrue(error is DocValidationException)
        assertTrue(error.problems.any { it.contains("broken see_also") })
    }

    @Test
    fun test_strict_mode_fails_on_broken_internal_link_in_prose_body() {
        every { provider.exists(any(), any(), any()) } returns true
        every { provider.resolve(any(), any(), any()) } returns Prose(
            title = "Create",
            summary = "Create a file.",
            synopsis = null,
            examples = emptyList(),
            seeAlso = emptyList(),
            body = "See [the missing page](nope.md) for details.",
        )

        val error = runCatching {
            DocGenerateCommand(app).run(DocFormat.MARKDOWN, "en", outputDir, provider, strict = true)
        }.exceptionOrNull()

        assertTrue(error is DocValidationException)
        assertTrue(error.problems.any { it.contains("broken link") })
    }

    @Test
    fun test_strict_mode_passes_when_files_present_and_links_valid() {
        every { provider.exists(any(), any(), any()) } returns true

        val written = DocGenerateCommand(app).run(DocFormat.MARKDOWN, "en", outputDir, provider, strict = true)

        assertTrue(written.isNotEmpty())
    }

    @Test
    fun test_lang_all_emits_man_pages_once() {
        val written = DocGenerateCommand(app).run(DocFormat.MAN, DocGenerateCommand.ALL, outputDir, provider)

        assertEquals(1, written.size)
    }
}
