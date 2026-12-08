package io.github.laretframework.doc

import io.github.laretframework.core.CliApp
import io.github.laretframework.model.visible

internal class CommandReferences(app: CliApp, includeHidden: Boolean) {
    private val targets = app.groups.visible(includeHidden).flatMap { group ->
        group.commands.map { command ->
            "${app.name}-${group.name}-${command.name}" to
                "${group.name}/${command.name}.md"
        }
    }.groupBy({ it.first }, { it.second })

    fun link(fromGroup: String, reference: String): String? {
        val target = targets[reference.substringBefore('#')]?.singleOrNull() ?: return null
        val path = if (target.startsWith("$fromGroup/")) target.substringAfter('/') else "../$target"
        return path + reference.removePrefix(reference.substringBefore('#'))
    }
}
