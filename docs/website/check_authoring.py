"""Exercise the distribution's authoring commands without repairing the checkout."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil
import subprocess
import sys


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def verify(cli):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        prose = root / "prose"
        shutil.copytree("src/main/resources/docs", prose)
        env = dict(os.environ, JAVA_TOOL_OPTIONS=(
            f'-Duser.home="{root / "home"}" -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8'
        ))

        def doc(*args, expected=0):
            run = subprocess.run([*cli, "doc", *args], env=env, capture_output=True, text=True, encoding="utf-8")
            if run.returncode != expected:
                raise RuntimeError(f"{args}: exit {run.returncode}\n{run.stdout}\n{run.stderr}")
            return run.stderr

        before = snapshot(prose)
        for locale in ("en", "es"):
            doc("scaffold", "--lang", locale, "--output-dir", str(prose))
            doc("guide", "fixture", "--lang", locale, "--output-dir", str(prose))
        with (prose / "guides.list").open("a", encoding="utf-8") as manifest:
            manifest.write("\nguides/fixture.md\n")
        scaffolded = snapshot(prose)
        for path, data in before.items():
            if path != Path("guides.list"):
                assert scaffolded[path] == data, path
        for locale in ("en", "es"):
            doc("scaffold", "--lang", locale, "--output-dir", str(prose))
            doc("guide", "fixture", "--lang", locale, "--output-dir", str(prose))
        assert snapshot(prose) == scaffolded, "Authoring commands overwrote existing pages"

        before = snapshot(root)
        doc("check", "--source-dir", str(prose))
        assert snapshot(root) == before, "Successful check changed files"
        missing = prose / "es/file/create.md"
        missing.unlink()
        before = snapshot(root)
        diagnostics = doc("check", "--source-dir", str(prose), expected=1)
        assert "missing prose: docs/es/file/create.md" in diagnostics
        assert snapshot(root) == before, "Failed check changed files"


if __name__ == "__main__":
    verify(sys.argv[1:])
    print("Authoring is idempotent; both successful and failing checks are read-only.")
