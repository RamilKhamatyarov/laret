package io.github.laretframework.doc

import io.github.laretframework.core.CliApp
import io.github.laretframework.model.Command
import io.github.laretframework.model.CommandGroup
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.nio.file.Files
import java.nio.file.Path
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class DocCheckTest {
    @TempDir
    lateinit var root: Path

    private val app = CliApp(name = "demo", groups = listOf(CommandGroup("tool", commands = listOf(Command("run")))))

    private fun write(path: String, text: String) {
        val file = root.resolve(path)
        Files.createDirectories(file.parent)
        Files.writeString(file, text)
    }

    private fun snapshot() = Files.walk(root).use { paths ->
        paths.toList().associate { it to if (Files.isRegularFile(it)) Files.readAllBytes(it).toList() else null }
    }

    @Test
    fun valid_localized_sources_and_registered_guide_are_checked_without_writing() {
        write("guides.list", "guides/start.md\n")
        for (locale in listOf("en", "es")) {
            write("$locale/tool/run.md", "[Guide](../guides/start.md#introduccion)")
            write("$locale/guides/start.md", "# Introducción\n\n[Command](../tool/run.md#synopsis)")
        }
        val before = snapshot()
        val report = DocGenerateCommand(app).check(root)
        assertEquals(emptyList(), report.errors)
        assertEquals(before, snapshot())
    }

    @Test
    fun missing_translation_bad_targets_and_orphans_are_reported_together_without_writes() {
        write("en/tool/run.md", "---\nsee_also: [demo-missing]\n---\n[Bad](run.md#absent)")
        write("en/guides/stray.md", "# Not registered")
        val before = snapshot()
        val problems = DocGenerateCommand(app).check(root).errors
        assertTrue(problems.any { "missing prose: docs/es/tool/run.md" in it })
        assertTrue(
            listOf("demo-missing", "run.md#absent", "orphaned doc: docs/en/guides/stray.md").all { problem ->
                problems.any { problem in it }
            },
        )
        assertEquals(before, snapshot())
    }
}
