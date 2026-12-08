package io.github.laretframework.doc.validation

import java.text.Normalizer

/**
 * Extracts ATX headings from Markdown and validates **local** (`#anchor`) links
 * against their MkDocs-compatible slugs.
 *
 * The checker uses the same slugs for local and cross-page destinations.
 */
object AnchorValidator {

    private val HEADING = Regex("(?m)^#{1,6}\\s+(.+?)\\s*#*\\s*$")
    private val NON_SLUG_CHARS = Regex("[^a-z0-9_\\s-]")
    private val WHITESPACE = Regex("[-\\s]+")

    /**
     * MkDocs / Python-Markdown style slug: lowercase, drop punctuation, collapse
     * runs of whitespace to a single `-`. E.g. `"See Also"` → `"see-also"`.
     */
    fun slugify(heading: String): String = Normalizer.normalize(heading, Normalizer.Form.NFKD).lowercase()
        .replace(NON_SLUG_CHARS, "").trim().replace(WHITESPACE, "-").trim('-')

    /** Slugs of every heading in [markdown] (code spans are ignored). */
    fun headingSlugs(markdown: String): Set<String> {
        val body = MarkdownLinkExtractor.stripFences(markdown)
        return buildSet {
            HEADING.findAll(body).forEach {
                val base = slugify(it.groupValues[1])
                var id = base
                var ordinal = 0
                while (id.isEmpty() || id in this) id = "${base}_${++ordinal}"
                add(id)
            }
        }
    }

    /** True when [anchor] (without the leading `#`) matches a heading slug in [markdown]. */
    fun hasAnchor(markdown: String, anchor: String): Boolean = anchor.lowercase() in headingSlugs(markdown)
}
