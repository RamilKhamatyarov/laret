import unittest
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from markdown import Markdown

from check_site import PageLinks
from source_links import PAGES, ROOT, ReadmeExtension


class ReadmePublicationTest(unittest.TestCase):
    def render(self, text):
        md = Markdown(extensions=["fenced_code", ReadmeExtension("https://example.test/repo", "edit/main/")])
        return ElementTree.fromstring(f"<article>{md.convert(text)}</article>")

    def test_published_pages_and_reference_style_links_keep_fragments(self):
        text = "[Manifest][details]\n\n[details]: ./docs/managed-sidecar-manifest.md#archive-admission"
        self.assertEqual(self.render(text).find(".//a").get("href"), "managed-sidecar-manifest.md#archive-admission")
        for source in PAGES:
            self.assertTrue((ROOT / source).is_file())

    def test_repository_files_and_nested_badge_links(self):
        tree = self.render("[![license](https://example.test/badge.svg)](LICENSE)")
        self.assertEqual(tree.find(".//a").get("href"), "https://example.test/repo/blob/main/LICENSE")
        self.assertEqual(tree.find(".//img").get("src"), "https://example.test/badge.svg")

    def test_actual_readme_relative_destinations_exist_in_the_repository(self):
        body = Markdown(extensions=["fenced_code", "tables", "toc"]).convert(
            (ROOT / "README.md").read_text(encoding="utf-8")
        )
        links = PageLinks()
        links.feed(body)
        for href in links.destinations:
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            if url.path:
                self.assertTrue((ROOT / unquote(url.path)).exists(), href)
            elif url.fragment:
                self.assertIn(unquote(url.fragment), links.anchors, href)

    def test_assets_and_local_fragments(self):
        tree = self.render("![Laret](docs/website/content/assets/laret.svg) [Back](#requirements)")
        self.assertEqual(tree.find(".//img").get("src"), "assets/laret.svg")
        self.assertEqual(tree.find(".//a").get("href"), "#requirements")

    def test_example_code_is_not_rewritten(self):
        source = "[not a real link](missing.txt)"
        tree = self.render(f"```md\n{source}\n```")
        self.assertEqual(tree.find(".//code").text.strip(), source)
        with self.assertRaisesRegex(ValueError, "missing repository path"):
            self.render(source)
