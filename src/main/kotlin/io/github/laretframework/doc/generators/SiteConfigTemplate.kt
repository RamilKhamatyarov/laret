package io.github.laretframework.doc.generators

import com.fasterxml.jackson.databind.node.JsonNodeFactory
import io.github.laretframework.core.CliApp
import io.github.laretframework.doc.DocFile
import io.github.laretframework.model.CommandGroup
import io.github.laretframework.model.visible
import java.nio.file.Path

internal object SiteConfigTemplate {
    private val category = Regex("""(\s*- .+: )@groups\(([^()]*)\)@""")
    private val resource = Regex("""@resource\(([^()]+)\)@""")
    private val json = JsonNodeFactory.instance

    fun render(app: CliApp, template: Path, outputDir: Path, guides: List<DocFile> = emptyList()): String {
        val groups = app.groups.visible().associateBy { it.name }.toMutableMap()
        val root = template.toAbsolutePath().normalize().parent
        val base = outputDir.toAbsolutePath().normalize()
        val lines = template.toFile().readLines()
        val rendered = lines.mapNotNull { line ->
            if (line.trim() == "@guides@") {
                val indent = line.takeWhile { it == ' ' }
                return@mapNotNull guides.map { it.relativePath.substringAfter('/') }.distinct().sorted()
                    .joinToString("\n") { "$indent- ${json.textNode(it)}" }.ifEmpty { null }
            }
            val match = category.matchEntire(line)
            if (match == null) {
                resource.replace(line) {
                    val path = root.resolve(it.groupValues[1]).normalize()
                    val relative = if (base.root == path.root) base.relativize(path) else path
                    json.textNode(relative.toString().replace('\\', '/')).toString()
                }
            } else {
                val selection = match.groupValues[2]
                val names = if (selection == "*") groups.keys.sorted() else selection.split(" ")
                val entries = names.mapNotNull(groups::remove)
                if (entries.isEmpty()) null else match.groupValues[1] + navigation(entries)
            }
        }
        require(groups.isEmpty()) { "Reference navigation omits groups: ${groups.keys.joinToString()}" }
        return rendered.joinToString("\n", postfix = "\n")
    }

    private fun navigation(groups: List<CommandGroup>) = json.arrayNode().apply {
        for (group in groups) {
            val pages = addObject().putArray(group.name)
            pages.addObject().put("Overview", "${group.name}/index.md")
            for (command in group.commands.filterNot { it.hidden }) {
                pages.addObject().put(command.name, "${group.name}/${command.name}.md")
            }
        }
    }
}
