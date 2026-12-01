"""Assemble repository prose and retain its link and edit destinations on Pages."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from markdown.extensions import Extension
from markdown.treeprocessors import Treeprocessor
from mkdocs.utils import normalize_url

WEBSITE = Path(__file__).resolve().parent
ROOT = WEBSITE.parents[1]
PACKAGE = Path("src/main/kotlin/io/github/laretframework")
PAGES = {
    "docs/benchmarks.md": "benchmarks/index.md",
    "docs/managed-sidecar-manifest.md": "managed-sidecar-manifest.md",
}


def on_pre_build(config):
    for source, page in PAGES.items():
        target = Path(config.docs_dir) / "en" / page
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, target)
    report = Path(config.docs_dir) / "en" / PAGES["docs/benchmarks.md"]
    results = ROOT / "benchmarks/results/2026-11-22/results.json"
    provenance = json.loads(results.read_bytes())["provenance"]
    expected_commit = f"| Laret commit | {provenance['laret_commit']} |"
    if expected_commit not in report.read_text(encoding="utf-8").splitlines():
        raise ValueError(f"{results.name} and the benchmark report identify different commits")
    figure = subprocess.run(
        [sys.executable, str(ROOT / "benchmarks/harness/render.py"), str(results),
         "--fanout-chart", str(report.with_name("fanout.svg"))],
        stdout=subprocess.PIPE, encoding="utf-8", check=True,
    )
    shutil.copyfile(results, report.with_name("results.json"))
    with report.open("a", encoding="utf-8") as out:
        out.write("\n" + figure.stdout + "\n[Download the raw measurements](results.json).\n")


class ReadmeLinks(Treeprocessor):
    def __init__(self, md, repo, edit_uri):
        super().__init__(md)
        self.repo = repo.rstrip("/")
        self.branch = edit_uri.removeprefix("edit/").rstrip("/")

    def run(self, root):
        for tag, attr in (("a", "href"), ("img", "src")):
            for element in root.iter(tag):
                url = urlsplit(element.get(attr, ""))
                if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
                    continue
                source = (ROOT / unquote(url.path)).resolve().relative_to(ROOT)
                key = source.as_posix()
                if key in PAGES:
                    dest = PAGES[key]
                elif key.startswith("docs/website/content/assets/"):
                    dest = key.removeprefix("docs/website/content/")
                else:
                    if not (ROOT / source).exists():
                        raise ValueError(f"README links to missing repository path: {url.path}")
                    if tag == "img":
                        dest = f"{self.repo}/raw/{self.branch}/{quote(key)}"
                    else:
                        view = "tree" if (ROOT / source).is_dir() else "blob"
                        dest = f"{self.repo}/{view}/{self.branch}/{quote(key)}"
                element.set(attr, urlunsplit(("", "", dest, url.query, url.fragment)))


class ReadmeExtension(Extension):
    def __init__(self, repo, edit_uri):
        super().__init__()
        self.repo, self.edit_uri = repo, edit_uri

    def extendMarkdown(self, md):
        md.treeprocessors.register(ReadmeLinks(md, self.repo, self.edit_uri), "readme_links", 15)


def on_page_markdown(markdown, page, config, files):
    extensions = config.markdown_extensions
    extensions[:] = [e for e in extensions if not isinstance(e, ReadmeExtension)]
    if Path(page.file.abs_src_path).relative_to(config.docs_dir).as_posix() == "en/index.md":
        extensions.append(ReadmeExtension(config.repo_url, config.edit_uri))


def on_page_context(context, page, config, nav):
    for locale in config.extra.alternate:
        locale["link"] = urljoin(page.canonical_url, normalize_url(locale["link"], page))
    source = Path(page.file.abs_src_path).relative_to(config.docs_dir)
    original = next((src for src, page_path in PAGES.items() if source == Path("en") / page_path), None)
    if original:
        target = Path(original)
    elif (WEBSITE / "content" / source).is_file():
        target = WEBSITE.relative_to(ROOT) / "content" / source
    elif source.as_posix() == "en/index.md":
        target = Path("README.md")
    elif (ROOT / "src/main/resources/docs" / source).is_file():
        target = Path("src/main/resources/docs") / source
    elif source.parent.name == "middleware":
        target = PACKAGE / "core/MiddlewareListCommand.kt"
    elif source.as_posix().endswith("/mcp/serve.md"):
        target = PACKAGE / "completion/McpServeCommand.kt"
    else:
        target = PACKAGE / "example/Main.kt"
    if not (ROOT / target).is_file():
        raise ValueError(f"No editable source for {source}: {target}")
    page.edit_url = f"{config.repo_url.rstrip('/')}/{config.edit_uri}{quote(target.as_posix())}"
