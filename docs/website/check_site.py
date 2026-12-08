"""Verify publication metadata against the finished bilingual site and source tree."""
import json
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

BASE = "https://ramilkhamatyarov.github.io/laret/"
REPO = "https://github.com/RamilKhamatyarov/laret"
EDIT = REPO + "/edit/main/"
ROOT = Path(__file__).resolve().parents[2]


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.repository = False
        self.in_header = False
        self.table_count = 0
        self.hrefs = set()
        self.destinations = set()
        self.anchors = set()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if "id" in attrs:
            self.anchors.add(attrs["id"])
        if tag in {"a", "link"} and attrs.get("href"):
            self.destinations.add(attrs["href"])
        if tag in {"img", "script", "source"} and attrs.get("src"):
            self.destinations.add(attrs["src"])
        if tag == "header":
            self.in_header = True
        if tag == "table":
            self.table_count += 1
        if tag == "a" and "href" in attrs:
            self.hrefs.add(attrs["href"])
        if tag == "a" and self.in_header and attrs.get("href") == REPO:
            self.repository = True
        if tag in ("a", "link") and "rel" in attrs:
            for rel in attrs["rel"].split():
                self.links.setdefault(rel, []).append(attrs.get("href", ""))

    def handle_endtag(self, tag):
        if tag == "header":
            self.in_header = False


def published_path(site, url):
    assert url.startswith(BASE), f"Outside canonical base: {url}"
    relative = unquote(urlsplit(url).path.removeprefix(urlsplit(BASE).path))
    path = site / relative
    if path.is_dir():
        path /= "index.html"
    assert path.is_file(), f"Missing published destination: {url}"
    return path


def verify(site):
    entries = ElementTree.parse(site / "sitemap.xml").findall("{*}url")
    assert entries, "Empty sitemap"
    canonicals = set()
    destinations = set()
    anchors = {}
    for entry in entries:
        canonical = entry.findtext("{*}loc")
        page = PageLinks()
        page.feed(published_path(site, canonical).read_text(encoding="utf-8"))
        anchors[published_path(site, canonical)] = page.anchors
        destinations.update(urljoin(canonical, link) for link in page.destinations)
        assert page.repository, f"No repository link in the header: {canonical}"
        assert page.links.get("canonical") == [canonical], canonical
        alternates = {a.attrib["hreflang"]: a.attrib["href"] for a in entry.findall("{*}link")}
        assert set(alternates) == {"en", "es"}, canonical
        assert set(alternates.values()) == set(page.links["alternate"]), canonical
        for href in alternates.values():
            published_path(site, href)
        for href in page.links["icon"]:
            published_path(site, urljoin(canonical, href))
        edit, = page.links["edit"]
        assert edit.startswith(EDIT) and (ROOT / unquote(edit[len(EDIT):])).is_file(), edit
        canonicals.add(canonical)
    expected = {p for p in site.rglob("index.html")}
    assert {published_path(site, url) for url in canonicals} == expected, "Sitemap coverage mismatch"
    for url in sorted(destinations):
        if urlsplit(url).netloc == urlsplit(BASE).netloc:
            target = published_path(site, url)
            fragment = unquote(urlsplit(url).fragment)
            if fragment and target in anchors:
                assert fragment in anchors[target], f"Missing anchor: {url}"
    print(f"Verified sitemap, alternates, header, favicon and editable source for {len(entries)} pages.")
    home = PageLinks()
    home.feed((site / "index.html").read_text(encoding="utf-8"))
    home_links = {urljoin(BASE, href) for href in home.hrefs}
    for path in ("benchmarks/", "managed-sidecar-manifest/"):
        assert BASE + path in home_links, f"Missing README destination: {path}"
        published_path(site, BASE + path)
    assert REPO + "/blob/main/LICENSE" in home_links
    for locale in ("", "es/"):
        url = BASE + locale + "file/create/"
        html = published_path(site, url).read_text(encoding="utf-8")
        for related in ("read", "delete"):
            expected = f'href="../{related}/">laret-file-{related}</a>'
            assert expected in html, f"Missing related command link: {url} -> {related}"
            published_path(site, urljoin(url, f"../{related}/"))
    report = PageLinks()
    report.feed((site / "benchmarks/index.html").read_text(encoding="utf-8"))
    assert report.table_count > 0 and report.links["edit"] == [EDIT + "docs/benchmarks.md"]
    bench = site / "benchmarks"
    raw = ROOT / "benchmarks/results/2026-11-22/results.json"
    assert (bench / "results.json").read_bytes() == raw.read_bytes(), "Published benchmark input changed"
    figure = ElementTree.parse(bench / "fanout.svg").getroot()
    assert figure.findtext("{*}title") == "Scenario A: parallel fan-out, 10,000 tasks"
    page_html = (bench / "index.html").read_text(encoding="utf-8")
    assert 'src="fanout.svg"' in page_html and "results.json" in report.hrefs
    labels = [el.text for el in figure.findall("{*}text")]
    for m in json.loads(raw.read_bytes())["measurements"]:
        if m["scenario"] == "A-fanout" and m["parameters"]["tasks"] == 10_000:
            value = str(m["wall_clock_ms"])
            assert m["target"] in labels and value in labels and f"<td>{value}</td>" in page_html
    manifest = (site / "managed-sidecar-manifest/index.html").read_text(encoding="utf-8")
    assert 'id="archive-admission"' in manifest and "does not yet install or launch" in manifest


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
